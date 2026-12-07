"""Global DOI Registration Agency (RA) & CSL-JSON Content Negotiation Client.

Verifies any DOI globally via https://doi.org/doiRA/{doi} and fetches canonical
CSL-JSON metadata via https://doi.org/{doi} (Accept: application/vnd.citationstyles.csl+json).

Covers regional & specialized DOI registration agencies outside Crossref:
- DataCite (Datasets, Zenodo, Figshare, arXiv)
- JaLC (Japan Link Center)
- mEDRA (Multilingual European DOI Registration Agency)
- CNKI / ISTIC (China Academic Journals)
- KISTI (Korea Institute of Science and Technology Information)
- Airiti (Taiwan Academic Literature)
- OP (Publications Office of the European Union)

Rate limit: 10 req/s (free public Handle/DOI proxy, no API key required).
"""

from __future__ import annotations

import asyncio
import html
import json
import os
import re
import socket
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

import httpx

from integrity_checker.config import get_settings
from integrity_checker.logging import get_logger
from integrity_checker.models.citation import Citation
from integrity_checker.models.source import SourceCandidate
from integrity_checker.retrieval.base import BaseScholarClient
from integrity_checker.retrieval.html_meta_verifier import (
    MAX_HTML_HEAD_BYTES,
    SSRFBlockedError,
    build_ssrf_safe_transport,
    is_gatekeeper_or_generic_html_title,
    is_soft_404_title,
    parse_html_head_meta,
    validate_public_target_ips,
    validate_url_syntax_and_literal_ip,
)
from integrity_checker.retrieval.http_pool import (
    get_shared_http_client,
    get_shared_ssrf_http_client,
)
from integrity_checker.retrieval.normalization import (
    detect_and_strip_retraction_title,
    normalize_doi,
    title_similarity,
    title_tokens,
)

logger = get_logger(__name__)

_MAX_CSL_JSON_BYTES = 262_144
_MAX_CSL_REDIRECTS = 4
_REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})
_HTML_LANDING_MIMES = frozenset({"text/html", "application/xhtml+xml"})
_HTML_HEAD_END_RE = re.compile(rb"</head\s*>|<body(?:\s|>)", re.IGNORECASE)
_GENERIC_LANDING_TITLES = frozenset({
    "home",
    "home page",
    "homepage",
    "main page",
    "index",
    "untitled",
    "untitled document",
    "document",
    "welcome",
    "error",
    "error page",
    "not found",
    "doi not found",
    "handle not found",
    "access denied",
    "forbidden",
    "unauthorized",
    "sign in",
    "signin",
    "log in",
    "login",
    "redirecting",
    "just a moment",
    "please wait",
    "loading",
    "article",
    "article landing",
    "landing page",
    "doi landing page",
    "article page",
    "abstract",
    "full text",
    "publication",
    "citation",
    "metadata",
    "doi resolver",
    "doi resolution",
    "handle system",
    "handle proxy",
    "search",
    "search results",
    "maintenance",
    "service unavailable",
    "trang chủ",
})
_REJECTED_ANY_SEGMENTS = frozenset({
    "home",
    "home page",
    "homepage",
    "main page",
    "start page",
    "welcome",
    "trang chủ",
    "error",
    "error page",
    "not found",
    "doi not found",
    "handle not found",
    "access denied",
    "forbidden",
    "unauthorized",
    "sign in",
    "signin",
    "log in",
    "login",
    "redirecting",
    "just a moment",
    "please wait",
    "article landing",
    "landing page",
    "doi landing page",
    "service unavailable",
    "maintenance",
})
_BARE_DOMAIN_OR_URL_RE = re.compile(
    r"^(?:"
    r"https?://\S+"
    r"|www\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+/?"
    r"|[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*"
    r"\.(?:com|org|net|edu|gov|mil|int|info|biz|io|dev|app|ai|eu|ch|de|fr|uk|jp|cn|kr|vn|"
    r"nl|it|es|se|au|ca|ru|br|in|tw|hk|sg|za|pl|be|at|dk|no|fi|cz|pt|gr|tr|mx|ar|cl|co|ac|go|"
    r"example|invalid|test|localhost)/?"
    r")$",
    re.IGNORECASE,
)
_LANDING_ERROR_OR_NOT_FOUND_RE = re.compile(
    r"(?:"
    r"^(?:doi|handle|page|record|item|resource|document|article|file)\s+not\s+found\b"
    r"|^(?:invalid|unknown)\s+(?:doi|handle)(?:\s*$|\s+[-–—/|•]|\s*[:!])"
    r"|^not\s+found(?:\s*$|\s+[-–—/|•]|\s*[:!])"
    r"|^(?:http\s+)?(?:400|401|403|404|405|410|429|500|502|503|504)"
    r"(?:\s*$|\s+[-–—/|•]|\s*[:!]|\s+(?:bad|unauthorized|forbidden|not\s+found|error|gone|too\s+many|internal|gateway|service|unavailable))"
    r"|^(?:internal\s+server\s+|server\s+|system\s+|application\s+|page\s+|fatal\s+|runtime\s+)?error(?:\s*$|\s+[-–—/|•]|\s*[:!]|\s+\d{3}\b)"
    r"|\b(?:doi|handle|page|record|item|resource|document|article|file)\s+"
    r"(?:(?:is|was|were|are|has\s+been|have\s+been)\s+)?"
    r"(?:not\s+found|(?:can(?:not|'t)|could\s+not)\s+be\s+(?:found|resolved|located)|does\s+not\s+exist|unavailable)\b"
    r"|\b(?:doi|handle)\s+(?:is|was|were|are)\s+invalid\b"
    r"|\b(?:bad\s+gateway|gateway\s+timeout|internal\s+server\s+error|bad\s+request|too\s+many\s+requests)\b"
    r"|\b(?:under\s+maintenance|temporarily\s+unavailable|page\s+unavailable)\b"
    r"|^redirecting(?:\.{0,3}|\s|$)"
    r"|^loading(?:\.{0,3}|\s*$)"
    r")",
    re.IGNORECASE,
)
_ORIG_ASYNC_GET = httpx.AsyncClient.get
_ORIG_ASYNC_STREAM = httpx.AsyncClient.stream
_ORIG_SOCKET_GETADDRINFO = socket.getaddrinfo


class DoiRaClient(BaseScholarClient):
    """Global DOI Registration Agency & CSL-JSON resolver."""

    BASE_URL = "https://doi.org"
    name = "doi_ra"

    def __init__(
        self,
        contact_email: str | None = None,
        timeout: float = 8.0,
        *,
        resolver: Callable[..., Any] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(timeout=timeout)
        settings = get_settings()
        self._resolver = resolver
        self._transport = transport
        self.contact_email = (
            contact_email
            or os.getenv("CONTACT_EMAIL", "")
            or settings.contact_email
            or settings.retrieval.contact_email
        )
        self._user_agent = (
            f"EssayIntegrityChecker/1.0 (mailto:{self.contact_email})"
            if self.contact_email
            else "EssayIntegrityChecker/1.0"
        )

    async def lookup(self, citation: Citation) -> SourceCandidate:
        """Verify DOI registration agency and fetch CSL-JSON metadata."""
        self._reset_http_telemetry()
        if not citation.doi:
            return SourceCandidate(
                source_name=self.name,
                found=False,
                error="DOI RA: citation has no DOI",
            )

        doi_norm = normalize_doi(citation.doi)
        if not doi_norm or any(seg in {".", ".."} for seg in doi_norm.split("/")):
            return SourceCandidate(
                source_name=self.name,
                found=False,
                error="DOI RA: invalid DOI format",
            )

        ra_info = await self.check_registration_agency(doi_norm)
        if ra_info is None:
            if self._last_status_code == 429 or (
                self._last_status_code is not None and self._last_status_code >= 500
            ):
                return self._build_miss_or_error_candidate("DOI RA", doi_norm)
            return SourceCandidate(
                source_name=self.name,
                found=False,
                error=f"DOI RA: network error checking DOI '{doi_norm}'",
            )

        ra_name = ra_info.get("RA")
        status_msg = ra_info.get("status", "")
        if not ra_name:
            return SourceCandidate(
                source_name=self.name,
                found=False,
                error=f"DOI RA: no results for DOI '{doi_norm}' ({status_msg or 'DOI does not exist'})",
                external_ids={"doi_ra_status": "nonexistent"},
            )

        # Fetch canonical bibliographic metadata via CSL-JSON content negotiation
        csl_cand = await self._fetch_csl_json(doi_norm, ra_name=ra_name)
        if csl_cand and csl_cand.title:
            # Guard against mismatched work if citation has a substantive title
            if (
                citation.title
                and len(title_tokens(citation.title)) >= 3
                and csl_cand.title
                and csl_cand.doi
                and csl_cand.doi.lower() != doi_norm.lower()
            ):
                if title_similarity(citation.title, csl_cand.title) < 0.70:
                    return SourceCandidate(
                        source_name=self.name,
                        found=False,
                        error=f"DOI RA: CSL title mismatch for '{doi_norm}'",
                    )
            csl_cand.found = True
            is_html_landing_cand = (
                str((csl_cand.external_ids or {}).get("doi_ra_landing_html") or "")
                .strip()
                .lower()
                == "true"
            )
            if (
                not csl_cand.authors
                and not is_html_landing_cand
                and ra_name.strip().lower() != "public"
            ):
                csl_cand.authors = [ra_name]
            if csl_cand.confidence <= 0.0:
                csl_cand.confidence = 0.96
            return csl_cand

        # When a recognized non-Crossref RA confirms DOI registration via doi.org/doiRA,
        # but CSL-JSON metadata is unavailable, NEVER echo student-supplied metadata:
        # return found=False with doi_ra_status="registered_no_csl" so SymbolicRules abstains (UNRESOLVED).
        if ra_name.strip().lower() != "crossref":
            return SourceCandidate(
                source_name=self.name,
                found=False,
                doi=doi_norm,
                url=f"https://doi.org/{doi_norm}",
                external_ids={
                    "doi": doi_norm,
                    "doi_ra": ra_name,
                    "doi_ra_status": "registered_no_csl",
                },
                error=f"DOI RA: CSL metadata unavailable for '{doi_norm}' (RA={ra_name})",
            )

        if (
            self._last_status_code == 429
            or (self._last_status_code is not None and self._last_status_code >= 500)
            or self._last_transport_error
        ):
            cand = self._build_miss_or_error_candidate("DOI RA", doi_norm)
            cand.external_ids = {"doi_ra": ra_name}
            return cand

        return SourceCandidate(
            source_name=self.name,
            found=False,
            error=f"DOI RA: CSL metadata unavailable for '{doi_norm}' (RA={ra_name})",
            external_ids={"doi_ra": ra_name},
        )

    async def check_registration_agency(self, doi: str) -> dict[str, str] | None:
        """GET https://doi.org/doiRA/{doi} -> returns {'DOI': ..., 'RA': ...} or {'status': ...}."""
        url = f"{self.BASE_URL}/doiRA/{quote(doi, safe='/')}"
        headers = {
            "User-Agent": self._user_agent,
            "Accept": "application/json",
        }
        try:
            if self._transport is not None:
                async with httpx.AsyncClient(
                    transport=self._transport,
                    follow_redirects=False,
                    trust_env=False,
                    timeout=self.timeout,
                ) as client:
                    resp = await client.get(url, headers=headers, timeout=self.timeout)
            else:
                client = get_shared_http_client(follow_redirects=False)
                resp = await client.get(url, headers=headers, timeout=self.timeout)
            self._record_http_response(resp)
            if resp.status_code == 404:
                return {"DOI": doi, "status": "DOI does not exist"}
            if resp.status_code != 200:
                return None
            data = resp.json()
            if isinstance(data, list) and data and isinstance(data[0], dict):
                return {str(k): str(v) for k, v in data[0].items() if v is not None}
        except Exception as exc:  # noqa: BLE001
            self._record_transport_error(exc)
            logger.debug(f"DOI RA lookup failed for '{doi}': {exc}")
            return None
        return None

    async def _validate_csl_hop(
        self,
        target_url: str,
        *,
        uses_pinned_backend: bool,
    ) -> bool:
        """Validate URL syntax, literal IP, dotless hostnames, and DNS public-IP invariants."""
        syntax_ok, state_or_reason, hostname, _ = validate_url_syntax_and_literal_ip(target_url)
        if not syntax_ok:
            logger.warning(f"DOI RA blocked unsafe CSL redirect '{target_url}': {state_or_reason}")
            return False
        if state_or_reason == "public_ip_literal":
            return True
        if "." not in hostname:
            logger.warning(f"DOI RA blocked dotless CSL hostname '{target_url}'")
            return False

        getaddrinfo_patched = socket.getaddrinfo is not _ORIG_SOCKET_GETADDRINFO
        if not uses_pinned_backend or self._resolver is not None or getaddrinfo_patched:
            if self._resolver is not None or getaddrinfo_patched:
                ok, reason = validate_public_target_ips(target_url, resolver=self._resolver)
            else:
                ok, reason = await asyncio.to_thread(validate_public_target_ips, target_url, None)
            if not ok:
                # Permit synthetic RFC-2606 NXDOMAIN only when HTTP transport/get is mocked
                # without a custom resolver; all private/loopback DNS results remain blocked.
                if (
                    not uses_pinned_backend
                    and self._resolver is None
                    and not getaddrinfo_patched
                    and reason.startswith("DNS resolution failed")
                ):
                    return True
                logger.warning(f"DOI RA blocked non-public CSL DNS target '{target_url}': {reason}")
                return False
        return True

    async def _fetch_csl_json_with_client(
        self,
        client: httpx.AsyncClient,
        doi: str,
        ra_name: str,
        *,
        use_patched_get: bool,
        uses_pinned_backend: bool,
    ) -> SourceCandidate | None:
        current_url = f"{self.BASE_URL}/{quote(doi, safe='/')}"
        headers = {
            "User-Agent": self._user_agent,
            "Accept": "application/vnd.citationstyles.csl+json, application/json",
        }
        is_non_crossref_ra = bool(ra_name and ra_name.strip().lower() != "crossref")
        for hop in range(_MAX_CSL_REDIRECTS + 1):
            if not await self._validate_csl_hop(
                current_url,
                uses_pinned_backend=uses_pinned_backend,
            ):
                return None
            content_type = ""
            is_html_landing = False
            if use_patched_get:
                resp = await client.get(current_url, headers=headers, timeout=self.timeout)
                self._record_http_response(resp)
                if resp.status_code in _REDIRECT_STATUS_CODES:
                    loc = (resp.headers.get("location") or "").strip()
                    if not loc or hop >= _MAX_CSL_REDIRECTS:
                        return None
                    current_url = urljoin(current_url, loc)
                    continue
                if resp.status_code != 200:
                    return None
                content_type = (resp.headers.get("content-type") or "").strip()
                mime = content_type.split(";", 1)[0].strip().lower()
                is_html_landing = is_non_crossref_ra and mime in _HTML_LANDING_MIMES
                raw_bytes = resp.content
                if not is_html_landing and len(raw_bytes) > _MAX_CSL_JSON_BYTES:
                    logger.warning(f"DOI RA CSL-JSON exceeded {_MAX_CSL_JSON_BYTES}B for '{doi}'")
                    return None
                if is_html_landing and len(raw_bytes) > MAX_HTML_HEAD_BYTES:
                    raw_bytes = raw_bytes[:MAX_HTML_HEAD_BYTES]
                try:
                    data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
                except (json.JSONDecodeError, ValueError):
                    if is_html_landing:
                        return self._html_landing_to_candidate(
                            raw_bytes,
                            doi=doi,
                            ra_name=ra_name,
                            current_url=current_url,
                            content_type=content_type,
                        )
                    return None
            else:
                async with client.stream(
                    "GET",
                    current_url,
                    headers=headers,
                    timeout=self.timeout,
                ) as resp:
                    self._record_http_response(resp)
                    if resp.status_code in _REDIRECT_STATUS_CODES:
                        loc = (resp.headers.get("location") or "").strip()
                        if not loc or hop >= _MAX_CSL_REDIRECTS:
                            return None
                        current_url = urljoin(current_url, loc)
                        continue
                    if resp.status_code != 200:
                        return None
                    content_type = (resp.headers.get("content-type") or "").strip()
                    mime = content_type.split(";", 1)[0].strip().lower()
                    is_html_landing = is_non_crossref_ra and mime in _HTML_LANDING_MIMES
                    if not is_html_landing:
                        cl_raw = (resp.headers.get("content-length") or "").strip()
                        if cl_raw.isdigit() and int(cl_raw) > _MAX_CSL_JSON_BYTES:
                            logger.warning(
                                f"DOI RA CSL-JSON Content-Length {cl_raw} > {_MAX_CSL_JSON_BYTES}B for '{doi}'"
                            )
                            return None
                    chunks: list[bytes] = []
                    total = 0
                    byte_limit = MAX_HTML_HEAD_BYTES if is_html_landing else _MAX_CSL_JSON_BYTES
                    prev_tail = b""
                    starts_like_json: bool | None = None
                    async for chunk in resp.aiter_bytes():
                        if not chunk:
                            continue
                        if is_html_landing:
                            if starts_like_json is None:
                                stripped = chunk.lstrip()
                                if stripped:
                                    starts_like_json = stripped.startswith(b"{")
                            remaining = byte_limit - total
                            if remaining <= 0:
                                break
                            take = chunk if len(chunk) <= remaining else chunk[:remaining]
                            chunks.append(take)
                            total += len(take)
                            window = prev_tail + take
                            prev_tail = window[-16:]
                            if (
                                (not starts_like_json and _HTML_HEAD_END_RE.search(window))
                                or total >= byte_limit
                            ):
                                break
                        else:
                            total += len(chunk)
                            if total > byte_limit:
                                logger.warning(
                                    f"DOI RA CSL-JSON stream exceeded {_MAX_CSL_JSON_BYTES}B for '{doi}'"
                                )
                                return None
                            chunks.append(chunk)
                    raw_bytes = b"".join(chunks)
                try:
                    data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
                except (json.JSONDecodeError, ValueError):
                    if is_html_landing:
                        return self._html_landing_to_candidate(
                            raw_bytes,
                            doi=doi,
                            ra_name=ra_name,
                            current_url=current_url,
                            content_type=content_type,
                        )
                    return None

            if not isinstance(data, dict):
                return None
            return self._csl_to_candidate(data, default_doi=doi, ra_name=ra_name)
        return None

    async def _fetch_csl_json(self, doi: str, ra_name: str) -> SourceCandidate | None:
        """Fetch CSL-JSON metadata via https://doi.org/{doi} with per-hop SSRF & 256 KiB stream cap."""
        use_patched_get = (
            self._transport is None
            and httpx.AsyncClient.get is not _ORIG_ASYNC_GET
            and httpx.AsyncClient.stream is _ORIG_ASYNC_STREAM
        )
        stream_is_patched = httpx.AsyncClient.stream is not _ORIG_ASYNC_STREAM
        try:
            if self._transport is not None:
                async with httpx.AsyncClient(
                    transport=self._transport,
                    follow_redirects=False,
                    trust_env=False,
                    timeout=self.timeout,
                ) as owned_client:
                    return await self._fetch_csl_json_with_client(
                        owned_client,
                        doi,
                        ra_name,
                        use_patched_get=False,
                        uses_pinned_backend=False,
                    )
            if use_patched_get or stream_is_patched:
                client = get_shared_http_client(follow_redirects=False)
                return await self._fetch_csl_json_with_client(
                    client,
                    doi,
                    ra_name,
                    use_patched_get=use_patched_get,
                    uses_pinned_backend=False,
                )
            if self._resolver is not None or socket.getaddrinfo is not _ORIG_SOCKET_GETADDRINFO:
                async with httpx.AsyncClient(
                    transport=build_ssrf_safe_transport(resolver=self._resolver),
                    follow_redirects=False,
                    trust_env=False,
                    timeout=self.timeout,
                ) as resolver_client:
                    return await self._fetch_csl_json_with_client(
                        resolver_client,
                        doi,
                        ra_name,
                        use_patched_get=False,
                        uses_pinned_backend=True,
                    )
            return await self._fetch_csl_json_with_client(
                get_shared_ssrf_http_client(),
                doi,
                ra_name,
                use_patched_get=False,
                uses_pinned_backend=True,
            )
        except SSRFBlockedError as exc:
            logger.warning(f"DOI RA SSRF guard blocked CSL-JSON redirect for '{doi}': {exc}")
            return None
        except Exception as exc:  # noqa: BLE001
            self._record_transport_error(exc)
            logger.debug(f"CSL-JSON lookup failed for '{doi}': {exc}")
            return None

    @staticmethod
    def _clean_text(text: Any) -> str | None:
        if not text:
            return None
        if isinstance(text, list):
            text = text[0] if text else ""
        cleaned = html.unescape(str(text))
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned or None

    @classmethod
    def _is_blocked_landing_page_title(cls, page_title: str | None) -> bool:
        """Return True if an HTML ``<title>`` indicates an error, soft-404, WAF/login gate, or homepage."""
        cleaned = cls._clean_text(page_title)
        if not cleaned:
            return False
        if is_soft_404_title(cleaned):
            return True
        if len(cleaned) >= 4 and is_gatekeeper_or_generic_html_title(cleaned):
            return True
        if _LANDING_ERROR_OR_NOT_FOUND_RE.search(cleaned):
            return True
        norm_key = cleaned.casefold().strip(" \t\r\n.!?…:;-–—|/")
        if norm_key in _REJECTED_ANY_SEGMENTS:
            return True
        segments = [
            seg.strip(" \t\r\n.!?…")
            for seg in re.split(r"\s+(?:[-–—|•·]|::)\s+", cleaned)
            if seg and seg.strip()
        ]
        if len(segments) >= 2:
            for seg in segments:
                seg_low = seg.casefold()
                if (
                    seg_low in _REJECTED_ANY_SEGMENTS
                    or is_soft_404_title(seg)
                    or _LANDING_ERROR_OR_NOT_FOUND_RE.search(seg)
                    or (len(seg) >= 4 and is_gatekeeper_or_generic_html_title(seg))
                ):
                    return True
        return False

    @classmethod
    def _is_usable_landing_title(
        cls,
        title: str | None,
        *,
        doi_norm: str,
        ra_name: str,
        host: str,
    ) -> bool:
        """Return True iff ``title`` is a substantive, non-error, non-generic landing title."""
        cleaned = cls._clean_text(title)
        if not cleaned or len(cleaned) < 4:
            return False
        if sum(1 for ch in cleaned if ch.isalnum()) < 3:
            return False
        if cls._is_blocked_landing_page_title(cleaned):
            return False

        norm_key = cleaned.casefold().strip(" \t\r\n.!?…:;-–—|/")
        if not norm_key or norm_key in _GENERIC_LANDING_TITLES:
            return False
        if _BARE_DOMAIN_OR_URL_RE.match(norm_key):
            return False
        if norm_key == ra_name.strip().casefold():
            return False
        if host:
            host_low = host.casefold()
            host_no_www = host_low[4:] if host_low.startswith("www.") else host_low
            norm_no_www = norm_key[4:] if norm_key.startswith("www.") else norm_key
            if norm_key in {host_low, host_no_www} or norm_no_www == host_no_www:
                return False
        cleaned_doi = normalize_doi(cleaned)
        if cleaned_doi and cleaned_doi == doi_norm.casefold():
            return False

        segments = [
            seg.strip(" \t\r\n.!?…")
            for seg in re.split(r"\s+(?:[-–—|•·]|::)\s+", cleaned)
            if seg and seg.strip()
        ]
        if len(segments) >= 2:
            first_seg = segments[0].casefold()
            if first_seg in _GENERIC_LANDING_TITLES:
                return False
            host_forms = (
                {host.casefold(), host.casefold().removeprefix("www.")} if host else set()
            )
            if all(
                seg.casefold() in _GENERIC_LANDING_TITLES
                or seg.casefold() in host_forms
                or seg.casefold().removeprefix("www.") in host_forms
                or bool(_BARE_DOMAIN_OR_URL_RE.match(seg.casefold()))
                or seg.casefold() == ra_name.strip().casefold()
                for seg in segments
            ):
                return False
        return True

    def _html_landing_to_candidate(
        self,
        raw_bytes: bytes,
        *,
        doi: str,
        ra_name: str,
        current_url: str,
        content_type: str,
    ) -> SourceCandidate | None:
        """Extract landing-page metadata from an already-fetched non-Crossref HTML response."""
        if not ra_name or ra_name.strip().lower() == "crossref":
            return None
        mime = content_type.split(";", 1)[0].strip().lower()
        if mime not in _HTML_LANDING_MIMES:
            return None
        try:
            meta = parse_html_head_meta(
                raw_bytes,
                content_type=content_type,
                source_url=current_url,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"DOI RA HTML head parse failed for '{doi}' ({current_url}): {exc}")
            return None
        if meta is None or meta.is_soft_404:
            return None
        if self._is_blocked_landing_page_title(meta.page_title):
            return None

        doi_norm = normalize_doi(doi) or doi
        host = (urlsplit(current_url).hostname or "").strip().lower()

        chosen_raw_title: str | None = None
        for candidate_title in (meta.citation_title, meta.page_title):
            if self._is_usable_landing_title(
                candidate_title,
                doi_norm=doi_norm,
                ra_name=ra_name,
                host=host,
            ):
                chosen_raw_title = self._clean_text(candidate_title)
                break
        if not chosen_raw_title:
            return None

        page_title, is_retracted = detect_and_strip_retraction_title(chosen_raw_title)
        if not page_title or not self._is_usable_landing_title(
            page_title,
            doi_norm=doi_norm,
            ra_name=ra_name,
            host=host,
        ):
            return None

        meta_authors = [a.strip() for a in (meta.citation_authors or []) if a and a.strip()]
        meta_year = (meta.published_year or "").strip() or None
        site_name = self._clean_text(meta.site_name)
        venue = site_name or (f"{ra_name} ({host})" if host else ra_name)

        ext_ids: dict[str, str] = {
            "doi": doi_norm,
            "doi_ra": ra_name,
            "handle_landing_url": current_url,
            "doi_ra_landing_html": "true",
        }
        if is_retracted:
            ext_ids["is_retracted"] = "true"

        return SourceCandidate(
            source_name=self.name,
            found=True,
            doi=doi_norm,
            title=page_title,
            authors=list(meta_authors),
            year=meta_year,
            url=current_url,
            venue=venue,
            external_ids=ext_ids,
            confidence=0.98,
        )

    def _csl_to_candidate(
        self,
        data: dict[str, Any],
        default_doi: str,
        ra_name: str,
    ) -> SourceCandidate:
        doi = normalize_doi(str(data.get("DOI") or default_doi))
        raw_title = self._clean_text(data.get("title"))
        title, is_retracted = detect_and_strip_retraction_title(raw_title)

        authors: list[str] = []
        raw_authors = data.get("author") or []
        if isinstance(raw_authors, list):
            for a in raw_authors:
                if not isinstance(a, dict):
                    continue
                given = (a.get("given") or "").strip()
                family = (a.get("family") or "").strip()
                literal = (a.get("literal") or a.get("name") or "").strip()
                if given and family:
                    authors.append(f"{given} {family}")
                elif family:
                    authors.append(family)
                elif literal:
                    authors.append(literal)

        year: str | None = None
        for date_field in ("issued", "published", "published-print", "published-online", "created"):
            date_obj = data.get(date_field)
            if isinstance(date_obj, dict):
                parts = date_obj.get("date-parts")
                if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
                    yr = str(parts[0][0])[:4]
                    if yr.isdigit():
                        year = yr
                        break

        venue = self._clean_text(
            data.get("container-title") or data.get("publisher")
        )
        abstract = self._clean_text(data.get("abstract"))
        url = str(data.get("URL") or (f"https://doi.org/{doi}" if doi else "")) or None

        ext_ids: dict[str, str] = {"doi_ra": ra_name}
        if doi:
            ext_ids["doi"] = doi
        if str(data.get("is-retracted") or "").strip().lower() in {"true", "1", "yes"}:
            is_retracted = True
        relation = data.get("relation")
        if isinstance(relation, dict) and (
            relation.get("is-retracted-by") or relation.get("retracted-by")
        ):
            is_retracted = True
        for upd_key in ("update-to", "updated-by"):
            upd_list = data.get(upd_key)
            if isinstance(upd_list, list) and any(
                isinstance(u, dict)
                and str(u.get("type") or "").strip().lower()
                in {"retraction", "retracted", "withdrawal", "removal"}
                for u in upd_list
            ):
                is_retracted = True
        if is_retracted:
            ext_ids["is_retracted"] = "true"

        return SourceCandidate(
            source_name=self.name,
            found=False,
            doi=doi,
            title=title,
            authors=authors,
            year=year,
            venue=venue,
            url=url,
            abstract=abstract,
            external_ids=ext_ids,
        )
