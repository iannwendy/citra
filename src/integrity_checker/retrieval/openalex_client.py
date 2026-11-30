"""OpenAlex API client — wide coverage, title/author/year search.

Rate limit: 10 req/s (polite pool nếu có email).
Docs: https://docs.openalex.org/
"""

from __future__ import annotations

import asyncio
import copy
import os
import random
import re
import time
from typing import Any
from urllib.parse import quote

import httpx
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from integrity_checker.config import get_settings
from integrity_checker.logging import get_logger
from integrity_checker.models.citation import Citation
from integrity_checker.models.source import SourceCandidate
from integrity_checker.retrieval.base import BaseScholarClient
from integrity_checker.retrieval.http_pool import get_shared_http_client
from integrity_checker.retrieval.normalization import (
    author_match_score,
    detect_and_strip_retraction_title,
    is_book_review_mismatch,
    normalize_arxiv_id,
    normalize_doi,
    title_similarity,
    title_tokens,
    year_key,
)

logger = get_logger(__name__)

MIN_TITLE_SIMILARITY = 0.55


class OpenAlexClient(BaseScholarClient):
    """OpenAlex REST API client.

    Implements:
        - DOI exact lookup (GET /works/doi:{doi}).
        - Title/author/year search (GET /works?search=...).
        - Tenacity retry + exponential backoff.
        - Polite pool headers với CONTACT_EMAIL.
    """

    BASE_URL = "https://api.openalex.org"
    name = "openalex"

    def __init__(
        self,
        contact_email: str | None = None,
        timeout: float = 10.0,
        max_retries: int | None = None,
        api_key: str | None = None,
    ) -> None:
        super().__init__(timeout=timeout)
        settings = get_settings()
        self.contact_email = (
            contact_email
            or os.getenv("CONTACT_EMAIL", "")
            or settings.contact_email
            or settings.retrieval.contact_email
        )
        self.max_retries = max_retries or settings.retrieval.retry.max_attempts
        self._backoff = settings.retrieval.retry.backoff
        self._last_status_code: int | None = None
        # Track metered /works?search= daily-credit exhaustion separately so $0-cost
        # singleton /works/doi:{doi} lookups keep working without tripping global backoff.
        self._search_quota_reset_mono: float = 0.0

        # Get API key from env or settings
        self.api_key = api_key or os.environ.get("OPENALEX_API_KEY", "")

        self._headers = {
            "User-Agent": (
                f"EssayIntegrityChecker/0.1 (mailto:{self.contact_email})"
                if self.contact_email
                else "EssayIntegrityChecker/0.1"
            ),
        }

        # Add Authorization header if API key is available
        if self.api_key:
            self._headers["Authorization"] = f"Bearer {self.api_key}"

    async def lookup(self, citation: Citation) -> SourceCandidate:
        """Lookup bằng DOI exact; fallback bằng search.

        OpenAlex DOI URL convention: https://api.openalex.org/works/doi:{doi}
        Falls back to /works?search={title} nếu không có DOI.
        """
        self._reset_http_telemetry()

        # 1. DOI exact lookup
        if citation.doi:
            doi_norm = self._normalize_doi(citation.doi)
            if not doi_norm or any(seg in {".", ".."} for seg in doi_norm.split("/")):
                if not (citation.title and citation.title.strip()):
                    return SourceCandidate(
                        source_name=self.name,
                        found=False,
                        error="OpenAlex: invalid DOI format",
                    )
            else:
                result = await self._lookup_by_doi(doi_norm, citation=citation)
                if result and result.found:
                    return result
                if (
                    self._last_status_code == 429
                    or (self._last_status_code is not None and self._last_status_code >= 500)
                    or self._last_transport_error
                    or not (citation.title and citation.title.strip())
                    or time.monotonic() < self._search_quota_reset_mono
                ):
                    return self._build_miss_or_error_candidate(
                        "OpenAlex",
                        doi_norm,
                        clean_miss_error=f"OpenAlex: no results for DOI '{doi_norm}'",
                    )

        # 2. Title-based search
        return await self._lookup_by_search(citation)

    async def _lookup_by_doi(
        self,
        doi: str,
        citation: Citation | None = None,
    ) -> SourceCandidate | None:
        """GET /works/doi:{doi}."""
        if not doi or any(seg in {".", ".."} for seg in doi.split("/")):
            return None
        path = f"/works/doi:{quote(doi, safe='/')}"
        data = await self._fetch_json_with_retry(path)
        if not data:
            return None
        cand = self._work_to_candidate(data)
        if not cand.doi and not cand.title:
            return None
        # Guard against OpenAlex resolving an arXiv/external DOI to an unrelated work DOI
        if cand.doi and cand.doi.lower() != doi.lower():
            if citation and citation.title and cand.title:
                if title_similarity(citation.title, cand.title) < 0.75:
                    return None
            else:
                return None
        cand.found = True
        cand.confidence = 1.0
        return cand

    @staticmethod
    def _extract_work_identifiers(work: dict[str, Any]) -> tuple[set[str], set[str]]:
        """Extract all normalized DOIs and arXiv IDs across OpenAlex ``ids`` and ``locations``."""
        found_dois: set[str] = set()
        found_arxiv: set[str] = set()

        arxiv_re = re.compile(
            r"(?:10\.48550/arxiv\.|arxiv\.org/(?:abs|pdf)/|\barxiv\s*[:/]\s*)"
            r"(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+(?:\.[a-z]{2})?/\d{7}(?:v\d+)?)",
            re.IGNORECASE,
        )

        def _scan_text_for_arxiv(val: Any) -> None:
            if not isinstance(val, str) or not val:
                return
            for m in arxiv_re.finditer(val):
                aid = normalize_arxiv_id(m.group(1))
                if aid:
                    found_arxiv.add(aid)

        def _scan_doi_val(val: Any) -> None:
            if not isinstance(val, str) or not val:
                return
            _scan_text_for_arxiv(val)
            cleaned = re.sub(r"^\s*doi\s*:\s*", "", val, flags=re.IGNORECASE)
            nd = normalize_doi(cleaned)
            if nd:
                found_dois.add(nd)

        _scan_doi_val(work.get("doi"))
        ids = work.get("ids")
        if isinstance(ids, dict):
            _scan_doi_val(ids.get("doi"))
            raw_ax = ids.get("arxiv")
            if isinstance(raw_ax, str) and raw_ax:
                _scan_text_for_arxiv(raw_ax)
                bare_ax = normalize_arxiv_id(raw_ax)
                if bare_ax and re.match(
                    r"^(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7})$", bare_ax
                ):
                    found_arxiv.add(bare_ax)

        loc_items: list[Any] = [
            work.get("primary_location"),
            work.get("best_oa_location"),
            *(work.get("locations") or []),
        ]
        for loc in loc_items:
            if not isinstance(loc, dict):
                continue
            _scan_doi_val(loc.get("doi"))
            _scan_text_for_arxiv(loc.get("landing_page_url"))
            _scan_text_for_arxiv(loc.get("pdf_url"))
            _scan_text_for_arxiv(loc.get("id"))
            loc_landing = loc.get("landing_page_url")
            if isinstance(loc_landing, str) and "doi.org/" in loc_landing.lower():
                _scan_doi_val(loc_landing)

        return found_dois, found_arxiv

    @staticmethod
    def _prefer_richer_candidate(
        existing: SourceCandidate | None,
        incoming: SourceCandidate,
    ) -> SourceCandidate:
        """Keep the richer candidate (non-empty abstract and authors) when OpenAlex returns duplicates."""
        if existing is None:
            return incoming

        def _richness(c: SourceCandidate) -> tuple[int, int, int, float]:
            has_abs = 1 if (c.abstract and c.abstract.strip()) else 0
            has_auth = 1 if c.authors else 0
            abs_len = len((c.abstract or "").strip())
            return (has_abs, has_auth, abs_len, float(c.score or 0.0))

        if _richness(incoming) > _richness(existing):
            primary = copy.deepcopy(incoming)
            secondary = existing
        else:
            primary = copy.deepcopy(existing)
            secondary = incoming

        if not primary.abstract and secondary.abstract:
            primary.abstract = secondary.abstract
        if not primary.authors and secondary.authors:
            primary.authors = list(secondary.authors)
        if not primary.venue and secondary.venue:
            primary.venue = secondary.venue
        if secondary.external_ids:
            merged_ext = dict(secondary.external_ids)
            merged_ext.update(primary.external_ids or {})
            if (
                str((secondary.external_ids or {}).get("is_retracted", "")).lower() == "true"
                or str((primary.external_ids or {}).get("is_retracted", "")).lower() == "true"
            ):
                merged_ext["is_retracted"] = "true"
            primary.external_ids = merged_ext
        return primary

    async def lookup_dois_batch(self, dois: list[str]) -> dict[str, SourceCandidate]:
        """Batch-resolve DOIs via ``GET /works?filter=doi:https://doi.org/{d1}|...&per_page=200``.

        Chunks up to 40 DOIs per HTTP GET to stay safely under query-string URL limits,
        mapping normalized DOIs (including published arXiv ``locations``/``ids``) back to
        ``SourceCandidate`` records while preferring duplicate works that retain abstracts/authors.
        """
        self._reset_http_telemetry()
        self._last_status_code = None

        norm_dois: list[str] = []
        seen: set[str] = set()
        for raw in dois or []:
            cleaned = re.sub(r"^\s*doi\s*:\s*", "", str(raw or ""), flags=re.IGNORECASE)
            nd = normalize_doi(cleaned)
            if nd and nd not in seen:
                seen.add(nd)
                norm_dois.append(nd)

        if not norm_dois:
            return {}

        out: dict[str, SourceCandidate] = {}
        chunk_size = 40
        for idx in range(0, len(norm_dois), chunk_size):
            chunk = norm_dois[idx : idx + chunk_size]
            doi_filter = "|".join(f"https://doi.org/{d}" for d in chunk)
            data = await self._fetch_json_with_retry(
                "/works",
                params={"filter": f"doi:{doi_filter}", "per_page": 200},
                is_search=True,
            )
            if not data:
                if (
                    self._last_status_code == 429
                    or (self._last_status_code is not None and self._last_status_code >= 500)
                    or self._last_transport_error
                ):
                    break
                continue

            self._reset_http_telemetry()
            self._last_status_code = 200

            for work in data.get("results") or []:
                if not isinstance(work, dict):
                    continue
                cand = self._work_to_candidate(work)
                work_dois, work_arxiv_ids = self._extract_work_identifiers(work)
                raw_cand_doi = cand.doi or ((work.get("ids") or {}).get("doi"))
                cleaned_cand_doi = re.sub(
                    r"^\s*doi\s*:\s*",
                    "",
                    str(raw_cand_doi or ""),
                    flags=re.IGNORECASE,
                )
                norm_cand_doi = normalize_doi(cleaned_cand_doi)
                if not norm_cand_doi and work_dois:
                    norm_cand_doi = next(iter(work_dois))
                if not norm_cand_doi and work_arxiv_ids:
                    norm_cand_doi = f"10.48550/arxiv.{next(iter(work_arxiv_ids))}"
                if not norm_cand_doi or (not cand.title and not cand.doi):
                    continue

                cand.doi = norm_cand_doi
                cand.found = True
                cand.confidence = 1.0
                cand.score = float(work.get("relevance_score", 0) or 1.0)
                if work_arxiv_ids:
                    cand.external_ids = dict(cand.external_ids or {})
                    cand.external_ids.setdefault("arxiv", sorted(work_arxiv_ids)[0])

                target_keys: set[str] = {norm_cand_doi}
                for alt_doi in work_dois:
                    if alt_doi in seen:
                        target_keys.add(alt_doi)
                for aid in work_arxiv_ids:
                    synth_arxiv_doi = f"10.48550/arxiv.{aid}"
                    if synth_arxiv_doi in seen:
                        target_keys.add(synth_arxiv_doi)

                for key in target_keys:
                    key_cand = copy.deepcopy(cand)
                    if key.startswith("10.48550/arxiv."):
                        aid_for_key = key.removeprefix("10.48550/arxiv.")
                        key_cand.external_ids = dict(key_cand.external_ids or {})
                        key_cand.external_ids["arxiv"] = aid_for_key
                    out[key] = self._prefer_richer_candidate(out.get(key), key_cand)

        return out

    def _pick_best_search_result(
        self,
        results: list[dict],
        query_title: str,
        query_authors: list | None = None,
        query_year: str | None = None,
    ) -> tuple[SourceCandidate | None, dict | None, float]:
        """Select the result from OpenAlex /works list with the best title + author + year match."""
        best_cand: SourceCandidate | None = None
        best_raw: dict | None = None
        best_sim = -1.0
        best_rank = -1.0
        cit_year = str(query_year)[:4] if query_year else None
        for item in results:
            cand = self._work_to_candidate(item)
            if is_book_review_mismatch(query_title, query_authors, cand.title, cand.authors):
                continue
            sim = title_similarity(query_title, cand.title) if cand.title else 0.0
            auth_sim = (
                author_match_score(query_authors, cand.authors)
                if query_authors and cand.authors
                else 0.0
            )
            yr_bonus = (
                0.05
                if (cit_year and cand.year and str(cand.year)[:4] == cit_year)
                else 0.0
            )
            rank = sim + (0.15 * auth_sim if sim >= MIN_TITLE_SIMILARITY else 0.0) + yr_bonus
            if rank > best_rank:
                best_rank = rank
                best_sim = sim
                best_cand = cand
                best_raw = item
        if best_cand is not None and not best_cand.abstract and best_sim >= 0.85:
            for item in results:
                alt = self._work_to_candidate(item)
                if alt.abstract and alt.title and title_similarity(query_title, alt.title) >= 0.90:
                    best_cand.abstract = alt.abstract
                    break
        return best_cand, best_raw, best_sim

    async def _lookup_by_search(self, citation: Citation) -> SourceCandidate:
        """GET /works?search={title}&per_page=5."""
        if not citation.title:
            return SourceCandidate(
                source_name=self.name,
                found=False,
                error="OpenAlex: no title for search",
            )
        if time.monotonic() < self._search_quota_reset_mono:
            return SourceCandidate(
                source_name=self.name,
                found=False,
                error="OpenAlex: search quota exhausted (429)",
            )

        # Truncate title để URL không quá dài
        title = citation.title[:200]
        params: dict[str, Any] = {"search": title, "per_page": 5}

        # Thêm filter nếu có year
        filters: list[str] = []
        yr_int = year_key(citation.year)
        if yr_int is not None:
            filters.append(f"publication_year:{yr_int}")
        if filters:
            params["filter"] = ",".join(filters)

        data = await self._fetch_json_with_retry("/works", params=params, is_search=True)
        if not data:
            if time.monotonic() < self._search_quota_reset_mono:
                return SourceCandidate(
                    source_name=self.name,
                    found=False,
                    error="OpenAlex: search quota exhausted (429)",
                )
            return self._build_miss_or_error_candidate(
                "OpenAlex",
                title[:60],
                clean_miss_error=f"OpenAlex: no response for '{title[:60]}'",
            )

        results = data.get("results") or []
        best_cand, best_raw, best_sim = self._pick_best_search_result(
            results, citation.title, citation.authors, citation.year
        )

        # Fallback without year filter if strict publication_year filter missed or returned wrong/derivative paper
        best_auth_sim = (
            author_match_score(citation.authors, best_cand.authors)
            if (citation.authors and best_cand and best_cand.authors)
            else 1.0
        )
        if (
            "filter" in params
            and self._last_status_code not in (429, 500, 502, 503, 504)
            and time.monotonic() >= self._search_quota_reset_mono
            and (
                best_cand is None
                or best_sim < 0.90
                or (citation.authors and best_auth_sim == 0.0)
            )
        ):
            unfiltered_data = await self._fetch_json_with_retry(
                "/works",
                params={"search": title, "per_page": 5},
                is_search=True,
            )
            if unfiltered_data:
                unfiltered_results = unfiltered_data.get("results") or []
                alt_cand, alt_raw, alt_sim = self._pick_best_search_result(
                    unfiltered_results, citation.title, citation.authors, citation.year
                )
                alt_auth_sim = (
                    author_match_score(citation.authors, alt_cand.authors)
                    if (citation.authors and alt_cand and alt_cand.authors)
                    else 0.0
                )
                if alt_cand is not None and (
                    alt_sim > best_sim
                    or (alt_sim >= MIN_TITLE_SIMILARITY and alt_auth_sim > best_auth_sim)
                ):
                    results = unfiltered_results
                    best_cand, best_raw, best_sim = alt_cand, alt_raw, alt_sim

        if not results or best_cand is None or best_raw is None:
            if self._last_status_code == 429:
                return SourceCandidate(
                    source_name=self.name,
                    found=False,
                    error=f"OpenAlex: rate limited (429) for '{title[:60]}'",
                )
            return SourceCandidate(
                source_name=self.name,
                found=False,
                error=f"OpenAlex: no results for '{title[:60]}'",
            )

        if best_sim < MIN_TITLE_SIMILARITY:
            return SourceCandidate(
                source_name=self.name,
                found=False,
                error=f"OpenAlex: no title match ({best_sim:.2f}) for '{title[:60]}'",
            )
        if (
            citation.title
            and citation.authors
            and len(title_tokens(citation.title)) <= 3
            and author_match_score(citation.authors, best_cand.authors) == 0.0
        ):
            return SourceCandidate(
                source_name=self.name,
                found=False,
                error=f"OpenAlex: short title '{citation.title}' matched different author",
            )

        best_cand.found = True
        # Confidence: relevance_score 0–∞, normalize về 0–1 (kèm kiểm tra title_similarity)
        relevance = float(best_raw.get("relevance_score", 0) or 0)
        best_cand.score = relevance
        base_conf = min(relevance, 1.0) if relevance > 0 else 0.75
        if best_sim < 0.85:
            best_cand.confidence = round(base_conf * best_sim, 4)
        else:
            best_cand.confidence = base_conf
        return best_cand

    async def _fetch_json_with_retry(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        is_search: bool = False,
    ) -> dict | None:
        """GET với shared Keep-Alive HTTP pool, Retry-After, và bounded retry."""
        url = f"{self.BASE_URL}{path}"
        seen_429 = 0
        retry = AsyncRetrying(
            stop=stop_after_attempt(min(self.max_retries, 3)),
            wait=wait_exponential(
                multiplier=self._backoff.multiplier,
                min=self._backoff.initial_seconds,
                max=min(self._backoff.max_seconds, 12.0),
            ),
            retry=retry_if_exception_type(
                (httpx.HTTPError, httpx.TimeoutException)
            ),
            reraise=False,
        )
        try:
            async for attempt in retry:
                with attempt:
                    client = get_shared_http_client(follow_redirects=True)
                    resp = await client.get(
                        url,
                        headers=self._headers,
                        params=params or {},
                        timeout=self.timeout,
                    )
                    if (
                        resp.status_code == 429
                        and is_search
                        and str(resp.headers.get("x-ratelimit-remaining", "")).strip() == "0"
                    ):
                        ra_raw = str(resp.headers.get("retry-after", "")).strip()
                        try:
                            ra_val = float(ra_raw) if ra_raw else 3600.0
                        except ValueError:
                            ra_val = 3600.0
                        self._search_quota_reset_mono = time.monotonic() + min(max(ra_val, 60.0), 3600.0)
                        self._last_status_code = 429
                        logger.warning(
                            f"OpenAlex metered search daily quota exhausted (Retry-After={ra_val:.0f}s); "
                            f"pausing /works?search= while preserving $0 singleton /works/doi: lookups."
                        )
                        return None
                    retry_after = self._record_http_response(resp)
                    if resp.status_code == 404:
                        return None
                    if resp.status_code == 429:
                        seen_429 += 1
                        if seen_429 >= 2 or (retry_after is not None and retry_after > 3.0):
                            return None
                        await asyncio.sleep(
                            (retry_after or random.uniform(0.6, 1.2))
                            + random.uniform(0.05, 0.25)
                        )
                        if getattr(resp, "_request", None) is None:
                            resp._request = httpx.Request("GET", url)
                        resp.raise_for_status()
                    if resp.status_code >= 500:
                        if getattr(resp, "_request", None) is None:
                            resp._request = httpx.Request("GET", url)
                        resp.raise_for_status()
                    if resp.status_code != 200:
                        logger.warning(f"OpenAlex {resp.status_code}: {url}")
                        return None
                    return resp.json()
            return None
        except RetryError as exc:
            self._record_transport_error(exc)
            logger.error(f"OpenAlex retry exhausted: {url}")
            return None
        except httpx.HTTPError as e:
            self._record_transport_error(e)
            logger.error(f"OpenAlex HTTP error: {e}")
            return None

    @staticmethod
    def _normalize_doi(doi: str) -> str:
        """Normalize DOI: lowercase, strip DOI URL/prefix, strip trailing punctuation."""
        return normalize_doi(doi) or ""

    @staticmethod
    def _is_boilerplate_citation_abstract(text: str | None) -> bool:
        """Detect publisher landing-page meta descriptions that are only bibliographic
        strings (e.g., 'Author1, Author2. Proceedings of the ... 2019.') rather than an abstract.
        """
        if not text:
            return True
        s = text.strip()
        if len(s) < 340 and re.search(
            r"\.\s*(?:In\s+)?(?:Proceedings\s+of\s+the|Findings\s+of\s+the\s+Association|Transactions\s+of\s+the\s+Association)\b.*?\b(?:19|20)\d{2}\.?\s*$",
            s,
            re.IGNORECASE,
        ):
            return True
        return False

    @staticmethod
    def _reconstruct_abstract(inverted_index: dict | None) -> str | None:
        """Reconstruct plain-text abstract from OpenAlex abstract_inverted_index."""
        if not inverted_index or not isinstance(inverted_index, dict):
            return None
        positions: list[tuple[int, str]] = []
        for token, pos_list in inverted_index.items():
            if not isinstance(pos_list, list):
                continue
            for pos in pos_list:
                if isinstance(pos, int):
                    positions.append((pos, str(token)))
        if not positions:
            return None
        positions.sort(key=lambda item: item[0])
        text = " ".join(tok for _, tok in positions).strip()
        return text if text else None

    @staticmethod
    def _work_to_candidate(work: dict) -> SourceCandidate:
        """Convert OpenAlex /works response → SourceCandidate."""
        # DOI — strip https://doi.org/ prefix
        doi_raw = work.get("doi") or ""
        doi = normalize_doi(str(doi_raw)) if doi_raw else None

        # Title (OpenAlex dùng 'display_name' hoặc 'title')
        raw_title = work.get("title") or work.get("display_name")
        title, is_retracted_title = detect_and_strip_retraction_title(
            str(raw_title) if raw_title else None
        )

        # Authors — từ 'authorships'
        authors: list[str] = []
        for auth in work.get("authorships") or []:
            author = auth.get("author") or {}
            name = author.get("display_name")
            if name:
                authors.append(name)

        # Year — từ 'publication_year' (chuẩn hóa năm số hóa muộn của AAAI OJS 10.1609/)
        year = work.get("publication_year")
        year_str = str(year) if year else None
        if doi and year_str:
            from integrity_checker.retrieval.crossref_client import CrossrefClient

            year_str = CrossrefClient.normalize_aaai_ojs_year(doi, year_str)

        # Venue — từ 'primary_location.source.display_name'
        venue: str | None = None
        loc = work.get("primary_location") or {}
        src = loc.get("source") or {}
        if src:
            venue = src.get("display_name")

        # URL
        url = work.get("id")  # OpenAlex ID URL

        # Abstract — plain text or reconstructed from OpenAlex inverted index
        raw_abs = work.get("abstract")
        if isinstance(raw_abs, str) and raw_abs.strip():
            abstract: str | None = raw_abs.strip()
        else:
            abstract = OpenAlexClient._reconstruct_abstract(
                work.get("abstract_inverted_index")
            )
        if OpenAlexClient._is_boilerplate_citation_abstract(abstract):
            abstract = None

        ext_ids: dict[str, str] = {"doi": doi} if doi else {}
        if bool(work.get("is_retracted", False)) or is_retracted_title:
            ext_ids["is_retracted"] = "true"

        return SourceCandidate(
            source_name="openalex",
            doi=doi,
            title=title,
            authors=authors,
            year=year_str,
            venue=venue,
            url=url,
            abstract=abstract,
            external_ids=ext_ids,
        )
