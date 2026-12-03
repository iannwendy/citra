"""Verdicts endpoint — list verdict + override của 1 essay."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from integrity_checker.api.deps import get_current_user, get_db
from integrity_checker.db.models import AuditLog, User
from integrity_checker.db.repository import Repository
from integrity_checker.linking.statuses import CitationMappingStatus
from integrity_checker.models.api_schemas import VerdictSchema
from integrity_checker.models.validation import MappingMethod, ValidationLabel

router = APIRouter()

EssayIdPath = Annotated[int, Path(ge=1, le=2_147_483_647)]

_VALID_LABELS = {lbl.value for lbl in ValidationLabel}
_VALID_MAPPING_STATUSES = {st.value for st in CitationMappingStatus}
_CITED_URL_RE = re.compile(r"https?://[^\s\]\)\,;\"'>]+", re.IGNORECASE)


def _parse_json_str_list(val: Any) -> list[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return []
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x).strip()]
            except (json.JSONDecodeError, TypeError):
                return []
        return [x.strip() for x in s.split(",") if x.strip()]
    return []


def _extract_cited_url(
    citation_raw: str | None,
    features: dict[str, Any],
    cit_url: str | None = None,
) -> str | None:
    for candidate in (features.get("cited_url"), features.get("url"), cit_url):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    if citation_raw:
        m = _CITED_URL_RE.search(citation_raw)
        if m:
            return m.group(0).rstrip(".,;)]>\"'")
    return None


def _load_audit_overrides_map(
    session: Session,
    verdict_ids: list[int],
) -> dict[int, dict[str, Any]]:
    if not verdict_ids:
        return {}
    out: dict[int, dict[str, Any]] = {}
    rows = (
        session.query(AuditLog)
        .filter(AuditLog.verdict_id.in_(verdict_ids))
        .order_by(AuditLog.id.asc())
        .all()
    )
    for row in rows:
        entry = out.get(row.verdict_id)
        if entry is None:
            out[row.verdict_id] = {
                "original_label": row.original_label,
                "user": row.user,
                "note": row.note,
                "logged_at": row.logged_at,
            }
        else:
            entry["user"] = row.user or entry.get("user")
            if row.note is not None:
                entry["note"] = row.note
            if row.logged_at is not None:
                entry["logged_at"] = row.logged_at
    return out


def _format_dt_or_str(val: Any) -> str | None:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()
    s = str(val).strip()
    return s or None


def _build_verdict_schema(
    r: Any,
    *,
    citation_id: str,
    citation_type: str = "unknown",
    cit_meta: dict[str, Any] | None = None,
    audit_info: dict[str, Any] | None = None,
) -> VerdictSchema:
    raw_features = getattr(r, "features", None)
    if raw_features is None:
        raw_features = getattr(r, "features_json", None)
    features = _load_features_dict(raw_features)
    matched_sources = _load_matched_sources(raw_features)
    if not matched_sources and getattr(r, "matched_sources_json", None):
        matched_sources = _load_matched_sources(
            json.dumps({"matched_sources": json.loads(r.matched_sources_json)})
            if isinstance(r.matched_sources_json, str)
            else ""
        )
    triggered_rules = _parse_json_str_list(getattr(r, "triggered_rules", None))
    mismatched_fields = _parse_json_str_list(getattr(r, "mismatched_fields", None))
    cit_meta = cit_meta or {}

    num_idx = (
        features.get("numeric_index")
        if features.get("numeric_index") is not None
        else cit_meta.get("numeric_index")
    )
    sub_idx = (
        features.get("sub_index")
        if features.get("sub_index") is not None
        else cit_meta.get("sub_index")
    )
    comp_lbl = (
        features.get("composite_label")
        if features.get("composite_label") is not None
        else cit_meta.get("composite_label")
    )
    if comp_lbl is None and num_idx is not None and sub_idx:
        comp_lbl = f"{num_idx}{sub_idx}"

    cited_url = _extract_cited_url(
        getattr(r, "citation_raw", None),
        features,
        cit_url=cit_meta.get("url"),
    )
    html_meta_raw = features.get("html_meta")
    html_meta = html_meta_raw if isinstance(html_meta_raw, dict) else None
    raw_title_sim = features.get("html_meta_title_sim")
    html_meta_title_sim = float(raw_title_sim) if raw_title_sim is not None else None

    is_ovr = bool(getattr(r, "is_overridden", False))
    ovr_note = getattr(r, "override_note", None)
    if ovr_note is None:
        ovr_note = getattr(r, "override_reason", None)
    if ovr_note is None and audit_info:
        raw_audit_note = audit_info.get("note")
        if isinstance(raw_audit_note, str):
            ovr_note = re.sub(r"\s*\[mapping_status:[^\]]+\]\s*$", "", raw_audit_note).strip() or None

    ovr_by = getattr(r, "overridden_by", None)
    if ovr_by is None and audit_info:
        ovr_by = audit_info.get("user")

    ovr_at = _format_dt_or_str(getattr(r, "overridden_at", None))
    if ovr_at is None and audit_info and audit_info.get("logged_at") is not None:
        ovr_at = _format_dt_or_str(audit_info.get("logged_at"))
    if ovr_at is None and features.get("overridden_at"):
        ovr_at = _format_dt_or_str(features.get("overridden_at"))
    if ovr_at is None and is_ovr:
        ovr_at = _format_dt_or_str(getattr(r, "validated_at", None))

    override_record: dict[str, Any] | None = None
    if is_ovr:
        orig_lbl = (
            (audit_info or {}).get("original_label")
            or features.get("original_label")
            or getattr(r, "original_label", None)
            or r.label
        )
        orig_status = (
            features.get("original_mapping_status")
            or getattr(r, "original_mapping_status", None)
            or (r.mapping_status or "matched")
        )
        cur_status = str(r.mapping_status or "matched")
        override_record = {
            "original_label": str(orig_lbl),
            "overridden_label": str(r.label),
            "previous_label": str(orig_lbl),
            "new_label": str(r.label),
            "original_status": str(orig_status),
            "overridden_status": cur_status,
            "previous_status": str(orig_status),
            "new_status": cur_status,
            "reason": ovr_note or "",
            "overridden_by": ovr_by or "",
            "overridden_at": ovr_at,
        }

    return VerdictSchema(
        citation_id=citation_id,
        citation_raw=r.citation_raw,
        citation_type=citation_type,
        numeric_index=num_idx,
        sub_index=sub_idx,
        composite_label=comp_lbl,
        cited_url=cited_url,
        label=r.label,
        confidence=r.confidence,
        reasoning=r.reasoning,
        triggered_rules=triggered_rules,
        mismatched_fields=mismatched_fields,
        matched_sources=matched_sources,
        features=features,
        html_meta=html_meta,
        html_meta_title_sim=html_meta_title_sim,
        url_status=features.get("url_status"),
        url_status_code=features.get("url_status_code"),
        archive_url=features.get("archive_url"),
        is_retracted=bool(
            features.get("is_retracted", False)
            or ("R-RETRACTED-PAPER" in triggered_rules)
        ),
        citation_link=_load_citation_link(raw_features),
        mapping_status=r.mapping_status or "matched",
        mapping_confidence=r.mapping_confidence or 0.0,
        style_penalty=r.style_penalty,
        domain_exception=bool(r.domain_exception),
        is_overridden=is_ovr,
        override_note=ovr_note,
        overridden_by=ovr_by if is_ovr or ovr_by else None,
        overridden_at=ovr_at if is_ovr else None,
        override_record=override_record,
    )


class OverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict_id: str | None = Field(default=None, max_length=64)
    new_label: str = Field(max_length=64)
    new_mapping_status: str | None = Field(default=None, max_length=64)
    reason: str = Field(..., max_length=2000)

    @field_validator("new_label")
    @classmethod
    def _validate_new_label(cls, v: str) -> str:
        norm = (v or "").strip().lower()
        if norm not in _VALID_LABELS:
            raise ValueError(
                f"Invalid label '{v}'. Must be one of: {sorted(_VALID_LABELS)}"
            )
        return norm

    @field_validator("new_mapping_status")
    @classmethod
    def _validate_new_mapping_status(cls, v: str | None) -> str | None:
        if v is None:
            return None
        norm = v.strip().lower()
        if not norm:
            return None
        if norm not in _VALID_MAPPING_STATUSES:
            raise ValueError(
                f"Invalid mapping_status '{v}'. Must be one of: {sorted(_VALID_MAPPING_STATUSES)}"
            )
        return norm

    @field_validator("reason")
    @classmethod
    def _validate_reason(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if len(cleaned) < 5:
            raise ValueError(
                "Override reason must be at least 5 characters (excluding surrounding whitespace)."
            )
        return cleaned


class RevertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=2000)


def _require_teacher_or_admin_override_perm(
    current_user: User,
    *,
    action_noun: str = "override",
) -> None:
    """Enforce role & override permission BEFORE any DB essay lookup ([RBAC-03])."""
    if current_user.role not in ("admin", "teacher"):
        raise HTTPException(
            status_code=403,
            detail=f"Students are not permitted to {action_noun} verdicts",
        )
    if not getattr(current_user, "can_override_verdicts", True):
        raise HTTPException(
            status_code=403,
            detail="Override permission is disabled for this account",
        )


def _parse_verdict_id_strict(verdict_id: str) -> int:
    raw = str(verdict_id or "").strip().lstrip("vV")
    if not raw or not raw.isdigit():
        raise HTTPException(status_code=400, detail="Invalid verdict_id")
    v_id = int(raw)
    if v_id < 1 or v_id > 2_147_483_647:
        raise HTTPException(status_code=400, detail="Invalid verdict_id")
    return v_id


@router.get("/{essay_id}/verdicts")
def get_verdicts(
    essay_id: EssayIdPath,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VerdictSchema]:
    repo = Repository(db)
    essay = repo.get_essay(essay_id)
    if not essay:
        raise HTTPException(status_code=404, detail="Essay not found")

    # SECURITY: Mandatory ownership / teacher class check
    if not repo.can_user_access_essay(current_user, essay):
        raise HTTPException(status_code=403, detail="Access denied")

    records = repo.get_verdicts(essay_id)
    citations = repo.get_citations(essay_id)
    citation_types: dict[str, str] = {}
    cit_meta_by_raw: dict[str, dict[str, Any]] = {}
    for c in citations:
        if c.raw_text:
            citation_types.setdefault(c.raw_text, c.citation_type)
            cit_meta_by_raw.setdefault(
                c.raw_text,
                {
                    "numeric_index": getattr(c, "numeric_index", None),
                    "sub_index": getattr(c, "sub_index", None),
                    "composite_label": getattr(c, "composite_label", None),
                    "url": getattr(c, "url", None),
                },
            )
    overridden_ids = [r.id for r in records if getattr(r, "is_overridden", False)]
    audit_map = _load_audit_overrides_map(db, overridden_ids)
    return [
        _build_verdict_schema(
            r,
            citation_id=str(r.id),
            citation_type=citation_types.get(r.citation_raw, "unknown"),
            cit_meta=cit_meta_by_raw.get(r.citation_raw),
            audit_info=audit_map.get(r.id),
        )
        for r in records
    ]


def _load_features_dict(features_json: str | dict | None) -> dict:
    """Parse the features JSON blob safely."""
    if not features_json:
        return {}
    if isinstance(features_json, dict):
        return dict(features_json)
    try:
        data = json.loads(features_json)
    except (json.JSONDecodeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _load_matched_sources(features_json: str | dict | None) -> list[dict]:
    """Pull matched_sources list from the features JSON blob."""
    if not features_json:
        return []
    if isinstance(features_json, dict):
        matched = features_json.get("matched_sources")
        return matched if isinstance(matched, list) else []
    try:
        data = json.loads(features_json)
    except (json.JSONDecodeError, TypeError):
        return []
    matched = data.get("matched_sources") if isinstance(data, dict) else None
    return matched if isinstance(matched, list) else []


def _load_citation_link(features_json: str | dict | None) -> dict | None:
    """Pull the in-text to bibliography link persisted with the verdict."""
    if not features_json:
        return None
    if isinstance(features_json, dict):
        link = features_json.get("citation_link")
        return link if isinstance(link, dict) else None
    try:
        data = json.loads(features_json)
    except (json.JSONDecodeError, TypeError):
        return None
    link = data.get("citation_link") if isinstance(data, dict) else None
    return link if isinstance(link, dict) else None


@router.post("/{essay_id}/verdicts/{verdict_id}/override")
def override_verdict(
    essay_id: EssayIdPath,
    verdict_id: str,
    body: OverrideRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VerdictSchema:
    """Override a verdict's label/status.

    Persists the override to DB and returns updated verdict.
    """
    # SECURITY ([RBAC-03]): Enforce role & permission BEFORE DB essay lookup
    _require_teacher_or_admin_override_perm(current_user, action_noun="override")

    repo = Repository(db)
    essay = repo.get_essay(essay_id)
    if not essay:
        raise HTTPException(status_code=404, detail="Essay not found")

    if current_user.role == "teacher" and not repo.can_user_access_essay(current_user, essay):
        raise HTTPException(status_code=403, detail="Access denied")

    # Parse verdict_id from string (supports raw id "19" or report id "v19")
    v_id = _parse_verdict_id_strict(verdict_id)

    # SECURITY (IDOR protection): Ensure the verdict actually belongs to essay_id
    existing_verdict = next(
        (r for r in repo.get_verdicts(essay_id) if r.id == v_id),
        None,
    )
    if existing_verdict is None:
        raise HTTPException(status_code=404, detail="Verdict not found for this essay")

    was_already_overridden = bool(getattr(existing_verdict, "is_overridden", False))
    original_label = existing_verdict.label
    original_mapping_status = existing_verdict.mapping_status or "matched"
    prev_note = (getattr(existing_verdict, "override_note", None) or "").strip()
    now_dt = datetime.now(UTC)
    now_iso = now_dt.isoformat()

    # Update DB
    updated = repo.update_verdict(
        verdict_id=v_id,
        new_label=body.new_label,
        override_note=body.reason,
        new_mapping_status=body.new_mapping_status,
        overridden_by=current_user.username,
        essay_id=essay_id,
    )

    if not updated:
        raise HTTPException(status_code=404, detail="Verdict not found")

    if hasattr(updated, "overridden_at"):
        updated.overridden_at = now_dt

    updated_features = _load_features_dict(getattr(updated, "features", None))
    if original_label and not updated_features.get("original_label"):
        updated_features["original_label"] = original_label
    if original_mapping_status and not updated_features.get("original_mapping_status"):
        updated_features["original_mapping_status"] = original_mapping_status
    if body.new_mapping_status is not None and original_mapping_status != body.new_mapping_status:
        updated_features["mapping_method"] = MappingMethod.MANUAL_REVIEW.value
    updated_features["overridden_at"] = now_iso
    updated.features = json.dumps(updated_features, ensure_ascii=False)

    # Recalculate essay CIS score so report reflects the override immediately
    repo.recalculate_essay_cis(essay_id)

    # AuditLog: capture original label, mapping_status, or override-note transitions so trail is complete.
    label_changed = original_label is not None and original_label != body.new_label
    mapping_changed = (
        body.new_mapping_status is not None
        and original_mapping_status != body.new_mapping_status
    )
    new_note = (body.reason or "").strip()
    note_changed = prev_note != new_note
    if original_label is not None and (
        label_changed or mapping_changed or note_changed or not was_already_overridden
    ):
        audit_note = body.reason
        if mapping_changed:
            mapping_tag = f"[mapping_status: {original_mapping_status} -> {body.new_mapping_status}]"
            audit_note = f"{body.reason} {mapping_tag}".strip() if body.reason else mapping_tag
        repo.log_audit(
            verdict_id=v_id,
            original_label=original_label,
            new_label=body.new_label,
            user=current_user.username,
            note=audit_note,
        )
        repo.log_security_event(
            "verdict.overridden",
            actor_id=current_user.id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            target_type="verdict",
            target_id=v_id,
            metadata={
                "essay_id": essay_id,
                "original_label": original_label,
                "new_label": body.new_label,
                "mapping_changed": mapping_changed,
                "note_changed": note_changed,
            },
        )

    # Commit
    repo.commit()

    audit_map = _load_audit_overrides_map(db, [updated.id])
    citations = repo.get_citations(essay_id)
    cit_meta = None
    cit_type = "unknown"
    for c in citations:
        if c.raw_text == updated.citation_raw:
            cit_type = c.citation_type
            cit_meta = {
                "numeric_index": getattr(c, "numeric_index", None),
                "sub_index": getattr(c, "sub_index", None),
                "composite_label": getattr(c, "composite_label", None),
                "url": getattr(c, "url", None),
            }
            break

    return _build_verdict_schema(
        updated,
        citation_id=f"v{updated.id}",
        citation_type=cit_type,
        cit_meta=cit_meta,
        audit_info=audit_map.get(updated.id),
    )


@router.post("/{essay_id}/verdicts/{verdict_id}/revert")
def revert_verdict_override(
    essay_id: EssayIdPath,
    verdict_id: str,
    body: RevertRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VerdictSchema:
    """Revert a previously overridden verdict back to its original automated label & mapping_status.

    Restores ``is_overridden = False`` (so items return cleanly to pending review queues across reloads),
    recalculates essay CIS, and records an append-only AuditLog + SecurityAuditEvent entry ([TEACHER-01]).
    """
    # SECURITY ([RBAC-03]): Enforce role & permission BEFORE DB essay lookup
    _require_teacher_or_admin_override_perm(current_user, action_noun="revert")

    repo = Repository(db)
    essay = repo.get_essay(essay_id)
    if not essay:
        raise HTTPException(status_code=404, detail="Essay not found")

    if current_user.role == "teacher" and not repo.can_user_access_essay(current_user, essay):
        raise HTTPException(status_code=403, detail="Access denied")

    v_id = _parse_verdict_id_strict(verdict_id)

    # SECURITY (IDOR protection): Ensure the verdict belongs to essay_id
    existing_verdict = next(
        (r for r in repo.get_verdicts(essay_id) if r.id == v_id),
        None,
    )
    if existing_verdict is None:
        raise HTTPException(status_code=404, detail="Verdict not found for this essay")

    # Idempotent no-op when verdict is not currently overridden (prevents spurious audit rows on double-click)
    if not getattr(existing_verdict, "is_overridden", False):
        citations = repo.get_citations(essay_id)
        cit_meta = None
        cit_type = "unknown"
        for c in citations:
            if c.raw_text == existing_verdict.citation_raw:
                cit_type = c.citation_type
                cit_meta = {
                    "numeric_index": getattr(c, "numeric_index", None),
                    "sub_index": getattr(c, "sub_index", None),
                    "composite_label": getattr(c, "composite_label", None),
                    "url": getattr(c, "url", None),
                }
                break
        return _build_verdict_schema(
            existing_verdict,
            citation_id=f"v{existing_verdict.id}",
            citation_type=cit_type,
            cit_meta=cit_meta,
            audit_info=None,
        )

    prev_label = str(existing_verdict.label or "unresolved")
    prev_mapping_status = str(existing_verdict.mapping_status or "matched")
    features_dict = _load_features_dict(getattr(existing_verdict, "features", None))
    audit_map = _load_audit_overrides_map(db, [existing_verdict.id])
    audit_info = audit_map.get(existing_verdict.id) or {}

    candidate_orig_label = (
        features_dict.get("original_label")
        or audit_info.get("original_label")
        or getattr(existing_verdict, "original_label", None)
        or prev_label
    )
    restored_label = str(candidate_orig_label).strip().lower()
    if restored_label not in _VALID_LABELS:
        restored_label = prev_label

    candidate_orig_status = (
        features_dict.get("original_mapping_status")
        or getattr(existing_verdict, "original_mapping_status", None)
        or prev_mapping_status
    )
    restored_mapping_status = str(candidate_orig_status).strip().lower()
    if restored_mapping_status not in _VALID_MAPPING_STATUSES:
        restored_mapping_status = prev_mapping_status

    existing_verdict.label = restored_label
    existing_verdict.mapping_status = restored_mapping_status
    existing_verdict.is_overridden = False
    existing_verdict.override_note = None
    existing_verdict.overridden_by = None
    if hasattr(existing_verdict, "overridden_at"):
        existing_verdict.overridden_at = None

    features_dict.pop("overridden_at", None)
    if features_dict.get("mapping_method") == MappingMethod.MANUAL_REVIEW.value:
        features_dict.pop("mapping_method", None)
    existing_verdict.features = json.dumps(features_dict, ensure_ascii=False)
    db.flush()

    repo.recalculate_essay_cis(essay_id)

    revert_reason = (body.reason or "").strip() if body is not None else ""
    audit_note = (
        f"[REVERTED] {revert_reason}"
        if revert_reason
        else "[REVERTED] Restored original automated verdict"
    )
    if prev_mapping_status != restored_mapping_status:
        audit_note = f"{audit_note} [mapping_status: {prev_mapping_status} -> {restored_mapping_status}]"

    repo.log_audit(
        verdict_id=v_id,
        original_label=prev_label,
        new_label=restored_label,
        user=current_user.username,
        note=audit_note,
    )
    repo.log_security_event(
        "verdict.reverted",
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=current_user.role,
        target_type="verdict",
        target_id=v_id,
        metadata={
            "essay_id": essay_id,
            "previous_label": prev_label,
            "restored_label": restored_label,
            "previous_mapping_status": prev_mapping_status,
            "restored_mapping_status": restored_mapping_status,
            "reason": revert_reason or None,
        },
    )
    repo.commit()

    citations = repo.get_citations(essay_id)
    cit_meta = None
    cit_type = "unknown"
    for c in citations:
        if c.raw_text == existing_verdict.citation_raw:
            cit_type = c.citation_type
            cit_meta = {
                "numeric_index": getattr(c, "numeric_index", None),
                "sub_index": getattr(c, "sub_index", None),
                "composite_label": getattr(c, "composite_label", None),
                "url": getattr(c, "url", None),
            }
            break

    return _build_verdict_schema(
        existing_verdict,
        citation_id=f"v{existing_verdict.id}",
        citation_type=cit_type,
        cit_meta=cit_meta,
        audit_info=None,
    )
