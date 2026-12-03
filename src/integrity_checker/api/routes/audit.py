"""Audit log endpoint (admin only) — Phase 4."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from integrity_checker.api.deps import get_db, require_admin
from integrity_checker.db.models import AuditLog, EssayRecord, User, VerdictRecord
from integrity_checker.db.repository import Repository

router = APIRouter()


@router.get("/log")
def list_audit(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0, le=100_000),
    user: str | None = Query(None),
    new_label: str | None = Query(default=None),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    del admin
    cleaned_user = user.strip() if isinstance(user, str) and user.strip() else None
    cleaned_label = (
        new_label.strip().lower() if isinstance(new_label, str) and new_label.strip() else None
    )
    if cleaned_label:
        q = db.query(AuditLog)
        if cleaned_user:
            q = q.filter(AuditLog.user == cleaned_user)
        q = q.filter(AuditLog.new_label == cleaned_label)
        rows = (
            q.order_by(AuditLog.logged_at.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )
    else:
        repo = Repository(db)
        rows = repo.list_audit_log(limit=limit, offset=offset, user_filter=cleaned_user)
    verdict_ids = {r.verdict_id for r in rows if r.verdict_id is not None}
    essay_id_by_verdict: dict[int, int | None] = {}
    if verdict_ids:
        for vid, eid in (
            db.query(VerdictRecord.id, VerdictRecord.essay_id)
            .filter(VerdictRecord.id.in_(verdict_ids))
            .all()
        ):
            essay_id_by_verdict[int(vid)] = eid

    essay_ids = {eid for eid in essay_id_by_verdict.values() if eid is not None}
    essay_info_by_id: dict[int, tuple[str | None, int | None]] = {}
    if essay_ids:
        for eid, filename, owner_uid in (
            db.query(EssayRecord.id, EssayRecord.filename, EssayRecord.user_id)
            .filter(EssayRecord.id.in_(essay_ids))
            .all()
        ):
            essay_info_by_id[int(eid)] = (filename, owner_uid)

    student_ids = {uid for _, uid in essay_info_by_id.values() if uid is not None}
    student_info_by_id: dict[int, tuple[str | None, str | None]] = {}
    if student_ids:
        for uid, uname, full_name in (
            db.query(User.id, User.username, User.full_name)
            .filter(User.id.in_(student_ids))
            .all()
        ):
            student_info_by_id[int(uid)] = (uname, full_name)

    out: list[dict] = []
    for r in rows:
        row_essay_id: int | None = essay_id_by_verdict.get(r.verdict_id)
        essay_filename, owner_uid = (
            essay_info_by_id.get(row_essay_id, (None, None))
            if row_essay_id is not None
            else (None, None)
        )
        student_username, student_full_name = (
            student_info_by_id.get(owner_uid, (None, None))
            if owner_uid is not None
            else (None, None)
        )
        cleaned_full_name = (student_full_name or "").strip() or None
        student_name = cleaned_full_name or student_username
        out.append(
            {
                "id": r.id,
                "verdict_id": r.verdict_id,
                "essay_id": row_essay_id,
                "essay_filename": essay_filename,
                "student_name": student_name,
                "student_username": student_username,
                "original_label": r.original_label,
                "new_label": r.new_label,
                "user": r.user,
                "note": r.note,
                "logged_at": r.logged_at.isoformat() if r.logged_at else None,
            }
        )
    return out


@router.get("/stats")
def get_audit_stats(
    user: str | None = Query(None),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Return accurate SQL total_events and unique_actors counts across all audit_logs."""
    del admin
    return Repository(db).get_audit_stats(user_filter=user)


@router.get("/security-events")
def list_security_events(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0, le=100_000),
    event_type: str | None = Query(None, max_length=80),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    """List append-only security audit events (admin only)."""
    import json

    del admin
    rows = Repository(db).list_security_events(
        limit=limit,
        offset=offset,
        action=event_type,
    )
    out: list[dict] = []
    for r in rows:
        meta = None
        if r.metadata_json:
            try:
                meta = json.loads(r.metadata_json)
            except (json.JSONDecodeError, TypeError):
                meta = None
        out.append(
            {
                "id": r.id,
                "action": r.action,
                "event_type": r.action,
                "actor_id": r.actor_id,
                "actor_username": r.actor_username,
                "actor_role": r.actor_role,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "ip_address": r.ip_address,
                "request_id": r.request_id,
                "metadata": meta,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
    return out
