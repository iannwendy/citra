"""Repository — CRUD helpers cho ORM models."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as OrmSession

from integrity_checker.billing.plans import default_plan_for_role
from integrity_checker.db.models import (
    ApiKey,
    AuditLog,
    AuthToken,
    BillingTransaction,
    CitationCache,
    CitationRecord,
    Class,
    ClassMembership,
    EssayRecord,
    EssayShareToken,
    ProcessedStripeEvent,
    PromoCode,
    PromoRedemption,
    SecurityAuditEvent,
    Session,
    User,
    VerdictRecord,
)
from integrity_checker.models.citation import Citation
from integrity_checker.models.validation import CitationVerdict
from integrity_checker.pipeline.integrity_pipeline import _serialize_matched_sources

_USER_UPDATABLE_FIELDS: frozenset[str] = frozenset(
    {
        "username",
        "email",
        "full_name",
        "password_hash",
        "role",
        "is_active",
        "email_verified",
        "avatar_path",
        "institution",
        "can_override_verdicts",
        "last_login_at",
        "plan_tier",
        "billing_cycle",
        "subscription_status",
        "cancel_at_period_end",
        "current_period_start",
        "current_period_end",
        "stripe_customer_id",
        "stripe_subscription_id",
        "monthly_uploads_used",
        "quota_reset_at",
        "google_id",
        "auth_provider",
        "username_customized",
        "google_onboarded",
        "privacy_consented_at",
        "privacy_policy_version",
    }
)

_PROMO_UPDATABLE_FIELDS: frozenset[str] = frozenset(
    {
        "code",
        "description",
        "discount_type",
        "discount_value",
        "max_discount_usd",
        "min_amount_usd",
        "applicable_tiers",
        "applicable_cycles",
        "max_uses",
        "max_uses_per_user",
        "is_active",
        "expires_at",
    }
)


def hash_session_token(raw_token: str) -> str:
    """Compute prefixed SHA-256 digest of a raw JWT session token unconditionally.

    Never short-circuit on ``sha256:`` input so a leaked DB digest can never be
    replayed as a bearer credential (prevents pass-the-hash).
    """
    clean = (raw_token or "").strip()
    return "sha256:" + hashlib.sha256(clean.encode("utf-8")).hexdigest()


class Repository:
    """Thin wrapper quanh Session — methods domain-specific."""

    def __init__(self, session: OrmSession) -> None:
        self.session = session

    # -- Essays --

    def create_essay(self, filename: str, num_pages: int) -> EssayRecord:
        essay = EssayRecord(filename=filename, num_pages=num_pages)
        self.session.add(essay)
        self.session.flush()
        # Defensive cleanup in case SQLite reused a deleted essay's ID
        self.session.query(CitationRecord).filter(
            CitationRecord.essay_id == essay.id
        ).delete(synchronize_session=False)
        self.session.query(VerdictRecord).filter(
            VerdictRecord.essay_id == essay.id
        ).delete(synchronize_session=False)
        return essay

    def get_essay(self, essay_id: int) -> EssayRecord | None:
        return self.session.get(EssayRecord, essay_id)

    def get_essays_by_ids(self, essay_ids: list[int] | set[int]) -> dict[int, EssayRecord]:
        """Batch fetch essays by IDs in a single query to avoid N+1 lookups."""
        ids = [eid for eid in essay_ids if eid is not None]
        if not ids:
            return {}
        return {
            e.id: e
            for e in self.session.query(EssayRecord)
            .filter(EssayRecord.id.in_(ids))
            .all()
        }

    # -- Citations --

    def add_citations(self, essay_id: int, citations: list[Citation]) -> list[CitationRecord]:
        def _serialize_authors(authors):
            """Convert Author objects (or other non-JSON types) to plain strings."""
            if not authors:
                return "[]"
            out = []
            for a in authors:
                if isinstance(a, str):
                    out.append(a)
                elif hasattr(a, "last_name"):
                    # Author object - extract name parts and normalize display casing
                    raw_ln = str(getattr(a, "last_name", "") or "").strip()
                    if raw_ln and raw_ln == raw_ln.lower():
                        raw_ln = " ".join(w.capitalize() for w in raw_ln.split())
                    parts = [raw_ln]
                    if getattr(a, "first_name", None):
                        fn = re.sub(r"\.{2,}", ".", str(a.first_name).strip())
                        parts.append(fn)
                    if getattr(a, "middle_name", None):
                        mn = re.sub(r"\.{2,}", ".", str(a.middle_name).strip())
                        parts.append(mn)
                    out.append(" ".join(p for p in parts if p))
                else:
                    out.append(str(a))
            return json.dumps(out, ensure_ascii=False)

        def _one_link_dict(link):
            """CitationLink → JSON-friendly dict (enums flattened to .value)."""
            status = getattr(link, "status", None)
            method = getattr(link, "method", None)
            status_value = (
                status.value
                if status is not None and hasattr(status, "value")
                else (status or None)
            )
            method_value = (
                method.value
                if method is not None and hasattr(method, "value")
                else (method or None)
            )
            return {
                "occurrence_id": getattr(link, "occurrence_id", ""),
                "reference_id": getattr(link, "reference_id", None),
                "status": status_value,
                "confidence": float(getattr(link, "confidence", 0.0) or 0.0),
                "method": method_value,
            }

        def _citation_links_to_json(links, fallback=None):
            """Serialize EVERY edge of a citation as a JSON list (v1.9).

            An occurrence may cite several references at once ("[9, 10]"), and
            storing a single object silently dropped every reference but the
            last. Returns ``None`` when there is no edge at all, so the column
            stays NULL for reference-list rows.

            Tolerates a bare single link for callers that still hold
            ``citation_link``.
            """
            if links is None:
                links = fallback
            if links is None:
                return None
            if not isinstance(links, (list, tuple)):
                links = [links]
            payload = [_one_link_dict(link) for link in links if link is not None]
            if not payload:
                return None
            return json.dumps(payload, ensure_ascii=False)

        # Replace any existing citation rows for this essay_id so re-analysis
        # or id reuse can never accumulate duplicate rows.
        self.session.query(CitationRecord).filter(
            CitationRecord.essay_id == essay_id
        ).delete(synchronize_session=False)

        records = [
            CitationRecord(
                essay_id=essay_id,
                raw_text=c.raw_text,
                citation_type=c.citation_type.value if hasattr(c.citation_type, "value") else str(c.citation_type),
                style=c.style.value if hasattr(c.style, "value") else str(c.style),
                authors=_serialize_authors(c.authors),
                year=c.year,
                title=c.title,
                venue=c.venue,
                doi=c.doi,
                url=c.url,
                page_num=c.page_num,
                confidence=c.confidence,
                # NEW v1.8 — persist in-text linking layer so the UI Citations
                # tab can render the real verdict after the report is reloaded.
                mapping_status=getattr(c, "mapping_status", None),
                mapping_confidence=float(getattr(c, "mapping_confidence", 0.0) or 0.0),
                citation_link_json=_citation_links_to_json(
                    getattr(c, "citation_links", None),
                    fallback=getattr(c, "citation_link", None),
                ),
                # NEW v1.16 — surrounding PDF text, so the Document Inspector
                # can show the sentence the citation sits in after a reload.
                context=getattr(c, "context", None),
                # NEW v3.69 — composite sub-reference indexing (14a, 14b, 14c)
                numeric_index=getattr(c, "numeric_index", None),
                sub_index=getattr(c, "sub_index", None),
                composite_label=getattr(c, "composite_label", None),
            )
            for c in citations
        ]
        self.session.add_all(records)
        self.session.flush()
        return records

    # -- Verdicts --

    def add_verdicts(self, essay_id: int, verdicts: list[CitationVerdict]) -> None:
        # Replace any existing verdict rows for this essay_id for idempotency.
        self.session.query(VerdictRecord).filter(
            VerdictRecord.essay_id == essay_id
        ).delete(synchronize_session=False)

        cit_meta_by_raw: dict[str, tuple[int | None, str | None, str | None]] = {}
        for cr in (
            self.session.query(CitationRecord)
            .filter(CitationRecord.essay_id == essay_id)
            .all()
        ):
            if cr.raw_text and cr.raw_text not in cit_meta_by_raw:
                cit_meta_by_raw[cr.raw_text] = (
                    cr.numeric_index,
                    cr.sub_index,
                    cr.composite_label,
                )

        def _resolve_composite_fields(
            v: CitationVerdict,
        ) -> tuple[int | None, str | None, str | None]:
            cit = getattr(v, "citation", None)
            num_idx = getattr(cit, "numeric_index", None) if cit is not None else None
            sub_idx = getattr(cit, "sub_index", None) if cit is not None else None
            comp_lbl = getattr(cit, "composite_label", None) if cit is not None else None
            if (
                num_idx is None
                and sub_idx is None
                and comp_lbl is None
                and cit is not None
                and getattr(cit, "raw_text", None) in cit_meta_by_raw
            ):
                return cit_meta_by_raw[cit.raw_text]
            return num_idx, sub_idx, comp_lbl

        records: list[VerdictRecord] = []
        for v in verdicts:
            num_idx, sub_idx, comp_lbl = _resolve_composite_fields(v)
            records.append(
                VerdictRecord(
                    essay_id=essay_id,
                    citation_raw=v.citation.raw_text,
                    label=v.label.value if hasattr(v.label, "value") else str(v.label),
                    confidence=v.confidence,
                    reasoning=v.reasoning,
                    triggered_rules=json.dumps(v.triggered_rules, ensure_ascii=False),
                    mismatched_fields=json.dumps(v.mismatched_fields, ensure_ascii=False),
                    features=json.dumps(
                        {
                            "title_sim_fuzzy": getattr(v.features, "title_sim_fuzzy", 0.0) if v.features else 0.0,
                            "title_sim_semantic": getattr(v.features, "title_sim_semantic", 0.0) if v.features else 0.0,
                            "author_jaccard": getattr(v.features, "author_jaccard", 0.0) if v.features else 0.0,
                            "year_distance": getattr(v.features, "year_distance", 0) if v.features else 0,
                            "doi_exact_match": getattr(v.features, "doi_exact_match", False) if v.features else False,
                            "source_consensus": getattr(v.features, "source_consensus", 0) if v.features else 0,
                            "venue_sim": getattr(v.features, "venue_sim", 0.0) if v.features else 0.0,
                            "content_alignment_score": getattr(v.features, "content_alignment_score", 0.0) if v.features else 0.0,
                            "content_alignment_confidence": getattr(v.features, "content_alignment_confidence", "") if v.features else "",
                            "content_is_aligned": getattr(v.features, "content_is_aligned", False) if v.features else False,
                            "title_context_sim": getattr(v.features, "title_context_sim", 0.0) if v.features else 0.0,
                            "abstract_context_sim": getattr(v.features, "abstract_context_sim", None) if v.features else None,
                            "best_evidence_sentence": getattr(v.features, "best_evidence_sentence", None) if v.features else None,
                            "best_evidence_score": getattr(v.features, "best_evidence_score", None) if v.features else None,
                            "best_cited_sentence": getattr(v.features, "best_cited_sentence", None) if v.features else None,
                            "citation_intent": getattr(v.features, "citation_intent", "") if v.features else "",
                            "stance_label": getattr(v.features, "stance_label", "") if v.features else "",
                            "cross_lingual_detected": getattr(v.features, "cross_lingual_detected", False) if v.features else False,
                            "bridged_concepts": getattr(v.features, "bridged_concepts", []) if v.features else [],
                            "cross_lingual_title_detected": getattr(v.features, "cross_lingual_title_detected", False) if v.features else False,
                            "cross_lingual_title_sim": getattr(v.features, "cross_lingual_title_sim", 0.0) if v.features else 0.0,
                            "context_source": getattr(v.features, "context_source", "") if v.features else "",
                            "occurrence_alignments": getattr(v.features, "occurrence_alignments", []) if v.features else [],
                            "html_meta": getattr(v.features, "html_meta", None) if v.features else None,
                            "html_meta_title_sim": getattr(v.features, "html_meta_title_sim", None) if v.features else None,
                            "has_scholarly_candidate": bool(getattr(v.features, "has_scholarly_candidate", True)) if v.features else True,
                            "doi_linebreak_repaired": (
                                bool(val)
                                if v.features
                                and isinstance(
                                    (val := getattr(v.features, "doi_linebreak_repaired", False)),
                                    (bool, int),
                                )
                                else False
                            ),
                            "raw_extracted_doi": (
                                raw_doi
                                if v.features
                                and isinstance(
                                    (raw_doi := getattr(v.features, "raw_extracted_doi", None)),
                                    str,
                                )
                                else None
                            ),
                            "numeric_index": num_idx,
                            "sub_index": sub_idx,
                            "composite_label": comp_lbl,
                            "url_status": getattr(v.matched_source, "url_status", None) if getattr(v, "matched_source", None) else None,
                            "url_status_code": getattr(v.matched_source, "url_status_code", None) if getattr(v, "matched_source", None) else None,
                            "archive_url": getattr(v.matched_source, "archive_url", None) if getattr(v, "matched_source", None) else None,
                            "is_retracted": bool(
                                (getattr(v.matched_source, "is_retracted", False) if getattr(v, "matched_source", None) else False)
                                or ("R-RETRACTED-PAPER" in (getattr(v, "triggered_rules", None) or []))
                            ),
                            "checked_url": getattr(v.citation, "url", None) if getattr(v, "citation", None) else None,
                            "matched_sources": _serialize_matched_sources(
                                getattr(v, "matched_source", None),
                                citation=getattr(v, "citation", None),
                                mismatched_fields=getattr(v, "mismatched_fields", None),
                            ),
                            "citation_link": (
                                {
                                    "occurrence_id": c_link.occurrence_id,
                                    "reference_id": c_link.reference_id,
                                    "status": getattr(
                                        c_link.status,
                                        "value",
                                        c_link.status,
                                    ),
                                    "confidence": c_link.confidence,
                                    "method": getattr(
                                        c_link.method,
                                        "value",
                                        c_link.method,
                                    ),
                                }
                                if (c_link := getattr(v, "citation_link", None)) is not None
                                else None
                            ),
                        },
                        ensure_ascii=False,
                    ),
                    # v1.2 fields
                    mapping_status=v.mapping_status.value if hasattr(v.mapping_status, "value") else (v.mapping_status or "matched"),
                    mapping_confidence=v.mapping_confidence,
                    style_penalty=getattr(v, "style_penalty", None),
                    domain_exception=bool(getattr(v, "domain_exception", False)),
                    is_overridden=bool(v.is_overridden),
                    # NEW v1.16 — surrounding PDF text of the citation, carried
                    # over from the Citation object the verdict was built from.
                    context=getattr(v.citation, "context", None),
                )
            )
        self.session.add_all(records)
        self.session.flush()

    def get_verdicts(self, essay_id: int) -> list[VerdictRecord]:
        return list(
            self.session.query(VerdictRecord)
            .filter(VerdictRecord.essay_id == essay_id)
            .order_by(VerdictRecord.id.asc())
            .all()
        )

    def get_verdicts_by_essay_ids(
        self, essay_ids: list[int] | set[int]
    ) -> dict[int, list[VerdictRecord]]:
        """Batch fetch verdicts for multiple essays in a single query."""
        ids = [eid for eid in essay_ids if eid is not None]
        if not ids:
            return {}
        out: dict[int, list[VerdictRecord]] = {eid: [] for eid in ids}
        for v in (
            self.session.query(VerdictRecord)
            .filter(VerdictRecord.essay_id.in_(ids))
            .order_by(VerdictRecord.id.asc())
            .all()
        ):
            out.setdefault(v.essay_id, []).append(v)
        return out

    def update_verdict(
        self,
        verdict_id: int,
        new_label: str,
        is_overridden: bool = True,
        override_note: str | None = None,
        new_mapping_status: str | None = None,
        overridden_by: str | None = None,
        essay_id: int | None = None,
    ) -> VerdictRecord | None:
        """Update verdict (override by user), optionally enforcing essay_id ownership."""
        verdict = self.session.get(VerdictRecord, verdict_id)
        if not verdict:
            return None
        if essay_id is not None and verdict.essay_id != essay_id:
            return None
        verdict.label = new_label
        verdict.is_overridden = bool(is_overridden)
        if override_note is not None:
            verdict.override_note = override_note
        if new_mapping_status is not None:
            verdict.mapping_status = new_mapping_status
        if overridden_by is not None:
            verdict.overridden_by = overridden_by
        self.session.flush()
        return verdict

    def recalculate_essay_cis(self, essay_id: int) -> dict | None:
        """Recalculate and persist essay.cis_json after verdict overrides."""
        import re as _re

        from integrity_checker.config import get_settings
        from integrity_checker.logic.cis import rubric_penalties

        essay = self.session.get(EssayRecord, essay_id)
        if not essay:
            return None

        verdicts = self.get_verdicts(essay_id)
        existing_cis: dict = {}
        if essay.cis_json:
            try:
                existing_cis = json.loads(essay.cis_json) or {}
            except (json.JSONDecodeError, TypeError):
                existing_cis = {}

        existing_comps = existing_cis.get("components") or {}
        w = get_settings().cis.weights
        penalty_table = rubric_penalties(get_settings())

        if not verdicts:
            cis_dict = {
                "score": 0.0,
                "components": {
                    "verified_ratio": 0.0,
                    "metadata_accuracy": 0.0,
                    "in_text_bib_consistency": 0.0,
                    "format_consistency": 0.0,
                    "identifier_validity": 0.0,
                },
                "weights_used": existing_cis.get("weights_used") or w.model_dump(),
                "num_citations": 0,
                "num_unresolved": 0,
                "disclaimer": existing_cis.get("disclaimer", ""),
            }
            essay.cis_json = json.dumps(cis_dict, ensure_ascii=False)
            self.session.flush()
            return cis_dict

        def _verdict_record_rules(rec: object) -> list[str]:
            raw_rules = getattr(rec, "triggered_rules", None)
            if raw_rules is None:
                raw_rules = getattr(rec, "triggered_rules_json", None)
            if isinstance(raw_rules, list):
                return [str(x) for x in raw_rules]
            if isinstance(raw_rules, str) and raw_rules.strip():
                try:
                    parsed = json.loads(raw_rules)
                    if isinstance(parsed, list):
                        return [str(x) for x in parsed]
                except (json.JSONDecodeError, TypeError):
                    pass
            return []

        def _verdict_record_features(rec: object) -> dict[str, Any]:
            raw_feats = getattr(rec, "features", None)
            if raw_feats is None:
                raw_feats = getattr(rec, "features_json", None)
            if isinstance(raw_feats, dict):
                return dict(raw_feats)
            if isinstance(raw_feats, str) and raw_feats.strip():
                try:
                    parsed = json.loads(raw_feats)
                    if isinstance(parsed, dict):
                        return parsed
                except (json.JSONDecodeError, TypeError):
                    pass
            return {}

        all_citations = (
            self.session.query(CitationRecord)
            .filter(CitationRecord.essay_id == essay_id)
            .all()
        )
        in_text_citations = [
            c for c in all_citations if c.citation_type != "reference_list"
        ]
        doi_by_raw = {c.raw_text: c.doi for c in all_citations if c.raw_text and c.doi}
        url_by_raw = {c.raw_text: c.url for c in all_citations if c.raw_text and c.url}

        invalid_id_rules = {
            "R-FAKE-URL",
            "R-FABRICATED-DOI",
            "R-NONEXISTENT-DOI",
            "R-DEAD-URL",
            "R-BROKEN-LINK",
            "R-DOI-CONFLICT",
            "R-DOI-METADATA-MISMATCH",
            "R-CHIMERIC-DOI-MISMATCH",
        }

        def _compute_link_consistency_for_records(target_verdicts: list[VerdictRecord]) -> float:
            if in_text_citations:
                in_text_statuses: list[str] = []
                for c in in_text_citations:
                    parsed_edges: list[str] = []
                    raw_cl_json = getattr(c, "citation_link_json", None)
                    if isinstance(raw_cl_json, str) and raw_cl_json:
                        try:
                            raw_links = json.loads(raw_cl_json)
                            if isinstance(raw_links, dict):
                                raw_links = [raw_links]
                            if isinstance(raw_links, list):
                                parsed_edges = [
                                    str(edge.get("status") or "matched")
                                    for edge in raw_links
                                    if isinstance(edge, dict)
                                ]
                        except (json.JSONDecodeError, TypeError):
                            parsed_edges = []
                    if parsed_edges:
                        in_text_statuses.extend(parsed_edges)
                    else:
                        in_text_statuses.append(c.mapping_status or "matched")

                uncited_cnt = sum(
                    1
                    for v in target_verdicts
                    if (v.mapping_status or "matched") == "uncited_reference"
                )
                dup_cnt = sum(
                    1
                    for v in target_verdicts
                    if (v.mapping_status or "matched") == "duplicate_reference"
                )
                total_links = len(in_text_statuses) + uncited_cnt + dup_cnt
                if total_links <= 0:
                    return 1.0
                pen_sum = (
                    sum(penalty_table.get(st, 0.0) for st in in_text_statuses)
                    + uncited_cnt * penalty_table.get("uncited_reference", 0.0)
                    + dup_cnt * penalty_table.get("duplicate_reference", 0.0)
                )
                res_val = max(0.0, 1.0 - pen_sum / total_links)
                if (
                    target_verdicts
                    and uncited_cnt == len(target_verdicts)
                    and "matched" not in in_text_statuses
                ):
                    res_val = min(res_val, 0.50)
                return res_val

            if not target_verdicts:
                return 1.0
            total_penalty = sum(
                penalty_table.get(v.mapping_status or "matched", 0.0)
                for v in target_verdicts
            )
            return max(0.0, 1.0 - total_penalty / len(target_verdicts))

        def _compute_format_consistency_fallback(target_verdicts: list[VerdictRecord]) -> float:
            if "format_consistency" in existing_comps and existing_comps["format_consistency"] is not None:
                return float(existing_comps["format_consistency"])
            if essay.style_profile_json:
                try:
                    sp = json.loads(essay.style_profile_json)
                    if isinstance(sp, dict) and sp.get("style"):
                        st_val = str(sp.get("style") or "").upper()
                        conf_val = float(sp.get("confidence", 0.0) or 0.0)
                        if "MIXED" in st_val:
                            return 0.4
                        if "UNKNOWN" in st_val:
                            return 0.5
                        return min(1.0, max(0.0, 0.8 + 0.2 * conf_val))
                except (json.JSONDecodeError, TypeError, ValueError):
                    pass
            inconsistent_cnt = sum(
                1
                for v in target_verdicts
                if (v.mapping_status or "matched") == "style_inconsistent"
            )
            if inconsistent_cnt > 0 and target_verdicts:
                return max(0.3, 1.0 - inconsistent_cnt / len(target_verdicts))
            return 0.8

        def _verdict_has_identifier(v: VerdictRecord, feats: dict[str, Any]) -> bool:
            if doi_by_raw.get(v.citation_raw) or url_by_raw.get(v.citation_raw):
                return True
            if feats.get("checked_url") or feats.get("cited_url") or feats.get("url"):
                return True
            raw_txt = v.citation_raw or ""
            return bool(
                _re.search(r"\b10\.\d{4,9}/\S+", raw_txt)
                or _re.search(r"https?://\S+", raw_txt, _re.IGNORECASE)
            )

        def _verdict_identifier_is_broken(
            v: VerdictRecord, rules_set: set[str], feats: dict[str, Any]
        ) -> bool:
            if bool(getattr(v, "is_overridden", False)) and v.label == "verified":
                return False
            url_stat = feats.get("url_status")
            return bool(
                (rules_set & invalid_id_rules)
                or bool(getattr(v, "domain_exception", False))
                or url_stat in ("dead_link", "fake_domain")
            )

        academic_verdicts = [v for v in verdicts if v.label != "resource"]
        n_academic = len(academic_verdicts)

        if n_academic == 0:
            # Resource-only bibliography (e.g. Vietnamese legal statutes or web resources):
            # align with CISCalculator.compute so overriding never crashes CIS to 0.0%!
            res_link_consistency = _compute_link_consistency_for_records(verdicts)
            res_format_consistency = _compute_format_consistency_fallback(verdicts)

            with_id = 0
            valid_id = 0
            for v in verdicts:
                feats = _verdict_record_features(v)
                if not _verdict_has_identifier(v, feats):
                    continue
                with_id += 1
                rules_set = set(_verdict_record_rules(v))
                if not _verdict_identifier_is_broken(v, rules_set, feats):
                    valid_id += 1
            res_id_validity = (valid_id / with_id) if with_id > 0 else 1.0

            has_mapping_info = any(v.mapping_status is not None for v in verdicts)
            if in_text_citations and len(verdicts) >= 3 and has_mapping_info:
                cited_res = sum(
                    1
                    for v in verdicts
                    if (v.mapping_status or "")
                    in ("matched", "in_text_mismatch", "ambiguous_mapping")
                )
                cited_ratio = cited_res / len(verdicts)
                res_verified = (0.5 + 0.5 * cited_ratio) * res_id_validity
                res_meta = (0.5 + 0.5 * cited_ratio) * res_id_validity
            else:
                res_verified = res_id_validity
                res_meta = res_id_validity

            res_score = round(
                (
                    res_verified * w.verified_ratio
                    + res_meta * w.metadata_accuracy
                    + res_link_consistency * w.in_text_bib_consistency
                    + res_format_consistency * w.format_consistency
                    + res_id_validity * w.identifier_validity
                )
                * 100.0,
                2,
            )
            cis_dict = {
                "score": res_score,
                "components": {
                    "verified_ratio": round(res_verified, 4),
                    "metadata_accuracy": round(res_meta, 4),
                    "in_text_bib_consistency": round(res_link_consistency, 4),
                    "format_consistency": round(res_format_consistency, 4),
                    "identifier_validity": round(res_id_validity, 4),
                },
                "weights_used": existing_cis.get("weights_used") or w.model_dump(),
                "num_citations": len(verdicts),
                "num_unresolved": 0,
                "disclaimer": existing_cis.get("disclaimer", ""),
            }
        else:
            verified = sum(1 for v in academic_verdicts if v.label == "verified")
            incomplete_meta_err = sum(
                1
                for v in academic_verdicts
                if v.label == "metadata_error"
                and "R-INCOMPLETE-METADATA" in _verdict_record_rules(v)
            )
            other_meta_err = sum(
                1
                for v in academic_verdicts
                if v.label == "metadata_error"
                and "R-INCOMPLETE-METADATA" not in _verdict_record_rules(v)
            )
            halluc = sum(1 for v in academic_verdicts if v.label == "suspected_hallucination")
            num_unresolved = sum(1 for v in academic_verdicts if v.label == "unresolved")

            verified_ratio = verified / n_academic
            effective_meta_penalty = (
                0.50 * other_meta_err + 0.75 * incomplete_meta_err + 1.00 * halluc
            )
            metadata_accuracy = max(0.0, 1.0 - effective_meta_penalty / n_academic)

            in_text_bib_consistency = _compute_link_consistency_for_records(academic_verdicts)
            format_consistency = _compute_format_consistency_fallback(academic_verdicts)

            with_identifier = 0
            with_identifier_valid = 0
            for v in academic_verdicts:
                feats = _verdict_record_features(v)
                if not _verdict_has_identifier(v, feats):
                    continue
                with_identifier += 1
                rules_set = set(_verdict_record_rules(v))
                if not _verdict_identifier_is_broken(v, rules_set, feats) and v.label in (
                    "verified",
                    "metadata_error",
                ):
                    with_identifier_valid += 1

            identifier_validity = (
                (with_identifier_valid / with_identifier)
                if with_identifier > 0
                else float(existing_comps.get("identifier_validity", 1.0))
            )

            score = round(
                (
                    verified_ratio * w.verified_ratio
                    + metadata_accuracy * w.metadata_accuracy
                    + in_text_bib_consistency * w.in_text_bib_consistency
                    + format_consistency * w.format_consistency
                    + identifier_validity * w.identifier_validity
                )
                * 100.0,
                2,
            )
            cis_dict = {
                "score": score,
                "components": {
                    "verified_ratio": round(verified_ratio, 4),
                    "metadata_accuracy": round(metadata_accuracy, 4),
                    "in_text_bib_consistency": round(in_text_bib_consistency, 4),
                    "format_consistency": round(format_consistency, 4),
                    "identifier_validity": round(identifier_validity, 4),
                },
                "weights_used": existing_cis.get("weights_used") or w.model_dump(),
                "num_citations": n_academic,
                "num_unresolved": num_unresolved,
                "disclaimer": existing_cis.get("disclaimer", ""),
            }

        essay.cis_json = json.dumps(cis_dict, ensure_ascii=False)
        self.session.flush()
        return cis_dict

    def log_audit(
        self,
        verdict_id: int,
        original_label: str,
        new_label: str,
        user: str,
        note: str | None = None,
    ) -> AuditLog:
        """Append-only audit row. Never update or delete via repository."""
        row = AuditLog(
            verdict_id=verdict_id,
            original_label=original_label,
            new_label=new_label,
            user=user,
            note=note,
        )
        self.session.add(row)
        return row

    def list_audit_log(
        self,
        limit: int = 50,
        offset: int = 0,
        user_filter: str | None = None,
    ) -> list[AuditLog]:
        """Return audit rows newest-first, optionally filtered by user."""
        q = self.session.query(AuditLog)
        if user_filter:
            q = q.filter(AuditLog.user == user_filter)
        return q.order_by(AuditLog.logged_at.desc()).limit(limit).offset(offset).all()

    def get_audit_stats(self, user_filter: str | None = None) -> dict[str, int]:
        """Return fast SQL COUNT(*) and COUNT(DISTINCT user) over audit_logs."""
        q = self.session.query(
            func.count(AuditLog.id),
            func.count(func.distinct(AuditLog.user)),
        )
        if user_filter:
            q = q.filter(AuditLog.user == user_filter)
        row = q.one()
        return {
            "total_events": int(row[0] or 0),
            "unique_actors": int(row[1] or 0),
        }

    def get_citations(self, essay_id: int) -> list[CitationRecord]:
        """Return extracted citations in insertion order."""
        return list(
            self.session.query(CitationRecord)
            .filter(CitationRecord.essay_id == essay_id)
            .order_by(CitationRecord.id)
            .all()
        )

    # -- commit --

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()

    # -- Users --

    def get_user_by_username(self, username: str) -> User | None:
        normalized = username.strip().lower()
        if not normalized:
            return None
        return (
            self.session.query(User)
            .filter(func.lower(User.username) == normalized)
            .first()
        )

    def get_user_by_email(self, email: str) -> User | None:
        normalized = email.strip().lower()
        return (
            self.session.query(User)
            .filter(func.lower(User.email) == normalized)
            .first()
        )

    def get_user_by_google_id(self, google_id: str) -> User | None:
        normalized = google_id.strip()
        if not normalized:
            return None
        return (
            self.session.query(User)
            .filter(User.google_id == normalized)
            .first()
        )

    def get_user_by_id(self, user_id: int) -> User | None:
        return self.session.get(User, user_id)

    def get_users_by_ids(self, user_ids: list[int] | set[int]) -> dict[int, User]:
        """Batch fetch users by IDs in a single query to avoid N+1 lookups."""
        ids = [uid for uid in user_ids if uid is not None]
        if not ids:
            return {}
        return {
            u.id: u
            for u in self.session.query(User)
            .filter(User.id.in_(ids))
            .all()
        }

    def create_user(
        self,
        username: str,
        password_hash: str,
        role: str,
        email: str | None = None,
        full_name: str | None = None,
        is_active: bool = True,
        institution: str | None = None,
        can_override_verdicts: bool | None = None,
        email_verified: bool = True,
        plan_tier: str | None = None,
        google_id: str | None = None,
        auth_provider: str = "local",
        avatar_path: str | None = None,
        username_customized: bool | None = None,
        privacy_consented_at: datetime | None = None,
        privacy_policy_version: str | None = None,
    ) -> User:
        if can_override_verdicts is None:
            can_override_verdicts = role in ("admin", "teacher")
        if username_customized is None:
            username_customized = auth_provider != "google"
        resolved_tier = plan_tier or default_plan_for_role(role)
        user = User(
            username=username,
            password_hash=password_hash,
            role=role,
            email=email,
            full_name=full_name,
            avatar_path=avatar_path,
            is_active=1 if is_active else 0,
            institution=institution,
            can_override_verdicts=1 if can_override_verdicts else 0,
            email_verified=1 if email_verified else 0,
            plan_tier=resolved_tier,
            google_id=google_id,
            auth_provider=auth_provider,
            username_customized=1 if username_customized else 0,
            google_onboarded=1 if username_customized else 0,
            privacy_consented_at=privacy_consented_at,
            privacy_policy_version=privacy_policy_version,
        )
        self.session.add(user)
        self.session.flush()
        return user

    def update_user(self, user_id: int, **kwargs) -> User | None:
        user = self.session.get(User, user_id)
        if not user:
            return None
        nullable_fields = {
            "avatar_path",
            "billing_cycle",
            "current_period_start",
            "current_period_end",
            "stripe_subscription_id",
            "google_id",
            "privacy_consented_at",
            "privacy_policy_version",
        }
        for key, value in kwargs.items():
            if key not in _USER_UPDATABLE_FIELDS:
                raise ValueError(f"Disallowed user update field: {key!r}")
            if value is None and key not in nullable_fields:
                # Skip None values to keep partial-update semantics
                continue
            if (
                key in (
                    "is_active",
                    "can_override_verdicts",
                    "email_verified",
                    "cancel_at_period_end",
                    "username_customized",
                    "google_onboarded",
                )
                and isinstance(value, bool)
            ):
                value = 1 if value else 0
            setattr(user, key, value)
        self.session.flush()
        return user

    # -- Billing Transactions --

    def create_billing_transaction(
        self,
        user_id: int,
        stripe_session_id: str,
        plan_tier: str,
        billing_cycle: str,
        amount_usd: float,
        subtotal_usd: float | None = None,
        discount_usd: float = 0.0,
        promo_code: str | None = None,
        amount_vnd: int | None = None,
        currency: str = "usd",
        status: str = "pending",
        payment_mode: str = "stripe_demo",
        payment_method: str = "vnpay",
        card_brand: str | None = None,
        card_last4: str | None = None,
        billing_country: str | None = "VN",
        billing_zip: str | None = None,
    ) -> BillingTransaction:
        resolved_subtotal = float(subtotal_usd if subtotal_usd is not None else amount_usd)
        tx = BillingTransaction(
            user_id=user_id,
            stripe_session_id=stripe_session_id,
            plan_tier=plan_tier,
            billing_cycle=billing_cycle,
            subtotal_usd=resolved_subtotal,
            discount_usd=float(discount_usd or 0.0),
            promo_code=promo_code,
            amount_usd=float(amount_usd),
            amount_vnd=int(amount_vnd) if amount_vnd is not None else None,
            currency=currency,
            status=status,
            payment_mode=payment_mode,
            payment_method=payment_method,
            card_brand=card_brand,
            card_last4=card_last4,
            billing_country=billing_country,
            billing_zip=billing_zip,
        )
        self.session.add(tx)
        self.session.flush()
        return tx

    def get_billing_transaction_by_session(
        self, stripe_session_id: str
    ) -> BillingTransaction | None:
        return (
            self.session.query(BillingTransaction)
            .filter(BillingTransaction.stripe_session_id == stripe_session_id)
            .first()
        )

    def get_billing_transaction_by_vnp_txn_ref(
        self, vnp_txn_ref: str
    ) -> BillingTransaction | None:
        normalized = (vnp_txn_ref or "").strip()
        if not normalized:
            return None
        tx = (
            self.session.query(BillingTransaction)
            .filter(BillingTransaction.vnp_txn_ref == normalized)
            .first()
        )
        if tx is not None:
            return tx
        # Fallback: check if vnp_TxnRef matches stripe_session_id directly
        return self.get_billing_transaction_by_session(normalized)

    def list_billing_transactions_for_user(
        self, user_id: int, limit: int = 50
    ) -> list[BillingTransaction]:
        return list(
            self.session.query(BillingTransaction)
            .filter(BillingTransaction.user_id == user_id)
            .order_by(BillingTransaction.created_at.desc())
            .limit(limit)
            .all()
        )

    # -- Promo Codes (6-char discount codes) --

    def generate_unique_promo_code(self) -> str:
        """Generate a unique 6-character uppercase alphanumeric promo code."""
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        for _ in range(50):
            candidate = "".join(secrets.choice(alphabet) for _ in range(6))
            if not self.get_promo_code_by_code(candidate):
                return candidate
        return secrets.token_hex(3).upper()

    def get_promo_code_by_code(self, code: str) -> PromoCode | None:
        normalized = (code or "").strip().upper()
        if not normalized:
            return None
        return (
            self.session.query(PromoCode)
            .filter(func.upper(PromoCode.code) == normalized)
            .first()
        )

    def get_promo_code_by_id(self, promo_id: int) -> PromoCode | None:
        return self.session.get(PromoCode, promo_id)

    def list_promo_codes(self) -> list[PromoCode]:
        return list(
            self.session.query(PromoCode)
            .order_by(PromoCode.created_at.desc(), PromoCode.id.desc())
            .all()
        )

    def create_promo_code(
        self,
        code: str,
        discount_type: str,
        discount_value: float,
        description: str | None = None,
        max_discount_usd: float | None = None,
        min_amount_usd: float = 0.0,
        applicable_tiers: str = "all",
        applicable_cycles: str = "all",
        max_uses: int | None = None,
        max_uses_per_user: int = 1,
        is_active: bool = True,
        expires_at: datetime | None = None,
        created_by: int | None = None,
    ) -> PromoCode:
        promo = PromoCode(
            code=code.strip().upper(),
            description=description,
            discount_type=discount_type,
            discount_value=float(discount_value),
            max_discount_usd=float(max_discount_usd) if max_discount_usd is not None else None,
            min_amount_usd=float(min_amount_usd or 0.0),
            applicable_tiers=applicable_tiers,
            applicable_cycles=applicable_cycles,
            max_uses=int(max_uses) if max_uses is not None else None,
            max_uses_per_user=max(1, int(max_uses_per_user or 1)),
            used_count=0,
            is_active=1 if is_active else 0,
            expires_at=expires_at,
            created_by=created_by,
        )
        self.session.add(promo)
        self.session.flush()
        return promo

    def update_promo_code(self, promo_id: int, **kwargs: Any) -> PromoCode | None:
        promo = self.get_promo_code_by_id(promo_id)
        if not promo:
            return None
        nullable_fields = {"description", "max_discount_usd", "max_uses", "expires_at"}
        for key, value in kwargs.items():
            if key not in _PROMO_UPDATABLE_FIELDS:
                raise ValueError(f"Disallowed promo code update field: {key!r}")
            if value is None and key not in nullable_fields:
                continue
            if key == "is_active" and isinstance(value, bool):
                value = 1 if value else 0
            if key == "code" and isinstance(value, str):
                value = value.strip().upper()
            setattr(promo, key, value)
        self.session.flush()
        return promo

    def delete_promo_code(self, promo_id: int) -> bool:
        promo = self.get_promo_code_by_id(promo_id)
        if not promo:
            return False
        self.session.delete(promo)
        self.session.flush()
        return True

    def count_user_promo_redemptions(self, promo_code_id: int, user_id: int) -> int:
        return (
            self.session.query(PromoRedemption)
            .filter(
                PromoRedemption.promo_code_id == promo_code_id,
                PromoRedemption.user_id == user_id,
            )
            .count()
        )

    def get_promo_redemption_by_tx(
        self, promo_code_id: int, transaction_id: int
    ) -> PromoRedemption | None:
        return (
            self.session.query(PromoRedemption)
            .filter(
                PromoRedemption.promo_code_id == promo_code_id,
                PromoRedemption.transaction_id == transaction_id,
            )
            .first()
        )

    def record_promo_redemption(
        self,
        promo: PromoCode,
        user_id: int,
        transaction_id: int,
        discount_usd: float,
    ) -> PromoRedemption:
        existing = self.get_promo_redemption_by_tx(promo.id, transaction_id)
        if existing:
            return existing
        from sqlalchemy import or_

        max_per_user = max(1, int(promo.max_uses_per_user or 1))
        if self.count_user_promo_redemptions(promo.id, user_id) >= max_per_user:
            raise ValueError(
                f"Promo code '{promo.code}' has reached its per-user redemption limit."
            )

        updated_rows = (
            self.session.query(PromoCode)
            .filter(
                PromoCode.id == promo.id,
                or_(
                    PromoCode.max_uses.is_(None),
                    func.coalesce(PromoCode.used_count, 0) < PromoCode.max_uses,
                ),
            )
            .update(
                {PromoCode.used_count: func.coalesce(PromoCode.used_count, 0) + 1},
                synchronize_session=False,
            )
        )
        if updated_rows == 0:
            raise ValueError(
                f"Promo code '{promo.code}' has reached its maximum redemption limit."
            )
        self.session.refresh(promo)
        redemption = PromoRedemption(
            promo_code_id=promo.id,
            user_id=user_id,
            transaction_id=transaction_id,
            code=promo.code,
            discount_usd=round(float(discount_usd), 2),
        )
        self.session.add(redemption)
        self.session.flush()
        return redemption

    def get_promo_summary_stats(self) -> dict[str, Any]:
        total_codes = self.session.query(func.count(PromoCode.id)).scalar() or 0
        active_codes = (
            self.session.query(func.count(PromoCode.id))
            .filter(PromoCode.is_active == 1)
            .scalar()
            or 0
        )
        total_redemptions = int(
            self.session.query(func.coalesce(func.sum(PromoCode.used_count), 0)).scalar()
            or 0
        )
        total_discount_usd = float(
            self.session.query(func.coalesce(func.sum(PromoRedemption.discount_usd), 0.0)).scalar()
            or 0.0
        )
        return {
            "total_codes": int(total_codes),
            "active_codes": int(active_codes),
            "total_redemptions": total_redemptions,
            "total_discount_usd": round(total_discount_usd, 2),
        }

    def update_last_login(self, user_id: int) -> None:
        from datetime import datetime
        user = self.session.get(User, user_id)
        if user:
            user.last_login_at = datetime.now(UTC)
            self.session.flush()

    def delete_user(self, user_id: int) -> bool:
        from integrity_checker.api.progress import (
            get_pipeline_admission_controller,
            get_tracker,
        )
        from integrity_checker.api.routes import essays as essays_routes
        from integrity_checker.api.services.avatar_service import get_avatar_service

        user = self.session.get(User, user_id)
        if not user:
            return False

        # Best-effort cleanup of local avatar file
        if user.avatar_path:
            get_avatar_service().delete(user.avatar_path)

        # 1. Separate personal unreviewed essays from institutional/reviewed essays.
        # Class submissions to surviving classes (owned by another teacher) or essays
        # with teacher-overridden verdicts MUST preserve their grading & AuditLog evidence
        # (anonymize user_id=None rather than cascading delete).
        owned_class_ids: set[int] = {
            int(row[0])
            for row in self.session.query(Class.id)
            .filter(Class.teacher_id == user_id)
            .all()
        }
        owned_essays = (
            self.session.query(EssayRecord.id, EssayRecord.class_id)
            .filter(EssayRecord.user_id == user_id)
            .all()
        )
        all_owned_ids = [int(row[0]) for row in owned_essays]
        overridden_essay_ids: set[int] = set()
        if all_owned_ids:
            overridden_essay_ids = {
                int(row[0])
                for row in self.session.query(VerdictRecord.essay_id)
                .filter(
                    VerdictRecord.essay_id.in_(all_owned_ids),
                    VerdictRecord.is_overridden == 1,
                )
                .distinct()
                .all()
            }
        preserved_essay_ids = [
            int(eid)
            for eid, cid in owned_essays
            if (cid is not None and int(cid) not in owned_class_ids)
            or int(eid) in overridden_essay_ids
        ]
        essay_ids = [
            int(eid)
            for eid, cid in owned_essays
            if (cid is None or int(cid) in owned_class_ids)
            and int(eid) not in overridden_essay_ids
        ]
        if preserved_essay_ids:
            self.session.query(EssayRecord).filter(
                EssayRecord.id.in_(preserved_essay_ids)
            ).update({EssayRecord.user_id: None}, synchronize_session=False)
        if essay_ids:
            verdict_ids = [
                row[0]
                for row in self.session.query(VerdictRecord.id)
                .filter(VerdictRecord.essay_id.in_(essay_ids))
                .all()
            ]
            if verdict_ids:
                self.session.query(AuditLog).filter(
                    AuditLog.verdict_id.in_(verdict_ids)
                ).delete(synchronize_session=False)
            self.session.query(VerdictRecord).filter(
                VerdictRecord.essay_id.in_(essay_ids)
            ).delete(synchronize_session=False)
            self.session.query(CitationRecord).filter(
                CitationRecord.essay_id.in_(essay_ids)
            ).delete(synchronize_session=False)
            self.session.query(EssayRecord).filter(
                EssayRecord.id.in_(essay_ids)
            ).delete(synchronize_session=False)

            tracker = get_tracker()
            admission_ctrl = get_pipeline_admission_controller()
            for eid in essay_ids:
                admission_ctrl.cancel(eid)
                tracker.clear(eid)
                for ext in essays_routes.ALLOWED_UPLOAD_EXTENSIONS:
                    persisted = essays_routes.UPLOADS_DIR / f"{eid}{ext}"
                    try:
                        persisted.unlink(missing_ok=True)
                    except OSError:
                        pass

        # 2. Clean up classes taught by this user while preserving students' own essays
        for cls in self.list_classes_for_teacher(user_id):
            self.session.query(EssayRecord).filter(EssayRecord.class_id == cls.id).update(
                {EssayRecord.class_id: None}, synchronize_session=False
            )
            self.session.query(ClassMembership).filter(
                ClassMembership.class_id == cls.id
            ).delete(synchronize_session=False)
            self.session.delete(cls)

        # 3. Clean up promo redemptions / creator links (SQLite does not enforce FK cascade by default)
        self.session.query(PromoRedemption).filter(
            PromoRedemption.user_id == user_id
        ).delete(synchronize_session=False)
        self.session.query(PromoCode).filter(PromoCode.created_by == user_id).update(
            {PromoCode.created_by: None}, synchronize_session=False
        )

        self.session.delete(user)
        self.session.flush()
        return True

    def get_all_users(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[User]:
        q = self.session.query(User).order_by(User.id.asc())
        if offset > 0:
            q = q.offset(offset)
        if limit is not None:
            q = q.limit(limit)
        return list(q.all())

    def get_user_by_stripe_subscription_id(self, sub_id: str) -> User | None:
        cleaned = (sub_id or "").strip()
        if not cleaned:
            return None
        return (
            self.session.query(User)
            .filter(User.stripe_subscription_id == cleaned)
            .first()
        )

    def get_user_by_stripe_customer_id(self, customer_id: str) -> User | None:
        cleaned = (customer_id or "").strip()
        if not cleaned:
            return None
        return (
            self.session.query(User)
            .filter(User.stripe_customer_id == cleaned)
            .first()
        )

    def get_billing_transaction_by_payment_intent(
        self, payment_intent_id: str
    ) -> BillingTransaction | None:
        cleaned = (payment_intent_id or "").strip()
        if not cleaned:
            return None
        return (
            self.session.query(BillingTransaction)
            .filter(BillingTransaction.stripe_payment_intent_id == cleaned)
            .first()
        )

    # -- Sessions --

    def create_session(self, user_id: int, token: str, expires_at: datetime) -> Session:
        now = datetime.now(UTC)
        now_utc_naive = now.replace(tzinfo=None)
        self.session.execute(
            delete(Session)
            .where(Session.user_id == user_id, Session.expires_at < now_utc_naive)
            .execution_options(synchronize_session="fetch")
        )
        stored_token = hash_session_token(token)
        session = Session(user_id=user_id, token=stored_token, expires_at=expires_at)
        self.session.add(session)
        self.session.flush()
        return session

    def get_session_by_token(self, token: str) -> Session | None:
        clean = (token or "").strip()
        if not clean or clean.startswith("sha256:"):
            return None
        hashed = hash_session_token(clean)
        return (
            self.session.query(Session)
            .filter(Session.token.in_([hashed, clean]))
            .first()
        )

    def delete_session(self, token: str) -> bool:
        session = self.get_session_by_token(token)
        if not session:
            return False
        self.session.delete(session)
        self.session.flush()
        return True

    def delete_user_sessions(self, user_id: int) -> int:
        """Revoke all active JWT sessions for a user (e.g. after password reset)."""
        deleted = (
            self.session.query(Session)
            .filter(Session.user_id == user_id)
            .delete(synchronize_session=False)
        )
        self.session.flush()
        return deleted

    # -- Auth Tokens (Account Activation & Password Reset) --

    @staticmethod
    def hash_token(raw_token: str) -> str:
        """Compute deterministic SHA-256 hex digest of a raw URL-safe token."""
        return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()

    def create_auth_token(
        self,
        user_id: int,
        token_type: str,
        expires_at: datetime,
    ) -> tuple[str, AuthToken]:
        """Issue a new one-time token, prune expired rows, and invalidate prior unused tokens."""
        now = datetime.now(UTC)
        now_utc_naive = now.replace(tzinfo=None)
        self.session.execute(
            delete(AuthToken)
            .where(
                AuthToken.user_id == user_id,
                AuthToken.expires_at < now_utc_naive,
            )
            .execution_options(synchronize_session="fetch")
        )
        prior_unused = (
            self.session.query(AuthToken)
            .filter(
                AuthToken.user_id == user_id,
                AuthToken.token_type == token_type,
                AuthToken.used_at.is_(None),
            )
            .all()
        )
        for old_tok in prior_unused:
            old_tok.used_at = now

        raw_token = secrets.token_urlsafe(32)
        token_row = AuthToken(
            user_id=user_id,
            token_hash=self.hash_token(raw_token),
            token_type=token_type,
            expires_at=expires_at,
        )
        self.session.add(token_row)
        self.session.flush()
        return raw_token, token_row

    def get_auth_token(self, raw_token: str, token_type: str) -> AuthToken | None:
        """Look up an AuthToken by its raw token string and expected type."""
        if not raw_token or not raw_token.strip():
            return None
        token_hash = self.hash_token(raw_token)
        return (
            self.session.query(AuthToken)
            .filter(
                AuthToken.token_hash == token_hash,
                AuthToken.token_type == token_type,
            )
            .first()
        )

    def get_latest_auth_token_for_user(
        self, user_id: int, token_type: str
    ) -> AuthToken | None:
        """Return the most recently created token of ``token_type`` for ``user_id``."""
        return (
            self.session.query(AuthToken)
            .filter(
                AuthToken.user_id == user_id,
                AuthToken.token_type == token_type,
            )
            .order_by(AuthToken.created_at.desc(), AuthToken.id.desc())
            .first()
        )

    def mark_auth_token_used(self, token_row: AuthToken) -> None:
        """Mark a token as consumed."""
        token_row.used_at = datetime.now(UTC)
        self.session.flush()

    # -- Personal Developer API Keys (X-API-Key) --

    def create_api_key(
        self,
        user_id: int,
        name: str,
        expires_in_days: int = 90,
    ) -> tuple[str, ApiKey]:
        """Issue a new personal API key (`citra_live_...`), storing only its SHA-256 hash."""
        raw_key = f"citra_live_{secrets.token_urlsafe(24)}"
        key_prefix = raw_key[:16]
        key_hash = self.hash_token(raw_key)
        safe_days = max(1, min(365, int(expires_in_days or 90)))
        key_row = ApiKey(
            user_id=user_id,
            name=name.strip(),
            key_prefix=key_prefix,
            key_hash=key_hash,
            expires_at=datetime.now(UTC) + timedelta(days=safe_days),
            is_active=1,
        )
        self.session.add(key_row)
        self.session.flush()
        return raw_key, key_row

    def list_api_keys(self, user_id: int) -> list[ApiKey]:
        """List active personal API keys for a user, newest first."""
        return list(
            self.session.query(ApiKey)
            .filter(ApiKey.user_id == user_id, ApiKey.is_active == 1)
            .order_by(ApiKey.created_at.desc(), ApiKey.id.desc())
            .all()
        )

    def get_active_api_key_by_raw(self, raw_key: str) -> ApiKey | None:
        """Look up an active, unexpired ApiKey row by its raw secret string."""
        if not raw_key or not raw_key.strip():
            return None
        key_hash = self.hash_token(raw_key)
        row = (
            self.session.query(ApiKey)
            .filter(ApiKey.key_hash == key_hash, ApiKey.is_active == 1)
            .first()
        )
        if row is None:
            return None
        exp = getattr(row, "expires_at", None)
        if exp is not None:
            exp_utc = exp.replace(tzinfo=UTC) if exp.tzinfo is None else exp
            if exp_utc < datetime.now(UTC):
                row.is_active = False
                self.session.flush()
                return None
        return row

    def revoke_api_key(self, user_id: int, key_id: int) -> bool:
        """Revoke and delete a personal API key owned by `user_id`."""
        row = (
            self.session.query(ApiKey)
            .filter(ApiKey.id == key_id, ApiKey.user_id == user_id)
            .first()
        )
        if not row:
            return False
        self.session.delete(row)
        self.session.flush()
        return True

    def revoke_user_api_keys(self, user_id: int) -> int:
        """Revoke and delete all personal API keys owned by `user_id`."""
        deleted = (
            self.session.query(ApiKey)
            .filter(ApiKey.user_id == user_id)
            .delete(synchronize_session=False)
        )
        self.session.flush()
        return deleted

    def has_overridden_verdicts(self, essay_id: int) -> bool:
        """Return True if the essay has any manually overridden verdict."""
        return (
            self.session.query(VerdictRecord.id)
            .filter(
                VerdictRecord.essay_id == essay_id,
                VerdictRecord.is_overridden == 1,
            )
            .first()
            is not None
        )

    # -- Revocable Essay Share Tokens --

    def create_share_token(
        self,
        essay_id: int,
        created_by: int | None,
        expires_at: datetime,
    ) -> tuple[str, EssayShareToken]:
        """Create a revocable 256-bit random share token (only SHA-256 stored in DB)."""
        raw_token = f"sh2_{secrets.token_urlsafe(32)}"
        row = EssayShareToken(
            essay_id=essay_id,
            token_hash=self.hash_token(raw_token),
            created_by=created_by,
            expires_at=expires_at,
            revoked_at=None,
        )
        self.session.add(row)
        self.session.flush()
        return raw_token, row

    def get_active_share_token(self, raw_token: str) -> EssayShareToken | None:
        """Resolve an active, non-revoked, non-expired DB-backed share token."""
        if not raw_token or not raw_token.strip():
            return None
        row = (
            self.session.query(EssayShareToken)
            .filter(
                EssayShareToken.token_hash == self.hash_token(raw_token),
                EssayShareToken.revoked_at.is_(None),
            )
            .first()
        )
        if row is None:
            return None
        exp = row.expires_at
        exp_utc = exp.replace(tzinfo=UTC) if exp.tzinfo is None else exp
        if exp_utc < datetime.now(UTC):
            return None
        return row

    def revoke_essay_share_tokens(self, essay_id: int) -> int:
        """Revoke all active public share tokens for an essay."""
        now = datetime.now(UTC)
        updated = (
            self.session.query(EssayShareToken)
            .filter(
                EssayShareToken.essay_id == essay_id,
                EssayShareToken.revoked_at.is_(None),
            )
            .update({EssayShareToken.revoked_at: now}, synchronize_session=False)
        )
        self.session.flush()
        return int(updated or 0)

    # -- Append-only Security Audit Events --

    def log_security_event(
        self,
        action: str,
        *,
        actor_id: int | None = None,
        actor_username: str | None = None,
        actor_role: str | None = None,
        target_type: str | None = None,
        target_id: str | int | None = None,
        ip_address: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> SecurityAuditEvent:
        """Persist an immutable security audit event decoupled from CASCADE deletes."""
        if request_id is None:
            try:
                from integrity_checker.logging import get_request_id

                rid = get_request_id()
                request_id = None if rid in ("", "-") else rid
            except Exception:
                request_id = None
        row = SecurityAuditEvent(
            actor_id=actor_id,
            actor_username=(actor_username or None),
            actor_role=(actor_role or None),
            action=action[:80],
            target_type=(target_type[:50] if target_type else None),
            target_id=(str(target_id)[:120] if target_id is not None else None),
            ip_address=(ip_address[:64] if ip_address else None),
            request_id=(request_id[:128] if request_id else None),
            metadata_json=json.dumps(metadata, ensure_ascii=False, default=str) if metadata else None,
        )
        self.session.add(row)
        self.session.flush()
        return row

    def list_security_events(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        action: str | None = None,
    ) -> list[SecurityAuditEvent]:
        q = self.session.query(SecurityAuditEvent)
        if action:
            q = q.filter(SecurityAuditEvent.action == action)
        return list(
            q.order_by(SecurityAuditEvent.created_at.desc(), SecurityAuditEvent.id.desc())
            .offset(max(0, offset))
            .limit(max(1, min(500, limit)))
            .all()
        )

    # -- Stripe Webhook Idempotency Ledger --

    def record_stripe_event_if_new(self, event_id: str, event_type: str) -> bool:
        """Record a Stripe event ID once (concurrency-safe); returns False if already processed."""
        from sqlalchemy.exc import IntegrityError

        clean_id = (event_id or "").strip()
        if not clean_id:
            return False
        existing = (
            self.session.query(ProcessedStripeEvent.id)
            .filter(ProcessedStripeEvent.event_id == clean_id)
            .first()
        )
        if existing is not None:
            return False
        try:
            with self.session.begin_nested():
                self.session.add(
                    ProcessedStripeEvent(
                        event_id=clean_id[:128],
                        event_type=(event_type or "unknown")[:80],
                    )
                )
                self.session.flush()
            return True
        except IntegrityError:
            return False

    def get_latest_paid_transaction_for_user(self, user_id: int) -> BillingTransaction | None:
        return (
            self.session.query(BillingTransaction)
            .filter(
                BillingTransaction.user_id == user_id,
                BillingTransaction.status == "succeeded",
            )
            .order_by(BillingTransaction.paid_at.desc(), BillingTransaction.id.desc())
            .first()
        )

    # -- Essays with user_id --

    def create_essay_with_user(
        self,
        filename: str,
        num_pages: int,
        user_id: int | None,
        class_id: int | None = None,
    ) -> EssayRecord:
        essay = EssayRecord(
            filename=filename,
            num_pages=num_pages,
            user_id=user_id,
            class_id=class_id,
        )
        self.session.add(essay)
        self.session.flush()
        # Defensive cleanup in case SQLite reused a deleted essay's ID
        self.session.query(CitationRecord).filter(
            CitationRecord.essay_id == essay.id
        ).delete(synchronize_session=False)
        self.session.query(VerdictRecord).filter(
            VerdictRecord.essay_id == essay.id
        ).delete(synchronize_session=False)
        return essay

    def update_essay_pipeline_output(
        self, essay_id: int, style_profile: dict | None = None, cis: dict | None = None
    ) -> None:
        """Persist full pipeline output (style_profile + cis) into essay row."""
        essay = self.session.get(EssayRecord, essay_id)
        if not essay:
            return
        if style_profile is not None:
            essay.style_profile_json = json.dumps(style_profile, ensure_ascii=False, default=str)
        if cis is not None:
            essay.cis_json = json.dumps(cis, ensure_ascii=False, default=str)
        self.session.flush()

    def get_user_essays(self, user_id: int) -> list[EssayRecord]:
        return list(
            self.session.query(EssayRecord)
            .filter(EssayRecord.user_id == user_id)
            .order_by(EssayRecord.uploaded_at.desc())
            .all()
        )

    def get_all_essays(self) -> list[EssayRecord]:
        return list(
            self.session.query(EssayRecord)
            .order_by(EssayRecord.uploaded_at.desc())
            .all()
        )

    # -- Essay dedupe --

    @staticmethod
    def _essay_quality(
        essay: EssayRecord,
        citation_counts: dict[int, int],
    ) -> tuple[int, int, str, int]:
        """Rank key for keeping the best copy of a duplicated upload.

        Surfaces active ``queued``/``processing`` re-uploads immediately, keeps
        recent ``failed`` attempts on equal footing with completed uploads so a
        newer failed upload is never silently hidden behind an older copy in
        listing views, and still demotes abandoned empty ``completed`` rows.
        """
        uploaded = essay.uploaded_at.isoformat() if essay.uploaded_at else ""
        status_low = (getattr(essay, "job_status", None) or "completed").strip().lower()
        has_results = 1 if (citation_counts.get(essay.id, 0) > 0 or bool(essay.cis_json)) else 0
        if status_low in ("queued", "processing"):
            quality_tier = 2
        elif has_results or status_low == "failed":
            quality_tier = 1
        else:
            quality_tier = 0
        return (quality_tier, 1 if uploaded else 0, uploaded, essay.id or 0)

    def get_all_essays_deduped(
        self,
        user_id: int | None = None,
        user_ids: list[int] | None = None,
        completed_only: bool = False,
        teacher_id: int | None = None,
    ) -> list[tuple[EssayRecord, list[int]]]:
        """Group essays by filename (scoped per user), keeping the best copy.

        Re-uploading the same PDF currently creates a new ``essays`` row every
        time, which inflates statistics (e.g. ``TranThanhPhuoc_...pdf`` ×4).
        This returns one entry per filename with the duplicate ids so callers
        can hide/delete them.

        Returns:
            list of ``(canonical_essay, duplicate_ids)`` ordered by the
            canonical essay's ``uploaded_at`` descending.
        """
        from sqlalchemy import or_

        query = self.session.query(EssayRecord)
        if completed_only:
            query = query.filter(
                or_(EssayRecord.job_status == "completed", EssayRecord.job_status.is_(None))
            )
        if teacher_id is not None:
            teacher_class_ids = [
                c.id for c in self.list_classes_for_teacher(teacher_id) if c.id is not None
            ]
            teacher_conds = [EssayRecord.user_id == teacher_id]
            if teacher_class_ids:
                teacher_conds.append(EssayRecord.class_id.in_(teacher_class_ids))
            query = query.filter(or_(*teacher_conds))
        elif user_ids is not None:
            if not user_ids:
                return []
            query = query.filter(EssayRecord.user_id.in_(user_ids))
        elif user_id is not None:
            query = query.filter(EssayRecord.user_id == user_id)
        essays = list(query.order_by(EssayRecord.uploaded_at.desc()).all())
        if not essays:
            return []

        from sqlalchemy import func

        essay_ids = [e.id for e in essays if e.id is not None]
        counts: dict[int, int] = {}
        if essay_ids:
            counts = {
                row[0]: row[1]
                for row in self.session.query(
                    CitationRecord.essay_id, func.count(CitationRecord.id)
                )
                .filter(CitationRecord.essay_id.in_(essay_ids))
                .group_by(CitationRecord.essay_id)
                .all()
            }

        groups: dict[tuple[int | None, str], list[EssayRecord]] = {}
        for essay in essays:
            groups.setdefault((essay.user_id, essay.filename), []).append(essay)

        result: list[tuple[EssayRecord, list[int]]] = []
        for copies in groups.values():
            best = max(copies, key=lambda e: self._essay_quality(e, counts))
            duplicates = [e.id for e in copies if e.id != best.id]
            result.append((best, duplicates))

        result.sort(
            key=lambda item: item[0].uploaded_at or datetime.min.replace(tzinfo=UTC),
            reverse=True,
        )
        return result

    def can_user_access_essay(self, user: User, essay: EssayRecord) -> bool:
        """Return True if ``user`` owns ``essay``, is admin, or teaches the scoped class.

        Teachers can strictly access ONLY essays explicitly submitted to one of their
        own classes (``essay.class_id in teacher_class_ids``) or essays they uploaded
        themselves. Unassigned personal student essays (``essay.class_id is None``)
        remain strictly private to the owning student and administrators (OWASP API1).
        """
        if user.role == "admin" or (essay.user_id is not None and essay.user_id == user.id):
            return True
        if user.role == "teacher":
            if essay.class_id is None:
                return False
            teacher_class_ids = {c.id for c in self.list_classes_for_teacher(user.id)}
            return essay.class_id in teacher_class_ids
        return False

    # -- Citation Cache --

    def get_cache_entry(self, cache_key: str, source: str) -> CitationCache | None:
        return self.session.query(CitationCache).filter(
            CitationCache.cache_key == cache_key,
            CitationCache.source == source
        ).first()

    def save_cache_entry(
        self, cache_key: str, source: str, raw_response: str, matched_fields: str | None = None
    ) -> CitationCache:
        existing = (
            self.session.query(CitationCache)
            .filter(CitationCache.cache_key == cache_key)
            .first()
        )
        if existing is not None:
            existing.source = source
            existing.raw_response = raw_response
            existing.matched_fields = matched_fields
            self.session.flush()
            return existing
        entry = CitationCache(
            cache_key=cache_key,
            source=source,
            raw_response=raw_response,
            matched_fields=matched_fields,
        )
        self.session.add(entry)
        self.session.flush()
        return entry

    def update_cache_hit(self, cache_key: str) -> None:
        entry = self.session.query(CitationCache).filter(CitationCache.cache_key == cache_key).first()
        if entry:
            entry.last_hit_at = datetime.now(UTC)
            entry.hit_count = (entry.hit_count or 0) + 1
            self.session.flush()

    def get_cache_stats(self) -> dict:
        now_ts = datetime.now(UTC).timestamp()
        by_source: dict[str, int] = {
            src: 0
            for src in [
                "crossref",
                "openalex",
                "dblp",
                "arxiv",
                "openlibrary",
                "europepmc",
                "datacite",
                "doi_ra",
                "doaj",
                "openaire_hal",
                "ncbi_biorxiv",
                "huggingface",
                "tech_standard",
                "wikidata_opencitations",
                "serpapi",
            ]
        }

        persistent_entries = 0
        expired_entries = 0
        persistent_hits = 0

        for src, hit_cnt, matched_fields, raw_response in self.session.query(
            CitationCache.source,
            CitationCache.hit_count,
            CitationCache.matched_fields,
            CitationCache.raw_response,
        ).all():
            persistent_hits += int(hit_cnt or 0)
            is_expired = False
            exp_val = None
            for blob in (matched_fields, raw_response):
                if not blob:
                    continue
                try:
                    parsed_blob = json.loads(blob)
                except Exception:  # noqa: BLE001
                    continue
                if isinstance(parsed_blob, dict) and "expires_at" in parsed_blob:
                    exp_val = parsed_blob.get("expires_at")
                    break
            if isinstance(exp_val, (int, float)):
                is_expired = now_ts >= float(exp_val)
            elif isinstance(exp_val, str) and exp_val.strip():
                try:
                    exp_dt = datetime.fromisoformat(exp_val.strip().replace("Z", "+00:00"))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=UTC)
                    is_expired = now_ts >= exp_dt.timestamp()
                except ValueError:
                    is_expired = False

            if is_expired:
                expired_entries += 1
            else:
                persistent_entries += 1

            if src:
                key = str(src)
                by_source[key] = by_source.get(key, 0) + 1

        total = persistent_entries + expired_entries

        local_papers_count = 0
        local_queries_count = 0
        local_hits_count = 0
        local_hit_rate_percent = 0.0
        local_corpus_by_source: dict[str, int] = {}
        try:
            from integrity_checker.database import LocalDatabase

            local_stats = LocalDatabase().get_stats()
            local_papers_count = int(local_stats.get("total_papers", 0) or 0)
            local_queries_count = int(local_stats.get("total_queries", 0) or 0)
            local_hit_rate_percent = float(local_stats.get("hit_rate_percent", 0.0) or 0.0)
            local_hits_count = int(
                local_stats.get(
                    "local_hits_count",
                    round(local_queries_count * local_hit_rate_percent / 100.0),
                )
                or 0
            )
            local_corpus_by_source = {
                str(k or "unknown"): int(v or 0)
                for k, v in (local_stats.get("source_counts") or {}).items()
            }
        except Exception:  # noqa: BLE001
            pass

        session_hits = 0
        session_misses = 0
        session_hit_rate_percent = 0.0
        wave0_entries = 0
        negative_cache_entries = 0
        singleflight_coalesced = 0
        try:
            from integrity_checker.api import deps
            from integrity_checker.api.routes import essays as essays_mod

            for candidate_pipeline in (
                getattr(deps, "_pipeline_singleton", None),
                getattr(essays_mod, "_pipeline", None),
            ):
                orch = (
                    getattr(candidate_pipeline, "orchestrator", None)
                    if candidate_pipeline is not None
                    else None
                )
                stats_fn = getattr(orch, "get_runtime_cache_stats", None) if orch is not None else None
                if callable(stats_fn):
                    rt_stats = stats_fn()
                    if isinstance(rt_stats, dict):
                        session_hits = int(rt_stats.get("session_hits", 0) or 0)
                        session_misses = int(rt_stats.get("session_misses", 0) or 0)
                        session_hit_rate_percent = float(
                            rt_stats.get("session_hit_rate_percent", 0.0) or 0.0
                        )
                        wave0_entries = int(rt_stats.get("wave0_entries", 0) or 0)
                        negative_cache_entries = int(
                            rt_stats.get("negative_cache_entries", 0) or 0
                        )
                        singleflight_coalesced = int(
                            rt_stats.get("singleflight_coalesced", 0) or 0
                        )
                        break
        except Exception:  # noqa: BLE001
            pass

        return {
            "total": total + local_papers_count,
            "dynamic_entries": total,
            "total_hits": persistent_hits + local_hits_count,
            "persistent_entries": persistent_entries,
            "expired_entries": expired_entries,
            "persistent_hits": persistent_hits,
            "avg_hit_count": round(persistent_hits / total, 2) if total > 0 else 0.0,
            "by_source": by_source,
            "session_hits": session_hits,
            "session_misses": session_misses,
            "session_hit_rate_percent": session_hit_rate_percent,
            "wave0_entries": wave0_entries,
            "negative_cache_entries": negative_cache_entries,
            "singleflight_coalesced": singleflight_coalesced,
            "local_papers_count": local_papers_count,
            "local_queries_count": local_queries_count,
            "local_hits_count": local_hits_count,
            "local_hit_rate_percent": local_hit_rate_percent,
            "local_corpus_by_source": local_corpus_by_source,
        }

    def clear_cache(self) -> int:
        count = self.session.query(CitationCache).delete()
        self.session.flush()
        return count

    # -- Classes (v1.15 — Phase 3 + v2.3 join_code) --

    def _generate_join_code(self) -> str:
        """Generate a high-entropy (40-bit) human-friendly join code like CITRA-4F8K9P2Q."""
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        for _ in range(30):
            suffix = "".join(secrets.choice(alphabet) for _ in range(8))
            candidate = f"CITRA-{suffix}"
            if not self.get_class_by_join_code(candidate):
                return candidate
        return f"CITRA-{secrets.token_hex(5).upper()}"

    def create_class(
        self,
        name: str,
        teacher_id: int,
        description: str | None = None,
        join_code: str | None = None,
    ) -> Class:
        code = (join_code or "").strip().upper() or self._generate_join_code()
        cls = Class(
            name=name,
            teacher_id=teacher_id,
            description=description,
            join_code=code,
        )
        self.session.add(cls)
        self.session.flush()
        return cls

    def get_class(self, class_id: int) -> Class | None:
        return self.session.get(Class, class_id)

    def get_class_by_name(self, name: str, teacher_id: int | None = None) -> Class | None:
        clean_name = (name or "").strip()
        if not clean_name:
            return None
        query = self.session.query(Class).filter(func.lower(Class.name) == clean_name.lower())
        if teacher_id is not None:
            query = query.filter(Class.teacher_id == teacher_id)
        return query.first()

    def update_class(
        self,
        class_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        update_description: bool = False,
    ) -> Class | None:
        cls = self.get_class(class_id)
        if not cls:
            return None
        if name is not None:
            cls.name = name.strip()
        if update_description:
            cls.description = description
        self.session.flush()
        return cls

    def delete_class(self, class_id: int) -> bool:
        cls = self.get_class(class_id)
        if not cls:
            return False
        self.session.query(EssayRecord).filter(EssayRecord.class_id == class_id).update(
            {EssayRecord.class_id: None}, synchronize_session=False
        )
        self.session.query(ClassMembership).filter(
            ClassMembership.class_id == class_id
        ).delete(synchronize_session=False)
        self.session.delete(cls)
        self.session.flush()
        return True

    def get_class_by_join_code(self, join_code: str) -> Class | None:
        normalized = (join_code or "").strip().upper()
        if not normalized:
            return None
        return (
            self.session.query(Class)
            .filter(func.upper(Class.join_code) == normalized)
            .first()
        )

    def regenerate_class_join_code(self, class_id: int) -> Class | None:
        cls = self.get_class(class_id)
        if not cls:
            return None
        cls.join_code = self._generate_join_code()
        self.session.flush()
        return cls

    def list_all_classes(self) -> list[Class]:
        return list(self.session.query(Class).order_by(Class.created_at.desc()).all())

    def list_classes_for_teacher(self, teacher_id: int) -> list[Class]:
        return list(
            self.session.query(Class)
            .filter(Class.teacher_id == teacher_id)
            .order_by(Class.created_at.desc())
            .all()
        )

    def list_teacher_classes(self, teacher_id: int) -> list[Class]:
        return self.list_classes_for_teacher(teacher_id)

    def list_classes_for_student(self, student_id: int) -> list[Class]:
        """Classes mà student là thành viên (qua ClassMembership)."""
        return list(
            self.session.query(Class)
            .join(ClassMembership, ClassMembership.class_id == Class.id)
            .filter(ClassMembership.student_id == student_id)
            .order_by(Class.created_at.desc())
            .all()
        )

    def add_student_to_class(self, class_id: int, student_id: int) -> ClassMembership:
        """Idempotent — if membership already exists, return existing row."""
        existing = (
            self.session.query(ClassMembership)
            .filter(
                ClassMembership.class_id == class_id,
                ClassMembership.student_id == student_id,
            )
            .first()
        )
        if existing:
            return existing
        membership = ClassMembership(class_id=class_id, student_id=student_id)
        self.session.add(membership)
        self.session.flush()
        return membership

    def remove_student_from_class(self, class_id: int, student_id: int) -> bool:
        membership = (
            self.session.query(ClassMembership)
            .filter(
                ClassMembership.class_id == class_id,
                ClassMembership.student_id == student_id,
            )
            .first()
        )
        if not membership:
            return False
        self.session.delete(membership)
        self.session.flush()
        return True

    def list_students_in_class(self, class_id: int) -> list[User]:
        return list(
            self.session.query(User)
            .join(ClassMembership, ClassMembership.student_id == User.id)
            .filter(ClassMembership.class_id == class_id)
            .order_by(User.username.asc())
            .all()
        )

    def list_all_students(self) -> list[User]:
        """List all users with role='user' (students), ordered by username."""
        return list(
            self.session.query(User)
            .filter(User.role == "user")
            .order_by(User.username.asc())
            .all()
        )

    def search_students_for_teacher(
        self,
        teacher_id: int,
        q: str | None = None,
        limit: int = 20,
        institution: str | None = None,
        restrict_institution: bool = True,
    ) -> list[User]:
        """Search students for a teacher per Contract C1 with institutional tenant isolation.

        When ``q`` is None or shorter than 2 chars after stripping, returns only
        students already enrolled in classes owned by ``teacher_id``.
        When ``len(q.strip()) >= 2``, performs a case-insensitive substring search
        across username, email, and full_name for users with ``role == 'user'``.
        If ``institution`` is configured on the teacher, cross-institution students
        belonging to a different institution are excluded.
        """
        from sqlalchemy import or_

        safe_limit = max(1, min(50, int(limit or 20)))
        cleaned_q = (q or "").strip()
        non_wildcard_q = re.sub(r"[%_\s\\]+", "", cleaned_q)
        if len(non_wildcard_q) < 2:
            return list(
                self.session.query(User)
                .join(ClassMembership, ClassMembership.student_id == User.id)
                .join(Class, Class.id == ClassMembership.class_id)
                .filter(
                    User.role == "user",
                    Class.teacher_id == teacher_id,
                )
                .distinct()
                .order_by(User.username.asc())
                .limit(safe_limit)
                .all()
            )
        escaped_q = re.sub(r"([\\%_])", r"\\\1", cleaned_q)
        pattern = f"%{escaped_q}%"
        query = self.session.query(User).filter(
            User.role == "user",
            or_(
                User.username.ilike(pattern, escape="\\"),
                User.email.ilike(pattern, escape="\\"),
                User.full_name.ilike(pattern, escape="\\"),
            ),
        )
        if restrict_institution:
            clean_inst = (institution or "").strip()
            if clean_inst:
                query = query.filter(
                    User.institution.is_not(None),
                    func.lower(func.trim(User.institution)) == clean_inst.lower(),
                )
            else:
                # A non-admin teacher without an institution must not enumerate students belonging to a named institution
                query = query.filter(
                    or_(
                        User.institution.is_(None),
                        func.trim(User.institution) == "",
                    )
                )
        return list(
            query.order_by(User.username.asc()).limit(safe_limit).all()
        )

    def count_students_in_class(self, class_id: int) -> int:
        return (
            self.session.query(ClassMembership)
            .filter(ClassMembership.class_id == class_id)
            .count()
        )

    def count_students_by_class_ids(
        self, class_ids: list[int] | set[int]
    ) -> dict[int, int]:
        """Batch count students per class in a single GROUP BY query."""
        ids = [cid for cid in class_ids if cid is not None]
        if not ids:
            return {}
        out: dict[int, int] = {cid: 0 for cid in ids}
        for cid, cnt in (
            self.session.query(
                ClassMembership.class_id, func.count(ClassMembership.id)
            )
            .filter(ClassMembership.class_id.in_(ids))
            .group_by(ClassMembership.class_id)
            .all()
        ):
            out[int(cid)] = int(cnt or 0)
        return out

    def count_pending_reviews_by_essay_ids(
        self, essay_ids: list[int] | set[int]
    ) -> int:
        """Count non-overridden flagged verdicts across a pre-computed set of essay IDs."""
        ids = [eid for eid in essay_ids if eid is not None]
        if not ids:
            return 0
        return int(
            self.session.scalar(
                select(func.count(VerdictRecord.id)).where(
                    VerdictRecord.essay_id.in_(ids),
                    VerdictRecord.is_overridden == 0,
                    VerdictRecord.label.in_(self._PENDING_REVIEW_LABELS),
                )
            )
            or 0
        )

    def _get_essay_ids_by_class_ids(
        self, class_ids: list[int] | set[int]
    ) -> dict[int, set[int]]:
        """Batch resolve essay IDs explicitly submitted to each class (excludes private class_id=NULL essays)."""
        ids = [int(cid) for cid in class_ids if cid is not None]
        if not ids:
            return {}
        out: dict[int, set[int]] = {cid: set() for cid in ids}

        for eid, ecid in self.session.execute(
            select(EssayRecord.id, EssayRecord.class_id).where(EssayRecord.class_id.in_(ids))
        ).all():
            if eid is not None and ecid is not None and int(ecid) in out:
                out[int(ecid)].add(int(eid))
        return out

    def count_essays_by_class_ids(
        self, class_ids: list[int] | set[int]
    ) -> dict[int, int]:
        """Batch count essays per class without loading large JSON columns."""
        essay_ids_map = self._get_essay_ids_by_class_ids(class_ids)
        return {cid: len(eids) for cid, eids in essay_ids_map.items()}

    def get_class_essays(self, class_id: int) -> list[EssayRecord]:
        """Return only essays explicitly submitted to ``class_id`` (private class_id=NULL essays stay private)."""
        return list(
            self.session.query(EssayRecord)
            .filter(EssayRecord.class_id == class_id)
            .order_by(EssayRecord.uploaded_at.desc())
            .all()
        )

    _PENDING_REVIEW_LABELS = (
        "metadata_error",
        "suspected_hallucination",
        "unresolved",
        "unverified",
    )

    def count_pending_reviews_for_teacher(self, teacher_id: int) -> int:
        """Essays trong các class teacher phụ trách mà có verdicts chưa được override."""
        classes = self.list_classes_for_teacher(teacher_id)
        if not classes:
            return 0
        essay_ids_map = self._get_essay_ids_by_class_ids([c.id for c in classes])
        essay_ids = {eid for eids in essay_ids_map.values() for eid in eids}
        if not essay_ids:
            return 0
        return (
            self.session.query(VerdictRecord)
            .filter(
                VerdictRecord.essay_id.in_(essay_ids),
                VerdictRecord.is_overridden == 0,
                VerdictRecord.label.in_(self._PENDING_REVIEW_LABELS),
            )
            .count()
        )

    def count_all_pending_reviews(self) -> int:
        """Tổng số verdicts cần review trên toàn bộ các lớp (dành cho admin trên teacher dashboard)."""
        classes = self.list_all_classes()
        if not classes:
            return 0
        essay_ids_map = self._get_essay_ids_by_class_ids([c.id for c in classes])
        essay_ids = {eid for eids in essay_ids_map.values() for eid in eids}
        if not essay_ids:
            return 0
        return (
            self.session.query(VerdictRecord)
            .filter(
                VerdictRecord.essay_id.in_(essay_ids),
                VerdictRecord.is_overridden == 0,
                VerdictRecord.label.in_(self._PENDING_REVIEW_LABELS),
            )
            .count()
        )

    def list_pending_reviews_for_class(self, class_id: int) -> list[VerdictRecord]:
        """Verdicts trong essays thuộc class này cần review và chưa được override."""
        essay_ids = [e.id for e in self.get_class_essays(class_id)]
        if not essay_ids:
            return []
        return list(
            self.session.query(VerdictRecord)
            .filter(
                VerdictRecord.essay_id.in_(essay_ids),
                VerdictRecord.label.in_(self._PENDING_REVIEW_LABELS),
                VerdictRecord.is_overridden == 0,
            )
            .order_by(VerdictRecord.validated_at.desc())
            .all()
        )
