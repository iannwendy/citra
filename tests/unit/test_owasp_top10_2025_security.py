"""Comprehensive OWASP Top 10:2025 & OWASP API Security Top 10:2023 regression test suite.

56 focused security test cases verifying every remediated control and Round 1–3 edge case:
- Combined APP_ENV=production + DEMO_USERS_ENABLED=true policy boundary
- RBAC / BOLA / multi-tenant institution isolation + Admin student search
- Academic integrity lock (post-override delete/reanalyze lock, account deletion preservation)
- Session SHA-256 hashing, pass-the-hash defense, migration 0014, SQLite 0600 permissions
- SMTP strict TLS (CERT_REQUIRED + check_hostname) & CRLF/NUL header injection defense
- VNPay production fail-closed secrets, IPN TmnCode/HMAC validation, sandbox redaction
- Stripe webhook HMAC-SHA256, replay window, 512KB limit, duplicate idempotency, fail-closed amounts,
  delayed invoice.paid plan restoration + Month 2+ PI update, partial vs full refund, async dispute lookup,
  charge_id path traversal block, stale subscription delete guard, past_due downgrade & reactivate guard
- Account security: email change password/rate-limit/session+key revocation, API key expiry/plan-gating,
  weak password blocklist, mass-assignment extra="forbid", Repository.update_user allowlist
- Plan gating (Basic/Pro/Ultra), non-deterministic revocable share tokens, export opt-out, avatar re-encoding
- DOCX OOXML security: external templates/hyperlinks, DDE in document/footnotes/endnotes/delInstrText,
  nested begin->separate->end double-pop bypass defense, Zotero/Mendeley JSON false-positive immunity
- Audit security events endpoint, log secret redaction, SerpApi error sanitization, prod health redaction,
  BibTeX/RIS entry caps, HybridMLScorer NaN/shape validation, XFF proxy precedence, SSE slot caps
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import ssl
import stat
import time
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import fitz
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from integrity_checker.api import main as main_mod
from integrity_checker.api.main import create_app
from integrity_checker.api.routes import auth as auth_mod
from integrity_checker.api.routes import billing as billing_mod
from integrity_checker.api.routes import essays as essays_mod
from integrity_checker.api.routes import users as users_mod
from integrity_checker.api.services.avatar_service import AvatarService
from integrity_checker.api.services.email_service import EmailService, get_email_service
from integrity_checker.billing.plans import get_user_plan_policy
from integrity_checker.billing.vnpay import VNPayService, validate_vnpay_production_secret
from integrity_checker.config import get_settings
from integrity_checker.db import session as session_mod
from integrity_checker.db.migrations import LATEST_SCHEMA_VERSION, _downgrade_0014, _upgrade_0014
from integrity_checker.db.models import (
    AuditLog,
    Base,
    BillingTransaction,
    CitationRecord,
    Class,
    ClassMembership,
    EssayRecord,
    EssayShareToken,
    PromoCode,
    VerdictRecord,
)
from integrity_checker.db.models import Session as DbSessionModel
from integrity_checker.db.repository import Repository, hash_session_token
from integrity_checker.extraction.docx_parser import DocxParser
from integrity_checker.extraction.reference_parser import parse_bib_or_ris_content
from integrity_checker.logging import sanitize_log_text
from integrity_checker.logic.calibration import HybridMLScorer
from integrity_checker.retrieval.serpapi_client import SerpApiClient

_MINIMAL_CONTENT_TYPES = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    b'<Default Extension="xml" ContentType="application/xml"/>'
    b"</Types>"
)
_MINIMAL_DOCUMENT_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    b"<w:body><w:p><w:r><w:t>Hello</w:t></w:r></w:p></w:body></w:document>"
)


# ==============================================================================
# Shared Fixtures & Helpers
# ==============================================================================


@pytest.fixture()
def sec_app_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolated SQLite DB + data/uploads/avatars + clean rate limiters."""
    data_dir = tmp_path / "data"
    cache_dir = data_dir / "cache"
    avatars_dir = data_dir / "avatars"
    uploads_dir = data_dir / "essays" / "uploads"
    db_path = data_dir / "test_owasp_2025.db"
    for d in (data_dir, cache_dir, avatars_dir, uploads_dir):
        d.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("ESSAYS_DIR", str(data_dir / "essays"))
    monkeypatch.setenv("AVATARS_DIR", str(avatars_dir))
    monkeypatch.setattr(essays_mod, "UPLOADS_DIR", uploads_dir)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("JWT_SECRET", "owasp-2025-test-jwt-secret-key-0123456789abcdef")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DEMO_USERS_ENABLED", "true")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    get_settings.cache_clear()

    prev_engine = session_mod._engine
    prev_url = session_mod._engine_url
    prev_factory = session_mod._SessionLocal
    if prev_engine is not None:
        prev_engine.dispose()
    session_mod._engine = None
    session_mod._engine_url = None
    session_mod._SessionLocal = None

    session_mod.init_db()
    _clear_all_limiters()
    get_email_service().clear_outbox()

    app = create_app()
    try:
        with TestClient(app) as client:
            yield client, tmp_path, db_path
    finally:
        _clear_all_limiters()
        get_email_service().clear_outbox()
        if session_mod._engine is not None:
            session_mod._engine.dispose()
        session_mod._engine = prev_engine
        session_mod._engine_url = prev_url
        session_mod._SessionLocal = prev_factory
        get_settings.cache_clear()


def _clear_all_limiters() -> None:
    auth_mod._login_rate_limiter.clear_all()
    auth_mod._login_ip_rate_limiter.clear_all()
    auth_mod._register_rate_limiter.clear_all()
    auth_mod._forgot_password_rate_limiter.clear_all()
    auth_mod._token_verify_rate_limiter.clear_all()
    auth_mod._resend_activation_rate_limiter.clear_all()
    users_mod._sensitive_user_action_limiter.clear_all()
    users_mod._resend_activation_rate_limiter.clear_all()
    essays_mod._share_create_rate_limiter.clear_all()
    essays_mod._share_public_read_limiter.clear_all()
    essays_mod._reanalyze_rate_limiter.clear_all()
    essays_mod._reanalyze_basic_daily_limiter.clear_all()
    essays_mod._sandbox_verify_rate_buckets.clear()
    with essays_mod._sse_active_lock:
        essays_mod._sse_active_by_user.clear()


def _make_user(
    username: str,
    role: str = "user",
    plan_tier: str = "basic",
    institution: str = "",
    password: str = "StrongPass123!",
    email: str | None = None,
    is_active: bool = True,
) -> tuple[int, str, dict[str, str]]:
    s = session_mod.get_session()
    try:
        repo = Repository(s)
        user = repo.create_user(
            username=username,
            password_hash=auth_mod._hash_password(password),
            role=role,
            email=email or f"{username}@example.edu",
            full_name=f"Test {username}",
            institution=institution,
            is_active=is_active,
            email_verified=True,
        )
        user.plan_tier = plan_tier
        if plan_tier in ("pro", "ultra"):
            user.subscription_status = "active"
            user.current_period_end = datetime.now(UTC) + timedelta(days=30)
        token, expires_at = auth_mod._create_token(user)
        repo.create_session(user.id, token, expires_at)
        repo.commit()
        return int(user.id), token, {"Authorization": f"Bearer {token}"}
    finally:
        s.close()


def _write_pdf(path: Path) -> Path:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Academic essay page 1\nVaswani et al. (2017).")
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()
    return path


def _make_essay_with_verdict(
    user_id: int,
    class_id: int | None = None,
    overridden: bool = False,
    title: str = "Sample Essay.pdf",
) -> tuple[int, int]:
    s = session_mod.get_session()
    try:
        essay = EssayRecord(
            user_id=user_id,
            class_id=class_id,
            filename=title,
            num_pages=1,
            job_status="completed",
        )
        s.add(essay)
        s.flush()
        cit = CitationRecord(
            essay_id=essay.id,
            raw_text="(Vaswani et al., 2017)",
            citation_type="in_text",
            authors=json.dumps(["Vaswani"]),
            year="2017",
            title="Attention Is All You Need",
            page_num=1,
        )
        s.add(cit)
        verdict = VerdictRecord(
            essay_id=essay.id,
            citation_raw="(Vaswani et al., 2017)",
            label="verified",
            confidence=0.95,
            reasoning="Verified via Crossref",
            is_overridden=overridden,
            override_note="Teacher manually verified" if overridden else None,
            overridden_by="prof" if overridden else None,
        )
        s.add(verdict)
        s.commit()
        eid, vid = int(essay.id), int(verdict.id)
    finally:
        s.close()
    _write_pdf(essays_mod._get_persisted_upload_path(eid, ext=".pdf"))
    return eid, vid


def _sign_stripe_payload(payload: bytes, secret: str, ts: int | None = None) -> str:
    timestamp = int(time.time()) if ts is None else ts
    signed = f"{timestamp}.".encode() + payload
    sig = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


def _build_docx_zip(tmp_path: Path, name: str, members: dict[str, bytes]) -> Path:
    merged = {
        "[Content_Types].xml": _MINIMAL_CONTENT_TYPES,
        "word/document.xml": _MINIMAL_DOCUMENT_XML,
        **members,
    }
    path = tmp_path / name
    with zipfile.ZipFile(path, "w") as zf:
        for member_name, data in merged.items():
            zf.writestr(member_name, data)
    return path


def _make_real_jpeg_bytes(trailing_junk: bytes = b"") -> bytes:
    img = Image.new("RGB", (64, 64), color=(30, 90, 150))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue() + trailing_junk


# ==============================================================================
# GROUP 1: Combined Production + Demo Policy Boundary (SEC-CRIT-01)
# ==============================================================================


@pytest.mark.parametrize(
    ("username", "password"),
    [("admin", "admin123"), ("teacher", "teacher123"), ("user", "user123")],
)
def test_prod_with_demo_enabled_allows_demo_logins(
    sec_app_env, monkeypatch: pytest.MonkeyPatch, username: str, password: str
) -> None:
    """Explicit user policy: APP_ENV=production + DEMO_USERS_ENABLED=true allows demo logins."""
    _client, _tmp, _db = sec_app_env
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEMO_USERS_ENABLED", "true")
    get_settings.cache_clear()

    prod_app = create_app()
    with TestClient(prod_app) as prod_client:
        resp = prod_client.post("/api/auth/login", json={"username": username, "password": password})
        assert resp.status_code == 200, f"Demo login failed for {username}: {resp.text}"
        body = resp.json()
        assert body["token"]
        assert body["user"]["username"] == username


def test_prod_with_demo_enabled_blocks_dev_latest_email_and_docs(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even with DEMO_USERS_ENABLED=true in prod, /dev/latest-email, /docs, /openapi.json return 404."""
    _client, _tmp, _db = sec_app_env
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEMO_USERS_ENABLED", "true")
    monkeypatch.setattr(main_mod, "is_test_runtime", lambda: False)
    get_settings.cache_clear()

    prod_app = create_app()
    with TestClient(prod_app) as prod_client:
        assert prod_client.get("/api/auth/dev/latest-email?email=victim@example.edu").status_code == 404
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404


def test_prod_with_demo_enabled_never_captures_email_outbox(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even with DEMO_USERS_ENABLED=true in prod, forgot-password must NEVER store reset tokens in outbox."""
    _client, _tmp, _db = sec_app_env
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEMO_USERS_ENABLED", "true")
    get_settings.cache_clear()

    email_svc = get_email_service()
    email_svc.clear_outbox()
    _make_user("prodvictim", email="prodvictim@example.edu")

    prod_app = create_app()
    with TestClient(prod_app) as prod_client:
        fp = prod_client.post("/api/auth/forgot-password", json={"email": "prodvictim@example.edu"})
        assert fp.status_code == 200
        assert len(email_svc.outbox) == 0


def test_staging_blocks_dev_email_endpoint_and_outbox(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """APP_ENV=staging + DEMO_USERS_ENABLED=true must block /dev/latest-email and outbox recording."""
    _client, _tmp, _db = sec_app_env
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("DEMO_USERS_ENABLED", "true")
    get_settings.cache_clear()

    email_svc = get_email_service()
    email_svc.clear_outbox()
    _make_user("stageuser", email="stageuser@example.edu")

    stage_app = create_app()
    with TestClient(stage_app) as stage_client:
        assert stage_client.get("/api/auth/dev/latest-email?email=stageuser@example.edu").status_code == 404
        stage_client.post("/api/auth/forgot-password", json={"email": "stageuser@example.edu"})
        assert len(email_svc.outbox) == 0


def test_prod_with_demo_disabled_rejects_demo_login(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When DEMO_USERS_ENABLED=false in production, demo accounts must NOT be auto-seeded or logged in."""
    _client, _tmp, _db = sec_app_env
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEMO_USERS_ENABLED", "false")
    get_settings.cache_clear()

    prod_app = create_app()
    with TestClient(prod_app) as prod_client:
        resp = prod_client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert resp.status_code == 401


# ==============================================================================
# GROUP 2: RBAC, BOLA & Multi-Tenant Institution Isolation (SEC-HIGH-01, R2-M-01)
# ==============================================================================


def test_teacher_blocked_from_enrolled_student_personal_essay(sec_app_env) -> None:
    """Teacher may ONLY access class-submitted essays, NEVER an enrolled student's personal essay."""
    client, _tmp, _db = sec_app_env
    teacher_id, _, teacher_hdrs = _make_user("prof_a", role="teacher", plan_tier="ultra", institution="TDTU")
    student_id, _, _ = _make_user("stud_a", role="user", plan_tier="basic", institution="TDTU")

    s = session_mod.get_session()
    try:
        cls = Class(name="CS101", join_code="CS101A", teacher_id=teacher_id)
        s.add(cls)
        s.flush()
        s.add(ClassMembership(class_id=cls.id, student_id=student_id))
        s.commit()
        cls_id = int(cls.id)
    finally:
        s.close()

    personal_eid, personal_vid = _make_essay_with_verdict(student_id, class_id=None)
    class_eid, _ = _make_essay_with_verdict(student_id, class_id=cls_id)

    assert client.get(f"/api/essays/{personal_eid}", headers=teacher_hdrs).status_code == 403
    assert client.get(f"/api/essays/{personal_eid}/verdicts", headers=teacher_hdrs).status_code == 403
    assert (
        client.post(
            f"/api/essays/{personal_eid}/verdicts/{personal_vid}/override",
            json={"new_label": "verified", "reason": "Unauthorized override attempt"},
            headers=teacher_hdrs,
        ).status_code
        == 403
    )
    assert client.get(f"/api/essays/{personal_eid}/report?format=json", headers=teacher_hdrs).status_code == 403
    assert client.get(f"/api/essays/{personal_eid}/page-preview/1", headers=teacher_hdrs).status_code == 403
    assert client.post(f"/api/essays/{personal_eid}/share", headers=teacher_hdrs).status_code == 403
    assert client.get(f"/api/essays/{class_eid}", headers=teacher_hdrs).status_code == 200


def test_cross_institution_teacher_search_and_enroll_blocked(sec_app_env) -> None:
    """Teacher at TDTU cannot search or enroll student at HCMUT."""
    client, _tmp, _db = sec_app_env
    t_tdtu_id, _, t_tdtu_hdrs = _make_user("t_tdtu", role="teacher", institution="TDTU")
    _make_user("student_tdtu", role="user", institution="TDTU")
    s_hcmut_id, _, _ = _make_user("student_hcmut", role="user", institution="HCMUT")

    s = session_mod.get_session()
    try:
        cls = Class(name="TDTU Class", join_code="TDT123", teacher_id=t_tdtu_id)
        s.add(cls)
        s.commit()
        cls_id = int(cls.id)
    finally:
        s.close()

    res = client.get("/api/teacher/students?q=student_", headers=t_tdtu_hdrs)
    assert res.status_code == 200
    names = {u["username"] for u in res.json()}
    assert "student_tdtu" in names
    assert "student_hcmut" not in names
    assert (
        client.post(
            f"/api/teacher/classes/{cls_id}/students",
            json={"student_id": s_hcmut_id},
            headers=t_tdtu_hdrs,
        ).status_code
        == 403
    )


def test_blank_institution_teacher_cannot_search_or_enroll_institutional_student(sec_app_env) -> None:
    """Blank-institution non-admin teacher cannot enumerate or enroll institutional students."""
    client, _tmp, _db = sec_app_env
    t_blank_id, _, t_blank_hdrs = _make_user("t_blank", role="teacher", institution="")
    s_tdtu_id, _, _ = _make_user("stud_inst_x", role="user", institution="TDTU")
    _make_user("stud_open_x", role="user", institution="")

    s = session_mod.get_session()
    try:
        cls = Class(name="Open Class", join_code="OPN123", teacher_id=t_blank_id)
        s.add(cls)
        s.commit()
        cls_id = int(cls.id)
    finally:
        s.close()

    res = client.get("/api/teacher/students?q=stud_", headers=t_blank_hdrs)
    assert res.status_code == 200
    names = {u["username"] for u in res.json()}
    assert "stud_open_x" in names
    assert "stud_inst_x" not in names
    assert (
        client.post(
            f"/api/teacher/classes/{cls_id}/students",
            json={"student_id": s_tdtu_id},
            headers=t_blank_hdrs,
        ).status_code
        == 403
    )


def test_admin_can_search_students_across_all_institutions_r2_regression(sec_app_env) -> None:
    """R2-M-01 regression guard: Admin (even with blank institution) sees students across ALL institutions."""
    client, _tmp, _db = sec_app_env
    _, _, admin_hdrs = _make_user("sys_admin_r2", role="admin", institution="")
    _make_user("adm_s_tdtu", role="user", institution="TDTU")
    _make_user("adm_s_hcmut", role="user", institution="HCMUT")
    _make_user("adm_s_blank", role="user", institution="")

    res = client.get("/api/teacher/students?q=adm_s_", headers=admin_hdrs)
    assert res.status_code == 200
    names = {u["username"] for u in res.json()}
    assert {"adm_s_tdtu", "adm_s_hcmut", "adm_s_blank"}.issubset(names)


# ==============================================================================
# GROUP 3: Academic Integrity Lock & Account Deletion Preservation (SEC-HIGH-02)
# ==============================================================================


def test_student_locked_from_delete_after_override_even_without_class(sec_app_env) -> None:
    """Student cannot DELETE an overridden essay even if class deletion cleared class_id."""
    client, _tmp, _db = sec_app_env
    student_id, _, student_hdrs = _make_user("stud_lock_d", role="user", plan_tier="pro")
    eid, _ = _make_essay_with_verdict(student_id, class_id=None, overridden=True)

    resp = client.delete(f"/api/essays/{eid}", headers=student_hdrs)
    assert resp.status_code == 403
    assert "ESSAY_LOCKED_AFTER_REVIEW" in resp.text


def test_student_locked_from_reanalyze_after_override_even_without_class(sec_app_env) -> None:
    """Student cannot reanalyze an overridden essay even if class_id is None."""
    client, _tmp, _db = sec_app_env
    student_id, _, student_hdrs = _make_user("stud_lock_r", role="user", plan_tier="pro")
    eid, _ = _make_essay_with_verdict(student_id, class_id=None, overridden=True)

    resp = client.post(f"/api/essays/{eid}/reanalyze", headers=student_hdrs)
    assert resp.status_code == 403
    assert "ESSAY_LOCKED_AFTER_REVIEW" in resp.text


def test_delete_me_preserves_class_and_overridden_essays_and_audit_logs(sec_app_env) -> None:
    """DELETE /api/users/me anonymizes class & overridden essays + preserves verdicts/AuditLogs; deletes unreviewed personal."""
    client, _tmp, _db = sec_app_env
    teacher_id, _, _ = _make_user("prof_keep", role="teacher")
    student_id, _, student_hdrs = _make_user("stud_del", role="user", password="StrongPass123!")

    s = session_mod.get_session()
    try:
        cls = Class(name="KeepClass", join_code="KPC123", teacher_id=teacher_id)
        s.add(cls)
        s.commit()
        cls_id = int(cls.id)
    finally:
        s.close()

    personal_id, _ = _make_essay_with_verdict(student_id, class_id=None, overridden=False)
    class_essay_id, class_vid = _make_essay_with_verdict(student_id, class_id=cls_id, overridden=False)
    overridden_id, ov_vid = _make_essay_with_verdict(student_id, class_id=None, overridden=True)

    s = session_mod.get_session()
    try:
        Repository(s).log_audit(
            verdict_id=ov_vid,
            original_label="verified",
            new_label="hallucinated",
            user="prof_keep",
            note="Integrity review audit trail",
        )
        s.commit()
    finally:
        s.close()

    resp = client.request(
        "DELETE",
        "/api/users/me",
        json={"current_password": "StrongPass123!"},
        headers=student_hdrs,
    )
    assert resp.status_code == 200, resp.text

    s = session_mod.get_session()
    try:
        assert s.get(EssayRecord, personal_id) is None
        kept_class = s.get(EssayRecord, class_essay_id)
        kept_overridden = s.get(EssayRecord, overridden_id)
        assert kept_class is not None and kept_class.user_id is None
        assert kept_overridden is not None and kept_overridden.user_id is None
        assert s.get(VerdictRecord, class_vid) is not None
        assert s.get(VerdictRecord, ov_vid) is not None
        audit_rows = s.query(AuditLog).filter(AuditLog.verdict_id == ov_vid).all()
        assert len(audit_rows) == 1
    finally:
        s.close()


def test_basic_reanalyze_daily_cap_returns_429(sec_app_env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Basic tier repeated reanalysis on same essay hits _reanalyze_basic_daily_limiter (429)."""
    client, _tmp, _db = sec_app_env
    monkeypatch.setattr(essays_mod._reanalyze_basic_daily_limiter, "enforce_in_tests", True)
    student_id, _, student_hdrs = _make_user("stud_basic_re", role="user", plan_tier="basic")
    eid, _ = _make_essay_with_verdict(student_id, class_id=None, overridden=False)
    s = session_mod.get_session()
    try:
        essay_row = s.get(EssayRecord, eid)
        assert essay_row is not None
        essay_row.cis_json = json.dumps({"score": 95.0})
        s.commit()
    finally:
        s.close()

    daily_key = f"reanalyze_daily:{student_id}:{eid}"
    for _ in range(essays_mod._reanalyze_basic_daily_limiter.max_attempts):
        essays_mod._reanalyze_basic_daily_limiter.hit(daily_key)

    resp = client.post(f"/api/essays/{eid}/reanalyze", headers=student_hdrs)
    assert resp.status_code == 429


# ==============================================================================
# GROUP 4: Session Hashing, Pass-the-Hash Defense, Migration 0014 & SQLite 0600
# ==============================================================================


def test_session_stored_as_sha256_not_plaintext(sec_app_env) -> None:
    """sessions.token stores sha256:<hex> digest, never the raw JWT."""
    _client, _tmp, _db = sec_app_env
    user_id, raw_jwt, _ = _make_user("sess_hash_u")

    s = session_mod.get_session()
    try:
        row = s.query(DbSessionModel).filter(DbSessionModel.user_id == user_id).first()
        assert row is not None
        assert row.token.startswith("sha256:")
        assert row.token != raw_jwt
        assert row.token == hash_session_token(raw_jwt)
    finally:
        s.close()


def test_pass_the_hash_rejected_on_auth_and_logout(sec_app_env) -> None:
    """DB sha256: digest cannot authenticate OR log out the victim's active session."""
    client, _tmp, _db = sec_app_env
    user_id, _, real_hdrs = _make_user("pth_victim")

    s = session_mod.get_session()
    try:
        repo = Repository(s)
        row = s.query(DbSessionModel).filter(DbSessionModel.user_id == user_id).first()
        assert row is not None
        db_digest = row.token
        assert hash_session_token(db_digest) != db_digest
        assert repo.get_session_by_token(db_digest) is None
    finally:
        s.close()

    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {db_digest}"}).status_code == 401
    client.post("/api/auth/logout", headers={"Authorization": f"Bearer {db_digest}"})
    assert client.get("/api/auth/me", headers=real_hdrs).status_code == 200


def test_migration_0014_upgrade_and_downgrade(tmp_path: Path) -> None:
    """Migration 0014 hashes legacy plaintext sessions; downgrade removes hashed rows."""
    assert int(LATEST_SCHEMA_VERSION) >= 14
    db_file = tmp_path / "mig14.db"
    engine = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    with SessionLocal() as s:
        u = Repository(s).create_user(username="legacy", password_hash="hash", role="user")
        s.flush()
        s.execute(
            text(
                "INSERT INTO sessions (user_id, token, created_at, expires_at) "
                "VALUES (:uid, 'eyJhbGciOiJIUzI1NiJ9.legacy.sig', '2026-01-01 00:00:00', '2099-01-01 00:00:00')"
            ),
            {"uid": u.id},
        )
        s.commit()

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    with engine.begin() as conn:
        op = Operations(MigrationContext.configure(conn))
        _upgrade_0014(conn, op)
        rows = conn.execute(text("SELECT token FROM sessions")).fetchall()
        assert len(rows) == 1
        assert rows[0][0] == hash_session_token("eyJhbGciOiJIUzI1NiJ9.legacy.sig")

        _downgrade_0014(conn, op)
        assert conn.execute(text("SELECT token FROM sessions")).fetchall() == []
    engine.dispose()


def test_sqlite_db_file_enforces_0600_permissions(sec_app_env) -> None:
    """SQLite database files must be owner-only (0600) on POSIX."""
    _client, _tmp, db_path = sec_app_env
    if os.name == "posix":
        mode = stat.S_IMODE(db_path.stat().st_mode)
        assert mode & 0o077 == 0, f"Expected 0600 permissions on {db_path}, got {oct(mode)}"


# ==============================================================================
# GROUP 5: Email TLS Enforcement & Header Injection Defense (SEC-HIGH-04)
# ==============================================================================


@pytest.mark.parametrize(
    ("to_email", "subject"),
    [
        ("victim@example.edu\r\nBcc: attacker@evil.test", "Reset"),
        ("victim@example.edu", "Reset\nX-Injected: true"),
        ("victim@example.edu", "Reset\x00null"),
    ],
)
def test_email_header_injection_crlf_and_nul_rejected(to_email: str, subject: str) -> None:
    """CRLF and NUL bytes in recipient or subject raise ValueError before sending."""
    svc = EmailService()
    with pytest.raises(ValueError, match="header"):
        svc.send_raw_email(
            to_email=to_email,
            subject=subject,
            html_body="<p>hi</p>",
            text_body="hi",
            template_type="test",
        )


def test_email_smtp_ssl_and_starttls_enforce_strict_tls_context() -> None:
    """Both SMTP_SSL and STARTTLS pass an SSLContext with CERT_REQUIRED and check_hostname=True."""
    svc = EmailService()
    captured_contexts: list[ssl.SSLContext] = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            if "context" in kwargs and kwargs["context"] is not None:
                captured_contexts.append(kwargs["context"])

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            if context is not None:
                captured_contexts.append(context)

        def login(self, u, p):
            pass

        def sendmail(self, frm, to, msg):
            pass

    mock_email_cfg = MagicMock(
        enabled=True,
        smtp_host="smtp.example.org",
        smtp_port=465,
        smtp_user="u",
        normalized_password="p",
        from_email="no-reply@example.org",
        from_name="CITRA",
    )
    mock_settings = MagicMock(email=mock_email_cfg, app=MagicMock(env="development"))
    with (
        patch("integrity_checker.api.services.email_service.get_settings", return_value=mock_settings),
        patch("smtplib.SMTP_SSL", FakeSMTP),
    ):
        svc.send_raw_email(
            to_email="realuser@tdtu.edu.vn",
            subject="Valid SSL",
            html_body="<p>Body</p>",
            text_body="Body",
            template_type="test",
            force_smtp=True,
        )

    mock_email_cfg.smtp_port = 587
    with (
        patch("integrity_checker.api.services.email_service.get_settings", return_value=mock_settings),
        patch("smtplib.SMTP", FakeSMTP),
    ):
        svc.send_raw_email(
            to_email="realuser@tdtu.edu.vn",
            subject="Valid STARTTLS",
            html_body="<p>Body</p>",
            text_body="Body",
            template_type="test",
            force_smtp=True,
        )

    assert len(captured_contexts) == 2
    for ctx in captured_contexts:
        assert isinstance(ctx, ssl.SSLContext)
        assert ctx.verify_mode == ssl.CERT_REQUIRED
        assert ctx.check_hostname is True


# ==============================================================================
# GROUP 6: VNPay Production Hardening (SEC-HIGH-05)
# ==============================================================================


def test_vnpay_rejects_default_secret_in_production(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """VNPay fails closed when default/weak secret is used in production."""
    _client, _tmp, _db = sec_app_env
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("VNPAY_HASH_SECRET", raising=False)
    get_settings.cache_clear()

    with pytest.raises(ValueError, match="VNPAY_HASH_SECRET"):
        validate_vnpay_production_secret("production")


def test_vnpay_hides_sandbox_test_cards_in_production(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """VNPay create-payment-url omits sandbox_test_cards in production."""
    _client, _tmp, _db = sec_app_env
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("VNPAY_HASH_SECRET", "ProdOnlyStrongVNPaySecretKey_2026_XYZ987")
    monkeypatch.setenv("VNPAY_TMN_CODE", "PRODTNM1")
    monkeypatch.setenv("VNPAY_RETURN_URL", "https://citra.io.vn/billing/vnpay-return")
    monkeypatch.setattr(billing_mod, "is_test_runtime", lambda: False)
    get_settings.cache_clear()

    _, _, hdrs = _make_user("vnp_prod_buyer", plan_tier="basic")
    prod_app = create_app()
    with TestClient(prod_app) as prod_client:
        create_resp = prod_client.post(
            "/api/billing/create-checkout-session",
            json={"plan_tier": "pro", "billing_cycle": "monthly"},
            headers=hdrs,
        )
        assert create_resp.status_code == 200
        sess_id = create_resp.json()["session_id"]

        vnp_resp = prod_client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": sess_id},
            headers=hdrs,
        )
        assert vnp_resp.status_code == 200
        assert vnp_resp.json().get("sandbox_test_cards") in (None, {})


def test_vnpay_ipn_rejects_mismatched_tmn_code(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """VNPay IPN rejects mismatched vnp_TmnCode even when HMAC matches the hash secret."""
    client, _tmp, _db = sec_app_env
    secret = "UnitTestVNPaySecretKey_2026_SecureEnough"
    monkeypatch.setenv("VNPAY_HASH_SECRET", secret)
    monkeypatch.setenv("VNPAY_TMN_CODE", "CITRATEST")
    get_settings.cache_clear()

    svc = VNPayService()
    bad_params = svc.build_signed_return_params(
        txn_ref="CITRA_BAD_TMN",
        amount_vnd=500000,
        order_info="Test",
        response_code="00",
    )
    bad_params["vnp_TmnCode"] = "WRONG_TMN"
    unsigned = {k: v for k, v in bad_params.items() if k not in ("vnp_SecureHash", "vnp_SecureHashType")}
    bad_params["vnp_SecureHash"] = VNPayService.compute_hmac_sha512(
        secret, svc.build_sorted_query_string(unsigned)
    )
    ipn_resp = client.get("/api/billing/vnpay/ipn", params=bad_params)
    assert ipn_resp.status_code == 200
    assert ipn_resp.json()["RspCode"] != "00"


def test_vnpay_promo_mutation_invalidates_stale_txn_ref(sec_app_env) -> None:
    """Applying a promo code clears stale vnp_txn_ref so old VNPay amount cannot be replayed."""
    client, _tmp, _db = sec_app_env
    user_id, _, hdrs = _make_user("promo_vnp_u", plan_tier="basic")
    s = session_mod.get_session()
    try:
        promo = PromoCode(
            code="SAVE20",
            discount_type="percent",
            discount_value=20.0,
            is_active=True,
            max_uses=10,
            used_count=0,
        )
        tx = BillingTransaction(
            user_id=user_id,
            plan_tier="pro",
            billing_cycle="monthly",
            subtotal_usd=20.0,
            discount_usd=0.0,
            amount_usd=20.0,
            currency="usd",
            status="pending",
            payment_mode="demo",
            payment_method="vnpay",
            stripe_session_id="cs_test_vnp_promo_1",
            vnp_txn_ref="STALE_TXN_REF_123",
        )
        s.add_all([promo, tx])
        s.commit()
    finally:
        s.close()

    resp = client.post(
        "/api/billing/checkout-session/cs_test_vnp_promo_1/promo",
        json={"code": "SAVE20"},
        headers=hdrs,
    )
    assert resp.status_code == 200, resp.text
    s = session_mod.get_session()
    try:
        updated_tx = (
            s.query(BillingTransaction)
            .filter(BillingTransaction.stripe_session_id == "cs_test_vnp_promo_1")
            .first()
        )
        assert updated_tx is not None
        assert updated_tx.vnp_txn_ref is None
    finally:
        s.close()


# ==============================================================================
# GROUP 7: Stripe Webhook Security & Full Subscription Lifecycle (SEC-HIGH-06, R2-M-02)
# ==============================================================================


def test_stripe_webhook_rejects_missing_tampered_stale_and_oversized(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Webhook rejects missing/tampered/stale sigs (400) and >512KB payloads (413)."""
    client, _tmp, _db = sec_app_env
    wh_secret = "whsec_unit_test_secret_0123456789"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", wh_secret)

    payload = json.dumps({"id": "evt_sig_001", "type": "ping.unhandled", "data": {"object": {}}}).encode()

    assert client.post("/api/billing/stripe/webhook", content=payload).status_code == 400
    assert (
        client.post(
            "/api/billing/stripe/webhook",
            content=payload,
            headers={"Stripe-Signature": f"t={int(time.time())},v1={'0' * 64}"},
        ).status_code
        == 400
    )
    stale_sig = _sign_stripe_payload(payload, wh_secret, ts=int(time.time()) - 600)
    assert (
        client.post(
            "/api/billing/stripe/webhook",
            content=payload,
            headers={"Stripe-Signature": stale_sig},
        ).status_code
        == 400
    )
    big_payload = b"{" + b" " * (520 * 1024) + b"}"
    assert (
        client.post(
            "/api/billing/stripe/webhook",
            content=big_payload,
            headers={"Stripe-Signature": _sign_stripe_payload(big_payload, wh_secret)},
        ).status_code
        == 413
    )


def test_stripe_webhook_multi_v1_and_duplicate_idempotency(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Multi-v1 Stripe-Signature verifies properly and duplicate event_id returns 200 duplicate=True."""
    client, _tmp, _db = sec_app_env
    wh_secret = "whsec_unit_test_secret_idemp"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", wh_secret)

    payload = json.dumps({"id": "evt_idemp_002", "type": "ping.unhandled", "data": {"object": {}}}).encode()
    valid_sig = _sign_stripe_payload(payload, wh_secret)
    ts_part, v1_part = valid_sig.split(",", 1)
    multi_sig = f"{ts_part},v1={'a' * 64},{v1_part}"

    r1 = client.post("/api/billing/stripe/webhook", content=payload, headers={"Stripe-Signature": multi_sig})
    assert r1.status_code == 200
    assert r1.json().get("duplicate") is not True

    r2 = client.post("/api/billing/stripe/webhook", content=payload, headers={"Stripe-Signature": multi_sig})
    assert r2.status_code == 200
    assert r2.json().get("duplicate") is True


def test_stripe_checkout_completed_fail_closed_on_missing_amount_or_currency(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """checkout.session.completed without amount_total/currency must NEVER upgrade user."""
    client, _tmp, _db = sec_app_env
    wh_secret = "whsec_unit_test_secret_failclosed"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", wh_secret)
    user_id, _, _ = _make_user("stripe_failclosed_u", plan_tier="basic")

    s = session_mod.get_session()
    try:
        s.add(
            BillingTransaction(
                user_id=user_id,
                plan_tier="pro",
                billing_cycle="monthly",
                subtotal_usd=20.0,
                discount_usd=0.0,
                amount_usd=20.0,
                currency="usd",
                status="pending",
                payment_mode="stripe_live",
                payment_method="stripe",
                stripe_session_id="cs_live_missing_amt",
            )
        )
        s.commit()
    finally:
        s.close()

    payload = json.dumps(
        {
            "id": "evt_missing_amt_1",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_live_missing_amt",
                    "payment_status": "paid",
                    "customer": "cus_missing_amt",
                }
            },
        }
    ).encode()
    resp = client.post(
        "/api/billing/stripe/webhook",
        content=payload,
        headers={"Stripe-Signature": _sign_stripe_payload(payload, wh_secret)},
    )
    assert resp.status_code == 200
    s = session_mod.get_session()
    try:
        u = Repository(s).get_user_by_id(user_id)
        assert u is not None and u.plan_tier == "basic"
    finally:
        s.close()


def test_stripe_invoice_paid_restores_downgraded_plan_and_updates_month2_pi(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2-M-02: Delayed invoice.paid restores plan_tier from latest_tx and records Month 2+ payment_intent."""
    client, _tmp, _db = sec_app_env
    wh_secret = "whsec_unit_test_secret_renew"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", wh_secret)
    user_id, _, _ = _make_user("stripe_renew_u", plan_tier="basic")

    s = session_mod.get_session()
    try:
        u = Repository(s).get_user_by_id(user_id)
        assert u is not None
        u.stripe_customer_id = "cus_renew_01"
        u.stripe_subscription_id = "sub_renew_01"
        u.plan_tier = "basic"
        u.subscription_status = "past_due"
        s.add(
            BillingTransaction(
                user_id=user_id,
                plan_tier="ultra",
                billing_cycle="monthly",
                subtotal_usd=200.0,
                discount_usd=0.0,
                amount_usd=200.0,
                currency="usd",
                status="succeeded",
                payment_mode="stripe_live",
                payment_method="stripe",
                stripe_session_id="cs_renew_m1",
                stripe_payment_intent_id="pi_month1_old",
                paid_at=datetime.now(UTC) - timedelta(days=30),
            )
        )
        s.commit()
    finally:
        s.close()

    next_end = int((datetime.now(UTC) + timedelta(days=31)).timestamp())
    payload = json.dumps(
        {
            "id": "evt_invoice_paid_m2",
            "type": "invoice.paid",
            "data": {
                "object": {
                    "customer": "cus_renew_01",
                    "subscription": "sub_renew_01",
                    "payment_intent": "pi_month2_fresh_999",
                    "lines": {"data": [{"period": {"end": next_end}}]},
                }
            },
        }
    ).encode()
    resp = client.post(
        "/api/billing/stripe/webhook",
        content=payload,
        headers={"Stripe-Signature": _sign_stripe_payload(payload, wh_secret)},
    )
    assert resp.status_code == 200

    s = session_mod.get_session()
    try:
        repo = Repository(s)
        u = repo.get_user_by_id(user_id)
        assert u is not None
        assert u.plan_tier == "ultra"
        assert u.subscription_status == "active"
        tx = repo.get_latest_paid_transaction_for_user(user_id)
        assert tx is not None
        assert tx.stripe_payment_intent_id == "pi_month2_fresh_999"
    finally:
        s.close()


def test_stripe_partial_vs_full_refund(sec_app_env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Partial refund preserves plan; full refund downgrades to basic."""
    client, _tmp, _db = sec_app_env
    wh_secret = "whsec_unit_test_secret_refund"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", wh_secret)
    u1_id, _, _ = _make_user("refund_user", plan_tier="pro")
    s = session_mod.get_session()
    try:
        u1 = Repository(s).get_user_by_id(u1_id)
        assert u1 is not None
        u1.stripe_customer_id = "cus_ref_1"
        s.commit()
    finally:
        s.close()

    partial = json.dumps(
        {
            "id": "evt_ref_partial",
            "type": "charge.refunded",
            "data": {"object": {"customer": "cus_ref_1", "refunded": False, "amount": 2000, "amount_refunded": 500}},
        }
    ).encode()
    assert (
        client.post(
            "/api/billing/stripe/webhook",
            content=partial,
            headers={"Stripe-Signature": _sign_stripe_payload(partial, wh_secret)},
        ).status_code
        == 200
    )
    s = session_mod.get_session()
    try:
        assert Repository(s).get_user_by_id(u1_id).plan_tier == "pro"  # type: ignore[union-attr]
    finally:
        s.close()

    full = json.dumps(
        {
            "id": "evt_ref_full",
            "type": "charge.refunded",
            "data": {"object": {"customer": "cus_ref_1", "refunded": True, "amount": 2000, "amount_refunded": 2000}},
        }
    ).encode()
    assert (
        client.post(
            "/api/billing/stripe/webhook",
            content=full,
            headers={"Stripe-Signature": _sign_stripe_payload(full, wh_secret)},
        ).status_code
        == 200
    )
    s = session_mod.get_session()
    try:
        assert Repository(s).get_user_by_id(u1_id).plan_tier == "basic"  # type: ignore[union-attr]
    finally:
        s.close()


def test_stripe_dispute_charge_fallback_and_path_traversal_guard(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dispute resolves customer via AsyncClient for valid charge_id and rejects path traversal charge_id."""
    client, _tmp, _db = sec_app_env
    wh_secret = "whsec_unit_test_secret_disp"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", wh_secret)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_unit_secret_9999")
    u2_id, _, _ = _make_user("dispute_user", plan_tier="ultra")
    s = session_mod.get_session()
    try:
        u2 = Repository(s).get_user_by_id(u2_id)
        assert u2 is not None
        u2.stripe_customer_id = "cus_disp_2"
        s.commit()
    finally:
        s.close()

    mock_get = AsyncMock()
    mock_client_instance = MagicMock()
    mock_client_instance.__aenter__ = AsyncMock(return_value=mock_client_instance)
    mock_client_instance.__aexit__ = AsyncMock(return_value=False)
    mock_client_instance.get = mock_get

    # Path traversal charge_id MUST NOT trigger outbound HTTP
    bad_dispute = json.dumps(
        {
            "id": "evt_disp_traversal",
            "type": "charge.dispute.created",
            "data": {"object": {"charge": "../../v1/balance"}},
        }
    ).encode()
    with patch("httpx.AsyncClient", return_value=mock_client_instance):
        assert (
            client.post(
                "/api/billing/stripe/webhook",
                content=bad_dispute,
                headers={"Stripe-Signature": _sign_stripe_payload(bad_dispute, wh_secret)},
            ).status_code
            == 200
        )
    mock_get.assert_not_called()

    # Valid charge_id resolves via Stripe Charge API and revokes Ultra plan
    fake_resp = MagicMock(status_code=200)
    fake_resp.json.return_value = {"id": "ch_valid_disp_1234", "customer": "cus_disp_2"}
    mock_get.return_value = fake_resp
    valid_dispute = json.dumps(
        {
            "id": "evt_disp_valid",
            "type": "charge.dispute.created",
            "data": {"object": {"charge": "ch_valid_disp_1234"}},
        }
    ).encode()
    with patch("httpx.AsyncClient", return_value=mock_client_instance):
        assert (
            client.post(
                "/api/billing/stripe/webhook",
                content=valid_dispute,
                headers={"Stripe-Signature": _sign_stripe_payload(valid_dispute, wh_secret)},
            ).status_code
            == 200
        )
    mock_get.assert_awaited_once()
    s = session_mod.get_session()
    try:
        assert Repository(s).get_user_by_id(u2_id).plan_tier == "basic"  # type: ignore[union-attr]
    finally:
        s.close()


def test_stripe_stale_sub_deleted_ignored_and_past_due_blocks_reactivate(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stale sub_OLD deletion ignored; invoice.payment_failed sets past_due, drops policy to basic, blocks /reactivate."""
    client, _tmp, _db = sec_app_env
    wh_secret = "whsec_unit_test_secret_sub"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", wh_secret)
    user_id, _, hdrs = _make_user("sub_guard_u", plan_tier="pro")

    s = session_mod.get_session()
    try:
        u = Repository(s).get_user_by_id(user_id)
        assert u is not None
        u.stripe_customer_id = "cus_sub_guard"
        u.stripe_subscription_id = "sub_NEW_ACTIVE"
        u.cancel_at_period_end = True
        s.commit()
    finally:
        s.close()

    stale_del = json.dumps(
        {
            "id": "evt_stale_del_1",
            "type": "customer.subscription.deleted",
            "data": {"object": {"id": "sub_OLD_CANCELLED", "customer": "cus_sub_guard"}},
        }
    ).encode()
    client.post(
        "/api/billing/stripe/webhook",
        content=stale_del,
        headers={"Stripe-Signature": _sign_stripe_payload(stale_del, wh_secret)},
    )
    s = session_mod.get_session()
    try:
        u = Repository(s).get_user_by_id(user_id)
        assert u is not None and u.plan_tier == "pro" and u.stripe_subscription_id == "sub_NEW_ACTIVE"
    finally:
        s.close()

    pay_fail = json.dumps(
        {
            "id": "evt_pay_fail_1",
            "type": "invoice.payment_failed",
            "data": {"object": {"customer": "cus_sub_guard", "subscription": "sub_NEW_ACTIVE"}},
        }
    ).encode()
    client.post(
        "/api/billing/stripe/webhook",
        content=pay_fail,
        headers={"Stripe-Signature": _sign_stripe_payload(pay_fail, wh_secret)},
    )
    s = session_mod.get_session()
    try:
        u = Repository(s).get_user_by_id(user_id)
        assert u is not None and u.subscription_status == "past_due"
        assert get_user_plan_policy(u).tier == "basic"
    finally:
        s.close()

    assert client.post("/api/billing/reactivate", headers=hdrs).status_code == 400


def test_prod_checkout_without_stripe_blocks_verify_session_bypass(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In production runtime without STRIPE_SECRET_KEY, /verify-session rejects vnpay_pending/demo sessions (403)."""
    _client, _tmp, _db = sec_app_env
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.setattr(billing_mod, "is_test_runtime", lambda: False)
    get_settings.cache_clear()

    _, _, hdrs = _make_user("prod_bypass_u", plan_tier="basic")
    prod_app = create_app()
    with TestClient(prod_app) as prod_client:
        create_resp = prod_client.post(
            "/api/billing/create-checkout-session",
            json={"plan_tier": "pro", "billing_cycle": "monthly"},
            headers=hdrs,
        )
        assert create_resp.status_code == 200
        sess_id = create_resp.json()["session_id"]
        assert sess_id.startswith("cs_vnp_pending_")

        verify_resp = prod_client.post(
            "/api/billing/verify-session",
            json={"session_id": sess_id},
            headers=hdrs,
        )
        assert verify_resp.status_code == 403


# ==============================================================================
# GROUP 8: Account Security, Password Policy & API Keys (SEC-HIGH-07)
# ==============================================================================


def test_email_change_requires_password_and_revokes_other_sessions_and_keys(sec_app_env) -> None:
    """PATCH /api/users/me email change requires current_password and revokes other sessions & API keys."""
    client, _tmp, _db = sec_app_env
    uid, _, hdrs1 = _make_user("em_chg_u", plan_tier="ultra", password="StrongPass123!")

    s = session_mod.get_session()
    try:
        repo = Repository(s)
        u = repo.get_user_by_id(uid)
        assert u is not None
        token2, exp2 = auth_mod._create_token(u)
        repo.create_session(uid, token2, exp2)
        raw_api_key, _ = repo.create_api_key(user_id=uid, name="ci-key")
        repo.commit()
    finally:
        s.close()
    hdrs2 = {"Authorization": f"Bearer {token2}"}

    assert client.patch("/api/users/me", json={"email": "newmail@example.edu"}, headers=hdrs1).status_code == 400

    ok = client.patch(
        "/api/users/me",
        json={"email": "newmail@example.edu", "current_password": "StrongPass123!"},
        headers=hdrs1,
    )
    assert ok.status_code == 200, ok.text
    assert client.get("/api/auth/me", headers=hdrs1).status_code == 200
    assert client.get("/api/auth/me", headers=hdrs2).status_code == 401
    assert client.get("/api/essays", headers={"X-API-Key": raw_api_key}).status_code == 401


def test_email_change_rate_limits_before_bcrypt(sec_app_env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Email change rate limiter fires 429 BEFORE verifying bcrypt password."""
    client, _tmp, _db = sec_app_env
    monkeypatch.setattr(users_mod._sensitive_user_action_limiter, "enforce_in_tests", True)
    uid, _, hdrs = _make_user("em_rl_u", password="StrongPass123!")
    rl_key = f"email_change_pw:{uid}"
    for _ in range(users_mod._sensitive_user_action_limiter.max_attempts):
        users_mod._sensitive_user_action_limiter.hit(rl_key)

    with patch("integrity_checker.api.routes.auth._verify_password") as mock_verify:
        resp = client.patch(
            "/api/users/me",
            json={"email": "another@example.edu", "current_password": "WrongPassword123!"},
            headers=hdrs,
        )
        assert resp.status_code == 429
        mock_verify.assert_not_called()


def test_api_key_rejects_expired_and_downgraded_basic_user(sec_app_env) -> None:
    """X-API-Key rejects expired keys (401) and downgraded Basic users (403)."""
    client, _tmp, _db = sec_app_env
    uid, _, _ = _make_user("apikey_u", plan_tier="ultra")

    s = session_mod.get_session()
    try:
        repo = Repository(s)
        expired_raw, expired_row = repo.create_api_key(user_id=uid, name="expired", expires_in_days=1)
        expired_row.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        active_raw, _ = repo.create_api_key(user_id=uid, name="active", expires_in_days=7)
        repo.commit()
    finally:
        s.close()

    assert client.get("/api/essays", headers={"X-API-Key": expired_raw}).status_code == 401
    assert client.get("/api/essays", headers={"X-API-Key": active_raw}).status_code == 200

    s = session_mod.get_session()
    try:
        u = Repository(s).get_user_by_id(uid)
        assert u is not None
        u.plan_tier = "basic"
        s.commit()
    finally:
        s.close()
    assert client.get("/api/essays", headers={"X-API-Key": active_raw}).status_code == 403


def test_password_reset_revokes_api_keys_and_blocks_deactivated(sec_app_env) -> None:
    """Password reset revokes all API keys and rejects deactivated accounts."""
    client, _tmp, _db = sec_app_env
    uid, _, _ = _make_user("reset_u", plan_tier="ultra", email="reset_u@example.edu")
    s = session_mod.get_session()
    try:
        repo = Repository(s)
        raw_key, _ = repo.create_api_key(user_id=uid, name="reset-revoke-key")
        raw_reset, _ = repo.create_auth_token(
            user_id=uid,
            token_type="password_reset",
            expires_at=datetime.now(UTC) + timedelta(minutes=30),
        )
        repo.commit()
    finally:
        s.close()

    assert client.get("/api/essays", headers={"X-API-Key": raw_key}).status_code == 200
    reset_resp = client.post(
        "/api/auth/reset-password",
        json={"token": raw_reset, "new_password": "BrandNewStrongPass99!"},
    )
    assert reset_resp.status_code == 200, reset_resp.text
    assert client.get("/api/essays", headers={"X-API-Key": raw_key}).status_code == 401

    uid2, _, _ = _make_user("deact_u", is_active=False, email="deact_u@example.edu")
    s = session_mod.get_session()
    try:
        repo = Repository(s)
        raw_reset2, _ = repo.create_auth_token(
            user_id=uid2,
            token_type="password_reset",
            expires_at=datetime.now(UTC) + timedelta(minutes=30),
        )
        repo.commit()
    finally:
        s.close()
    assert (
        client.post(
            "/api/auth/reset-password",
            json={"token": raw_reset2, "new_password": "BrandNewStrongPass99!"},
        ).status_code
        in (400, 403)
    )


@pytest.mark.parametrize("weak_pw", ["password123", "12345678", "qwerty123", "admin123", "short7!"])
def test_common_weak_and_short_passwords_rejected_on_register(sec_app_env, weak_pw: str) -> None:
    """Common weak passwords and <8-char passwords are rejected on registration."""
    client, _tmp, _db = sec_app_env
    resp = client.post(
        "/api/auth/register",
        json={
            "username": f"weak_{abs(hash(weak_pw)) % 10000}",
            "email": f"weak_{abs(hash(weak_pw)) % 10000}@example.edu",
            "password": weak_pw,
            "full_name": "Weak Test",
        },
    )
    assert resp.status_code in (400, 422)


# ==============================================================================
# GROUP 9: Plan Feature Gating (SEC-MED-01)
# ==============================================================================


def test_plan_gating_basic_pro_ultra_page_preview_and_exports(sec_app_env) -> None:
    """Basic -> 402 on page-preview/csv/pdf/docx; Pro -> 200 on csv & 403 on Ultra API keys; Ultra -> 201 API key."""
    client, _tmp, _db = sec_app_env
    basic_id, _, basic_hdrs = _make_user("plan_basic", plan_tier="basic")
    pro_id, _, pro_hdrs = _make_user("plan_pro", plan_tier="pro")
    _ultra_id, _, ultra_hdrs = _make_user("plan_ultra", plan_tier="ultra")

    b_eid, _ = _make_essay_with_verdict(basic_id)
    p_eid, _ = _make_essay_with_verdict(pro_id)

    assert client.get(f"/api/essays/{b_eid}/page-preview/1", headers=basic_hdrs).status_code == 402
    assert client.get(f"/api/essays/{b_eid}/report?format=csv", headers=basic_hdrs).status_code == 402
    assert client.get(f"/api/essays/{b_eid}/report?format=pdf", headers=basic_hdrs).status_code == 402
    assert client.get(f"/api/essays/{b_eid}/report?format=docx", headers=basic_hdrs).status_code == 402
    assert client.post("/api/users/me/api-keys", json={"name": "basic-nope"}, headers=basic_hdrs).status_code in (402, 403)
    assert client.get(f"/api/essays/{p_eid}/report?format=csv", headers=pro_hdrs).status_code == 200
    assert client.post("/api/users/me/api-keys", json={"name": "pro-ok"}, headers=pro_hdrs).status_code in (200, 201)
    assert client.post("/api/users/me/api-keys", json={"name": "ultra-ok"}, headers=ultra_hdrs).status_code in (200, 201)


# ==============================================================================
# GROUP 10: Non-Deterministic Revocable Share Tokens & Export Opt-Out (SEC-MED-02)
# ==============================================================================


def test_share_token_non_deterministic_permanent_revocation_and_rate_limit(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same-second re-share generates distinct nonce token; revoked token never resurrects; public endpoint rate-limited."""
    client, _tmp, _db = sec_app_env
    monkeypatch.setattr(essays_mod._share_public_read_limiter, "enforce_in_tests", True)
    uid, _, hdrs = _make_user("share_u", plan_tier="pro")
    eid, _ = _make_essay_with_verdict(uid)

    r1 = client.post(f"/api/essays/{eid}/share", headers=hdrs)
    assert r1.status_code == 200
    tok1 = r1.json()["share_token"]

    assert client.get(f"/api/essays/shared/{tok1}").status_code == 200
    assert client.delete(f"/api/essays/{eid}/share", headers=hdrs).status_code == 200
    assert client.get(f"/api/essays/shared/{tok1}").status_code == 403

    r2 = client.post(f"/api/essays/{eid}/share", headers=hdrs)
    assert r2.status_code == 200
    tok2 = r2.json()["share_token"]
    assert tok2 != tok1
    assert client.get(f"/api/essays/shared/{tok1}").status_code == 403
    assert client.get(f"/api/essays/shared/{tok2}").status_code == 200

    res = None
    for _ in range(essays_mod._share_public_read_limiter.max_attempts + 2):
        res = client.get(f"/api/essays/shared/{tok2}")
        if res.status_code == 429:
            break
    assert res is not None and res.status_code == 429


def test_report_pdf_and_docx_include_share_link_toggle_and_persistence(sec_app_env) -> None:
    """include_share_link=false omits share token creation; true persists a working active token after revocation."""
    client, _tmp, _db = sec_app_env
    uid, _, hdrs = _make_user("export_optout_u", plan_tier="pro")
    eid, _ = _make_essay_with_verdict(uid)

    client.delete(f"/api/essays/{eid}/share", headers=hdrs)

    assert client.get(f"/api/essays/{eid}/report?format=pdf&include_share_link=false", headers=hdrs).status_code == 200
    assert client.get(f"/api/essays/{eid}/report?format=docx&include_share_link=false", headers=hdrs).status_code == 200
    s = session_mod.get_session()
    try:
        active_tokens = (
            s.query(EssayShareToken)
            .filter(EssayShareToken.essay_id == eid, EssayShareToken.revoked_at.is_(None))
            .all()
        )
        assert active_tokens == []
    finally:
        s.close()

    assert client.get(f"/api/essays/{eid}/report?format=pdf&include_share_link=true", headers=hdrs).status_code == 200
    s = session_mod.get_session()
    try:
        active_tokens = (
            s.query(EssayShareToken)
            .filter(EssayShareToken.essay_id == eid, EssayShareToken.revoked_at.is_(None))
            .all()
        )
        assert len(active_tokens) >= 1
    finally:
        s.close()


# ==============================================================================
# GROUP 11: Avatar Upload Sanitization & Sandbox Headers (SEC-MED-03)
# ==============================================================================


def test_avatar_upload_reencodes_strips_trailing_payload_rejects_polyglot_and_sets_sandbox_csp(
    sec_app_env,
) -> None:
    """Avatar upload strips trailing bytes via Pillow re-encode, rejects fake JPEG (400), and sets sandbox CSP."""
    client, tmp_path, _db = sec_app_env
    uid, _, hdrs = _make_user("avatar_u")
    avatars_dir = tmp_path / "data" / "avatars"

    bad_resp = client.post(
        "/api/users/me/avatar",
        files={"file": ("evil.jpg", b"\xff\xd8\xff<script>alert(1)</script>", "image/jpeg")},
        headers=hdrs,
    )
    assert bad_resp.status_code == 400

    marker = b"TRAILING_POLYGLOT_PAYLOAD_SECRET"
    ok_resp = client.post(
        "/api/users/me/avatar",
        files={"file": ("photo.jpg", _make_real_jpeg_bytes(trailing_junk=marker), "image/jpeg")},
        headers=hdrs,
    )
    assert ok_resp.status_code == 200, ok_resp.text
    avatar_url = ok_resp.json()["avatar_url"]
    assert avatar_url and f"/{uid}_" in avatar_url
    saved_name = avatar_url.split("/")[-1].split("?")[0]
    assert marker not in (avatars_dir / saved_name).read_bytes()

    serve_resp = client.get(avatar_url.split("?")[0])
    assert serve_resp.status_code == 200
    csp = serve_resp.headers.get("content-security-policy", "")
    assert "default-src 'none'" in csp and "sandbox" in csp

    with pytest.raises(ValueError):
        AvatarService(base_dir=avatars_dir).save(uid, b"", "image/jpeg")


# ==============================================================================
# GROUP 12: DOCX OOXML Security (SEC-MED-13 & BLOCKER-R2-1)
# ==============================================================================


def test_docx_rejects_external_attached_template(tmp_path: Path) -> None:
    """TargetMode='External' attachedTemplate relationship is blocked."""
    p = _build_docx_zip(
        tmp_path,
        "ext_template.docx",
        {
            "word/_rels/settings.xml.rels": (
                b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate" '
                b'Target="https://evil.test/payload.dotm" TargetMode="External"/></Relationships>'
            )
        },
    )
    with pytest.raises(ValueError, match="Unsafe external relationship"):
        DocxParser._validate_docx_archive(p)


@pytest.mark.parametrize("bad_target", ["file:///etc/passwd", r"\\10.0.0.1\share\a", "ms-msdt:/id PCWDiagnostic"])
def test_docx_rejects_unsafe_external_hyperlink_schemes(tmp_path: Path, bad_target: str) -> None:
    """file://, UNC, and ms-msdt: external hyperlink targets are blocked."""
    p = _build_docx_zip(
        tmp_path,
        "bad_link.docx",
        {
            "word/_rels/document.xml.rels": (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
                f'Target="{bad_target}" TargetMode="External"/></Relationships>'
            ).encode()
        },
    )
    with pytest.raises(ValueError, match="Unsafe external hyperlink"):
        DocxParser._validate_docx_archive(p)


@pytest.mark.parametrize("member", ["word/document.xml", "word/footnotes.xml", "word/endnotes.xml", "word/header1.bin"])
def test_docx_rejects_dde_across_all_word_parts(tmp_path: Path, member: str) -> None:
    """DDEAUTO in document.xml, footnotes.xml, endnotes.xml, and XML-overridden non-.xml Word parts is rejected."""
    dde_xml = (
        b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b'<w:body><w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        b'<w:r><w:instrText>DDEAUTO c:\\windows\\system32\\cmd.exe "/k calc"</w:instrText></w:r>'
        b'<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:body></w:document>'
    )
    members: dict[str, bytes] = {member: dde_xml}
    if member.endswith(".bin"):
        members["[Content_Types].xml"] = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            b'<Default Extension="xml" ContentType="application/xml"/>'
            b'<Override PartName="/word/header1.bin" '
            b'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
            b"</Types>"
        )
    p = _build_docx_zip(tmp_path, "dde.docx", members)
    with pytest.raises(ValueError, match="Unsafe Word field"):
        DocxParser._validate_docx_archive(p)


def test_docx_rejects_delinstrtext_and_nested_separate_double_pop_bypass(tmp_path: Path) -> None:
    """w:delInstrText AND BLOCKER-R2-1 nested begin->separate->end DDE split bypass are rejected."""
    del_xml = (
        b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b'<w:body><w:p><w:del><w:r><w:delInstrText>INCLUDEPICTURE "http://evil.test/x.png"</w:delInstrText></w:r></w:del>'
        b"</w:p></w:body></w:document>"
    )
    with pytest.raises(ValueError, match="Unsafe Word field"):
        DocxParser._validate_docx_archive(_build_docx_zip(tmp_path, "del.docx", {"word/document.xml": del_xml}))

    nested_bypass_xml = (
        b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b"<w:body><w:p>"
        b'<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        b"<w:r><w:instrText>DD</w:instrText></w:r>"
        b'<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        b'<w:r><w:instrText>QUOTE ""</w:instrText></w:r>'
        b'<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        b'<w:r><w:fldChar w:fldCharType="end"/></w:r>'
        b'<w:r><w:instrText>EAUTO cmd.exe "/c calc"</w:instrText></w:r>'
        b'<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        b'<w:r><w:fldChar w:fldCharType="end"/></w:r>'
        b"</w:p></w:body></w:document>"
    )
    with pytest.raises(ValueError, match="Unsafe Word field"):
        DocxParser._validate_docx_archive(
            _build_docx_zip(tmp_path, "nested_bypass.docx", {"word/document.xml": nested_bypass_xml})
        )

    dtd_notes = (
        b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY x "y">]>'
        b'<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b"<w:instrText>DDEAUTO cmd</w:instrText></w:footnotes>"
    )
    with pytest.raises(ValueError):
        DocxParser._validate_docx_archive(_build_docx_zip(tmp_path, "dtd_notes.docx", {"word/footnotes.xml": dtd_notes}))


def test_docx_allows_legitimate_zotero_json_and_https_hyperlink_fields(tmp_path: Path) -> None:
    """R2-H-01 regression guard: Zotero JSON fields & https:// hyperlinks MUST NOT trigger false positives."""
    safe_xml = (
        b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b"<w:body><w:p>"
        b'<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        b'<w:r><w:instrText> ADDIN ZOTERO_ITEM CSL_CITATION {"database":"Scopus","link":"https://doi.org/10.1000/1","include":true} </w:instrText></w:r>'
        b'<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        b"<w:r><w:t>(Vaswani et al., 2017)</w:t></w:r>"
        b'<w:r><w:fldChar w:fldCharType="end"/></w:r>'
        b'<w:fldSimple w:instr=\'HYPERLINK "https://arxiv.org/abs/1706.03762"\'><w:r><w:t>Paper</w:t></w:r></w:fldSimple>'
        b"</w:p></w:body></w:document>"
    )
    DocxParser._validate_docx_archive(_build_docx_zip(tmp_path, "zotero_safe.docx", {"word/document.xml": safe_xml}))


# ==============================================================================
# GROUP 13: Audit Events, Log Redaction, Mass Assignment, DoS, ML, Proxy IP, SSE
# ==============================================================================


def test_audit_security_events_endpoint_returns_events_for_admin_and_403_for_user(sec_app_env) -> None:
    """GET /api/audit/security-events returns action/event_type/request_id for admin and 403 for non-admin."""
    client, _tmp, _db = sec_app_env
    admin_id, _, admin_hdrs = _make_user("sec_admin", role="admin")
    _, _, user_hdrs = _make_user("sec_user", role="user")

    s = session_mod.get_session()
    try:
        Repository(s).log_security_event(
            "auth_login_failed",
            actor_id=admin_id,
            actor_username="sec_admin",
            actor_role="admin",
            target_type="user",
            request_id="req-audit-123",
            metadata={"reason": "bad_password"},
        )
        s.commit()
    finally:
        s.close()

    assert client.get("/api/audit/security-events", headers=user_hdrs).status_code == 403
    resp = client.get("/api/audit/security-events?event_type=auth_login_failed", headers=admin_hdrs)
    assert resp.status_code == 200, resp.text
    items = resp.json()
    assert isinstance(items, list) and len(items) >= 1
    assert items[0]["action"] == "auth_login_failed"
    assert items[0]["event_type"] == "auth_login_failed"
    assert items[0]["request_id"] == "req-audit-123"


def test_sanitize_log_text_redacts_secrets_and_control_chars() -> None:
    """sanitize_log_text scrubs Bearer/JWT/API keys/webhook secrets/share tokens/query api_key/CRLF/ANSI."""
    dirty = (
        "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signature12345 "
        "citra_live_abcdef1234567890 whsec_secretvalue999 sk_live_secretvalue999 "
        "sh_42_1999999999_0123456789abcdef0123456789abcdef01234567 "
        "https://serpapi.com/search?api_key=MY_SUPER_SECRET_KEY&q=test\r\n\x1b[31mFAKE\x1b[0m"
    )
    clean = sanitize_log_text(dirty)
    for leaked in (
        "signature12345",
        "abcdef1234567890",
        "secretvalue999",
        "0123456789abcdef0123456789abcdef01234567",
        "MY_SUPER_SECRET_KEY",
        "\r",
        "\n",
        "\x1b",
    ):
        assert leaked not in clean


def test_serpapi_client_sanitizes_transport_errors() -> None:
    """SerpApiClient scrubs api_key secrets from transport error strings before storing in _last_api_error."""
    client = SerpApiClient(api_key="SERP_TOP_SECRET_KEY_888")

    class FailingSearch:
        def __init__(self, params):
            self.params = params

        def get_dict(self):
            raise RuntimeError("GET https://serpapi.com/search?api_key=SERP_TOP_SECRET_KEY_888 failed")

    fake_serpapi = MagicMock(GoogleScholarSearch=FailingSearch)
    with patch.dict("sys.modules", {"serpapi": fake_serpapi}):
        result = client._sync_search("Attention Is All You Need", year="2017")
    assert result is None
    assert client._last_api_error is not None
    assert "SERP_TOP_SECRET_KEY_888" not in client._last_api_error


def test_pydantic_extra_forbid_and_repo_update_user_allowlist(sec_app_env) -> None:
    """Unknown JSON fields return 422 (extra='forbid'); Repository.update_user enforces column allowlist."""
    client, _tmp, _db = sec_app_env
    uid, _, hdrs = _make_user("mass_u")

    assert client.patch("/api/users/me", json={"full_name": "Legit", "role": "admin"}, headers=hdrs).status_code == 422
    assert (
        client.post(
            "/api/auth/login",
            json={"username": "mass_u", "password": "StrongPass123!", "is_admin": True},
        ).status_code
        == 422
    )

    s = session_mod.get_session()
    try:
        repo = Repository(s)
        assert repo.update_user(uid, quota_reset_at=datetime.now(UTC)) is not None
        with pytest.raises(ValueError, match="Disallowed user update field"):
            repo.update_user(uid, non_existent_hack_field="boom")
    finally:
        s.close()


def test_prod_health_redacts_version_container_id_and_stats(
    sec_app_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In production, GET /api/health redacts version and omits container_id & stats."""
    _client, _tmp, _db = sec_app_env
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    prod_app = create_app()
    with TestClient(prod_app) as prod_client:
        health = prod_client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["version"] == "redacted"
        assert body["grobid"]["container_id"] is None
        assert body["grobid"]["stats"] is None


def test_bibtex_and_ris_entry_caps_and_hybrid_ml_scorer_validation() -> None:
    """Reference parser caps BibTeX/RIS at 2000 entries; HybridMLScorer rejects NaN/Inf/bad shape."""
    huge_bib = "\n".join(f"@article{{k{i}, title={{Paper {i}}}, year={{2024}}}}" for i in range(2005))
    with pytest.raises(ValueError, match="2000"):
        parse_bib_or_ris_content(huge_bib, ext=".bib")

    huge_ris = "\n".join(f"TY  - JOUR\nTI  - Paper {i}\nER  - \n" for i in range(2005))
    with pytest.raises(ValueError, match="2000"):
        parse_bib_or_ris_content(huge_ris, ext=".ris")

    with pytest.raises(ValueError):
        HybridMLScorer.from_dict({"symbolic_blend_alpha": float("nan")})
    with pytest.raises(ValueError):
        HybridMLScorer.from_dict({"weights": [[1.0, 2.0]], "bias": [0.0]})


def test_extract_client_ip_cloud_lb_xff_precedence_and_untrusted_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TRUST_X_FORWARDED_FOR=true prefers rightmost XFF over spoofed X-Real-IP; untrusted public peer cannot spoof."""
    monkeypatch.setenv("TRUST_X_FORWARDED_FOR", "true")

    fake_req = MagicMock()
    fake_req.client = MagicMock(host="127.0.0.1")
    fake_req.headers = {
        "x-real-ip": "1.2.3.4",
        "x-forwarded-for": "9.9.9.9, 198.51.100.77",
    }
    assert auth_mod._extract_client_ip(fake_req) == "198.51.100.77"

    # Public internet peer (8.8.8.8 is globally routable) cannot spoof XFF or X-Real-IP
    fake_req.client = MagicMock(host="8.8.8.8")
    assert auth_mod._extract_client_ip(fake_req) == "8.8.8.8"


def test_sse_active_slot_limit_enforces_429(sec_app_env) -> None:
    """Exceeding MAX_SSE_STREAMS_PER_USER returns 429."""
    client, _tmp, _db = sec_app_env
    uid, _, hdrs = _make_user("sse_cap_u")
    eid, _ = _make_essay_with_verdict(uid)
    with essays_mod._sse_active_lock:
        essays_mod._sse_active_by_user[uid] = essays_mod.MAX_SSE_STREAMS_PER_USER
    assert client.get(f"/api/essays/{eid}/events", headers=hdrs).status_code == 429
