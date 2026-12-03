"""System health endpoint (admin only) — Phase 4."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from integrity_checker.api.deps import get_db, require_admin
from integrity_checker.api.routes.health import _get_grobid_health
from integrity_checker.config import get_settings
from integrity_checker.database.local_db import get_local_papers_tuning_report
from integrity_checker.db.models import EssayRecord, User, VerdictRecord
from integrity_checker.db.repository import Repository
from integrity_checker.db.session import get_app_db_tuning_report
from integrity_checker.retrieval.circuit_breaker import get_circuit_breaker_registry
from integrity_checker.retrieval.retrieval_orchestrator import ensure_enabled_sources_registered

router = APIRouter()


@router.get("/health")
def get_system_health(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    repo = Repository(db)
    role_counts: dict[str, int] = {}
    for role, cnt in (
        db.query(User.role, func.count(User.id)).group_by(User.role).all()
    ):
        if role:
            role_counts[str(role)] = int(cnt or 0)
    total_users = sum(role_counts.values())
    total_essays = int(db.query(func.count(EssayRecord.id)).scalar() or 0)

    job_status_counts: dict[str, int] = {}
    for jstatus, cnt in (
        db.query(EssayRecord.job_status, func.count(EssayRecord.id))
        .group_by(EssayRecord.job_status)
        .all()
    ):
        if jstatus:
            job_status_counts[str(jstatus).strip().lower()] = int(cnt or 0)
    active_jobs = job_status_counts.get("processing", 0)
    queued_jobs = job_status_counts.get("queued", 0)

    label_counts: dict[str, int] = {}
    for label, cnt in (
        db.query(VerdictRecord.label, func.count(VerdictRecord.id))
        .group_by(VerdictRecord.label)
        .all()
    ):
        if label:
            label_counts[str(label)] = int(cnt or 0)
    total_verdicts = sum(label_counts.values())

    cache_stats = repo.get_cache_stats()
    grobid_health = _get_grobid_health()

    services: dict[str, str] = {
        "database": "ok",
        "cache": "ok",
        "parser": "ok",
    }
    # Only flag grobid as degraded when a GROBID container IS running on the host
    # yet its HTTP endpoint is unresponsive; normal built-in regex fallback is healthy.
    if not grobid_health.available and grobid_health.container_running:
        services["grobid"] = "degraded"

    registry = ensure_enabled_sources_registered(
        get_circuit_breaker_registry(),
        get_settings(),
    )
    upstream_sources = registry.snapshot_all()
    degraded_sources: list[str] = []
    for src_name, stats in sorted(upstream_sources.items()):
        state_val = str(stats.get("state") or "closed").strip().lower()
        total_calls = int(stats.get("total_calls") or 0)
        success_count = int(stats.get("success_count") or 0)
        consecutive_failures = int(stats.get("consecutive_failures") or 0)
        if (
            state_val != "closed"
            or consecutive_failures >= 2
            or (total_calls >= 3 and (success_count / total_calls) < 0.80)
        ):
            degraded_sources.append(src_name)
    upstream_status = "degraded" if degraded_sources else "ok"

    return {
        "status": "degraded" if "grobid" in services else "ok",
        "checked_at": datetime.now(UTC).isoformat(),
        "upstream_status": upstream_status,
        "degraded_sources": degraded_sources,
        "services": services,
        "parser_mode": grobid_health.parser_mode,
        "grobid_available": grobid_health.available,
        "active_jobs": active_jobs,
        "queued_jobs": queued_jobs,
        "totals": {
            "users": total_users,
            "admins": role_counts.get("admin", 0),
            "teachers": role_counts.get("teacher", 0),
            "students": role_counts.get("user", 0),
            "essays": total_essays,
            "verdicts": total_verdicts,
        },
        "verdict_label_counts": label_counts,
        "cache_stats": cache_stats,
        "upstream_sources": upstream_sources,
        "sqlite_wal": {
            "app_db": get_app_db_tuning_report(),
            "local_papers_db": get_local_papers_tuning_report(),
        },
    }


class CircuitBreakerResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str | None = Field(default=None, max_length=64)


@router.post("/circuit-breakers/reset")
def reset_circuit_breakers(
    payload: CircuitBreakerResetRequest | None = Body(default=None),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Reset a single named upstream circuit breaker or all tracked breakers back to CLOSED."""
    registry = ensure_enabled_sources_registered(
        get_circuit_breaker_registry(),
        get_settings(),
    )
    raw_source = payload.source if payload is not None else None
    source_name = str(raw_source).strip() if raw_source else None
    reset_sources = registry.reset(source=source_name)
    repo = Repository(db)
    repo.log_security_event(
        "admin.circuit_breakers_reset",
        actor_id=admin.id,
        actor_username=admin.username,
        actor_role=admin.role,
        target_type="circuit_breaker",
        metadata={"source": source_name, "reset_sources": reset_sources},
    )
    repo.commit()
    return {
        "status": "ok",
        "reset_sources": reset_sources,
    }
