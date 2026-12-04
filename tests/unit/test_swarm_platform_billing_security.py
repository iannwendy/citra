"""Regression suite for Stage A backend platform, VNPay sandbox, teacher, security, API hygiene, and Nginx/Docker."""

from __future__ import annotations

import json
import re
import zipfile
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from integrity_checker.api.main import app, create_app
from integrity_checker.api.routes import auth as auth_routes
from integrity_checker.api.routes import users as users_routes
from integrity_checker.api.routes.auth import _create_token, _hash_password, resolve_rate_limit_key
from integrity_checker.api.routes.teacher import _extract_cited_year_for_recency
from integrity_checker.api.services.email_service import get_email_service
from integrity_checker.billing.vnpay import (
    VNPAY_DEFAULT_HASH_SECRET,
    VNPAY_SANDBOX_TEST_CARDS,
    VNPayService,
    get_vnpay_runtime_status,
    validate_vnpay_production_secret,
)
from integrity_checker.config import Settings
from integrity_checker.db.models import (
    ApiKey,
    AuditLog,
    AuthToken,
    BillingTransaction,
    CitationRecord,
    Class,
    ClassMembership,
    EssayRecord,
    PromoCode,
    PromoRedemption,
    User,
    VerdictRecord,
)
from integrity_checker.db.models import Session as SessionModel
from integrity_checker.db.repository import Repository
from integrity_checker.db.session import get_session

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def clean_platform_test_state() -> None:
    """Reset shared SQLite tables, email outbox, and in-memory rate limiters around each test."""
    email_svc = get_email_service()
    email_svc.clear_outbox()
    auth_routes._login_rate_limiter.clear_all()
    users_routes._sensitive_user_action_limiter.clear_all()
    users_routes._api_key_create_limiter.clear_all()

    session = get_session()
    try:
        session.query(PromoRedemption).delete()
        session.query(PromoCode).delete()
        session.query(BillingTransaction).delete()
        session.query(AuditLog).delete()
        session.query(VerdictRecord).delete()
        session.query(CitationRecord).delete()
        session.query(EssayRecord).delete()
        session.query(ClassMembership).delete()
        session.query(Class).delete()
        session.query(ApiKey).delete()
        session.query(AuthToken).delete()
        session.query(SessionModel).delete()
        session.query(User).delete()
        session.commit()
    finally:
        session.close()

    yield

    email_svc.clear_outbox()
    auth_routes._login_rate_limiter.clear_all()
    users_routes._sensitive_user_action_limiter.clear_all()
    users_routes._api_key_create_limiter.clear_all()


def _create_user_with_token(
    *,
    username: str,
    email: str | None = None,
    role: str = "user",
    institution: str | None = None,
    plan_tier: str = "basic",
) -> tuple[int, str]:
    session = get_session()
    try:
        repo = Repository(session)
        user = User(
            username=username,
            email=email or f"{username}@example.edu",
            password_hash=_hash_password("StrongPass123!"),
            role=role,
            institution=institution,
            plan_tier=plan_tier,
            email_verified=1,
            is_active=1,
        )
        session.add(user)
        session.flush()
        token, expires_at = _create_token(user)
        repo.create_session(user.id, token, expires_at)
        session.commit()
        return user.id, token
    finally:
        session.close()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# =====================================================================
# 1. Decision #1 — Public Demo Mode & Demo-Admin Destructive Guard
# =====================================================================


def test_public_demo_mode_exposed_cleanly_without_breaking_google_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = TestClient(app)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "demo-client.apps.googleusercontent.com")

    monkeypatch.setenv("DEMO_USERS_ENABLED", "true")
    cfg_on = client.get("/api/auth/config")
    assert cfg_on.status_code == 200
    assert cfg_on.json() == {
        "demo_mode": True,
        "google_enabled": True,
        "google_client_id": "demo-client.apps.googleusercontent.com",
    }
    assert client.get("/api/auth/demo-status").json() == {"demo_mode": True}
    health_on = client.get("/api/health")
    assert health_on.status_code == 200
    assert health_on.json()["demo_mode"] is True
    # Legacy /api/auth/google/config stays exact-schema compatible
    assert client.get("/api/auth/google/config").json() == {
        "enabled": True,
        "client_id": "demo-client.apps.googleusercontent.com",
    }

    monkeypatch.setenv("DEMO_USERS_ENABLED", "false")
    assert client.get("/api/auth/config").json()["demo_mode"] is False
    assert client.get("/api/auth/demo-status").json() == {"demo_mode": False}
    assert client.get("/api/health").json()["demo_mode"] is False


def test_demo_admin_blocked_on_destructive_endpoints_while_real_admin_allowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = TestClient(app)
    _, demo_admin_token = _create_user_with_token(
        username="admin",
        email="admin@example.com",
        role="admin",
    )
    _, real_admin_token = _create_user_with_token(
        username="real_admin",
        email="security@tdtu.edu.vn",
        role="admin",
    )

    mock_mgr = MagicMock()
    mock_mgr.stop.return_value = True

    monkeypatch.setenv("DEMO_USERS_ENABLED", "true")
    with patch("integrity_checker.api.routes.health.get_grobid_manager", return_value=mock_mgr):
        stop_demo = client.post("/api/health/grobid/stop", headers=_auth(demo_admin_token))
        assert stop_demo.status_code == 403
        assert stop_demo.json()["error_code"] == "DEMO_ACTION_RESTRICTED"
        mock_mgr.stop.assert_not_called()

        cache_demo = client.delete("/api/cache", headers=_auth(demo_admin_token))
        assert cache_demo.status_code == 403
        assert cache_demo.json()["error_code"] == "DEMO_ACTION_RESTRICTED"

        # Real non-demo admin is still allowed even when DEMO_USERS_ENABLED=true
        stop_real = client.post("/api/health/grobid/stop", headers=_auth(real_admin_token))
        assert stop_real.status_code == 200
        assert stop_real.json()["success"] is True

        cache_real = client.delete("/api/cache", headers=_auth(real_admin_token))
        assert cache_real.status_code == 200
        assert "deleted_count" in cache_real.json()

        # When DEMO_USERS_ENABLED=false, the guard is inactive
        monkeypatch.setenv("DEMO_USERS_ENABLED", "false")
        stop_off = client.post("/api/health/grobid/stop", headers=_auth(demo_admin_token))
        assert stop_off.status_code == 200
        cache_off = client.delete("/api/cache", headers=_auth(demo_admin_token))
        assert cache_off.status_code == 200


# =====================================================================
# 2. Decision #3 — VNPay Sandbox, Config Wiring & Billing Hygiene
# =====================================================================


def test_settings_and_compose_wire_vnpay_env_without_hardcoded_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VNPAY_TMN_CODE", "TDTUSBOX")
    monkeypatch.setenv("VNPAY_HASH_SECRET", "SuperStrongVNPaySandboxSecretKey2026XYZ")
    monkeypatch.setenv("VNPAY_PAYMENT_URL", "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html")
    monkeypatch.setenv("VNPAY_API_URL", "https://sandbox.vnpayment.vn/merchant_webapi/api/transaction")
    monkeypatch.setenv("VNPAY_RETURN_URL", "https://citra.io.vn/billing/vnpay-return")
    monkeypatch.setenv("VNPAY_USD_TO_VND_RATE", "25450")
    monkeypatch.setenv("VNPAY_EXTERNAL_REDIRECT", "true")

    s = Settings()
    assert s.vnpay.tmn_code == "TDTUSBOX"
    assert s.vnpay.hash_secret == "SuperStrongVNPaySandboxSecretKey2026XYZ"
    assert s.vnpay.payment_url == "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
    assert s.vnpay.api_url == "https://sandbox.vnpayment.vn/merchant_webapi/api/transaction"
    assert s.vnpay.return_url == "https://citra.io.vn/billing/vnpay-return"
    assert s.vnpay.usd_to_vnd_rate == 25450
    assert s.vnpay.external_redirect is True

    compose_text = (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    assert "DEMO_USERS_ENABLED=${DEMO_USERS_ENABLED:-true}" in compose_text
    for var_name in (
        "VNPAY_TMN_CODE",
        "VNPAY_HASH_SECRET",
        "VNPAY_PAYMENT_URL",
        "VNPAY_API_URL",
        "VNPAY_RETURN_URL",
        "VNPAY_USD_TO_VND_RATE",
        "VNPAY_EXTERNAL_REDIRECT",
        "ALLOW_VNPAY_SANDBOX_IN_PROD",
    ):
        assert f"{var_name}=${{{var_name}:-" in compose_text, f"Missing {var_name} env wiring"
    assert VNPAY_DEFAULT_HASH_SECRET not in compose_text


def test_vnpay_production_modes_disabled_sandbox_live_and_simulated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = TestClient(app)
    _, token = _create_user_with_token(username="billing_user", role="user")
    headers = _auth(token)

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("FRONTEND_URL", "https://citra.io.vn")

    with patch("integrity_checker.api.routes.billing.is_test_runtime", return_value=False):
        # Mode A: Disabled (no secret, no simulated sandbox opt-in) — fail-closed OWASP invariant
        monkeypatch.delenv("VNPAY_HASH_SECRET", raising=False)
        monkeypatch.setenv("DEMO_USERS_ENABLED", "true")
        monkeypatch.setenv("ALLOW_VNPAY_SANDBOX_IN_PROD", "false")
        monkeypatch.setenv("VNPAY_EXTERNAL_REDIRECT", "false")

        with pytest.raises(ValueError, match="VNPAY_HASH_SECRET"):
            validate_vnpay_production_secret("production")

        sess_disabled = client.post(
            "/api/billing/create-checkout-session",
            json={"plan_tier": "pro", "billing_cycle": "monthly"},
            headers=headers,
        )
        assert sess_disabled.status_code == 200, sess_disabled.text
        data_dis = sess_disabled.json()
        session_id = data_dis["session_id"]
        assert data_dis["vnpay_enabled"] is False
        assert data_dis["vnpay_mode"] == "disabled"

        get_dis = client.get(f"/api/billing/checkout-session/{session_id}", headers=headers)
        assert get_dis.status_code == 200
        dis_details = get_dis.json()
        assert dis_details["vnpay_enabled"] is False
        assert dis_details["vnpay_mode"] == "disabled"
        assert dis_details["supported_payment_methods"] == []
        assert dis_details["supported_card_brands"] == []
        assert dis_details["vnpay"]["enabled"] is False
        assert dis_details["vnpay"]["sandbox_test_cards"] == {}

        # Creating a VNPay URL fails closed with 503
        url_dis = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": session_id, "bank_code": "NCB"},
            headers=headers,
        )
        assert url_dis.status_code == 503
        # Simulator also blocked with 403
        sim_dis = client.post(
            "/api/billing/vnpay/sandbox-authorize",
            json={"session_id": session_id, "bank_code": "NCB", "payment_channel": "qr"},
            headers=headers,
        )
        assert sim_dis.status_code == 403

        # Mode A2: Strong secret in prod WITHOUT external_redirect AND WITHOUT ALLOW_VNPAY_SANDBOX_IN_PROD
        # Must report disabled (never advertise in-app flow that hits 403 on sandbox-authorize) and fail closed with 503
        monkeypatch.setenv("VNPAY_TMN_CODE", "MERCHTEST")
        monkeypatch.setenv("VNPAY_HASH_SECRET", "ProdStrongVNPaySandboxHmacSecret2026ABC")
        monkeypatch.setenv("VNPAY_PAYMENT_URL", "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html")
        monkeypatch.setenv("VNPAY_EXTERNAL_REDIRECT", "false")
        monkeypatch.setenv("ALLOW_VNPAY_SANDBOX_IN_PROD", "false")

        get_dis2 = client.get(f"/api/billing/checkout-session/{session_id}", headers=headers)
        assert get_dis2.status_code == 200
        dis2_data = get_dis2.json()
        assert dis2_data["vnpay_enabled"] is False
        assert dis2_data["vnpay_mode"] == "disabled"
        assert dis2_data["supported_payment_methods"] == []
        assert dis2_data["supported_card_brands"] == []
        assert (
            client.post(
                "/api/billing/vnpay/create-payment-url",
                json={"session_id": session_id, "bank_code": "NCB"},
                headers=headers,
            ).status_code
            == 503
        )

        # Mode A3: Strong secret in prod with VNPAY_EXTERNAL_REDIRECT unset defaults to external redirect (no 403 dead-end)
        monkeypatch.delenv("VNPAY_EXTERNAL_REDIRECT", raising=False)
        url_unset_ext = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": session_id, "bank_code": "NCB"},
            headers=headers,
        )
        assert url_unset_ext.status_code == 200
        assert url_unset_ext.json()["external_redirect"] is True
        assert url_unset_ext.json()["vnpay_mode"] == "sandbox"
        assert url_unset_ext.json()["sandbox_test_cards"] == {}

        # Mode B: Real VNPay Sandbox (strong secret + sandbox URL + external redirect)
        monkeypatch.setenv("VNPAY_TMN_CODE", "MERCHTEST")
        monkeypatch.setenv("VNPAY_HASH_SECRET", "ProdStrongVNPaySandboxHmacSecret2026ABC")
        monkeypatch.setenv("VNPAY_PAYMENT_URL", "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html")
        monkeypatch.setenv("VNPAY_EXTERNAL_REDIRECT", "true")

        get_sbox = client.get(f"/api/billing/checkout-session/{session_id}", headers=headers)
        assert get_sbox.status_code == 200
        sbox_data = get_sbox.json()
        assert sbox_data["vnpay_enabled"] is True
        assert sbox_data["vnpay_mode"] == "sandbox"
        assert sbox_data["supported_payment_methods"] == ["vnpay"]
        assert sbox_data["supported_card_brands"] == []
        assert sbox_data["vnpay"]["sandbox_test_cards"] == {}

        url_sbox = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": session_id, "bank_code": "NCB"},
            headers=headers,
        )
        assert url_sbox.status_code == 200
        assert url_sbox.json()["vnpay_enabled"] is True
        assert url_sbox.json()["vnpay_mode"] == "sandbox"
        assert url_sbox.json()["sandbox_test_cards"] == {}
        assert url_sbox.json()["payment_url"].startswith(
            "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?"
        )
        # Simulator stays blocked when VNPAY_EXTERNAL_REDIRECT=true
        sim_ext = client.post(
            "/api/billing/vnpay/sandbox-authorize",
            json={"session_id": session_id, "bank_code": "NCB", "payment_channel": "qr"},
            headers=headers,
        )
        assert sim_ext.status_code == 403

        # Mode C: Live VNPay (strong secret + non-sandbox URL + external redirect)
        monkeypatch.setenv("VNPAY_PAYMENT_URL", "https://pay.vnpay.vn/vpcpay.html")
        status_live = get_vnpay_runtime_status(is_prod_override=True)
        assert status_live["enabled"] is True
        assert status_live["mode"] == "live"

        # Mode D: Explicit Simulated Sandbox in Prod (DEMO_USERS_ENABLED=true + ALLOW_VNPAY_SANDBOX_IN_PROD=true + external_redirect=false)
        monkeypatch.delenv("VNPAY_HASH_SECRET", raising=False)
        monkeypatch.setenv("VNPAY_PAYMENT_URL", "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html")
        monkeypatch.setenv("VNPAY_EXTERNAL_REDIRECT", "false")
        monkeypatch.setenv("DEMO_USERS_ENABLED", "true")
        monkeypatch.setenv("ALLOW_VNPAY_SANDBOX_IN_PROD", "true")

        get_sim = client.get(f"/api/billing/checkout-session/{session_id}", headers=headers)
        assert get_sim.status_code == 200
        sim_meta = get_sim.json()
        assert sim_meta["vnpay_enabled"] is True
        assert sim_meta["vnpay_mode"] == "simulated_sandbox"
        assert sim_meta["vnpay"]["sandbox_test_cards"] == VNPAY_SANDBOX_TEST_CARDS

        url_sim = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": session_id, "bank_code": "NCB"},
            headers=headers,
        )
        assert url_sim.status_code == 200
        txn_ref = url_sim.json()["vnp_txn_ref"]

        # Forged callback signed with public default secret MUST be rejected even in simulated sandbox!
        forged = VNPayService(hash_secret=VNPAY_DEFAULT_HASH_SECRET).build_signed_return_params(
            vnp_txn_ref=txn_ref,
            amount_vnd=url_sim.json()["amount_vnd"],
            response_code="00",
        )
        forged_resp = client.post(
            "/api/billing/vnpay/verify-return",
            json={"session_id": session_id, "vnp_params": forged},
            headers=headers,
        )
        assert forged_resp.status_code == 400

        # Legitimate sandbox-authorize -> verify-return using ephemeral server secret succeeds!
        auth_sim = client.post(
            "/api/billing/vnpay/sandbox-authorize",
            json={"session_id": session_id, "bank_code": "VNPAYQR", "payment_channel": "qr"},
            headers=headers,
        )
        assert auth_sim.status_code == 200, auth_sim.text
        assert auth_sim.json()["status"] == "succeeded"
        signed_params = auth_sim.json()["vnp_params"]

        verify_ok = client.post(
            "/api/billing/vnpay/verify-return",
            json={"session_id": session_id, "vnp_params": signed_params},
            headers=headers,
        )
        assert verify_ok.status_code == 200
        assert verify_ok.json()["status"] == "succeeded"
        assert verify_ok.json()["user"]["plan_tier"] == "pro"


def test_vnpay_external_sandbox_return_and_ipn_preserve_sandbox_payment_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """External redirect to sandbox.vnpayment.vn records payment_mode='vnpay_sandbox' (not 'vnpay_live')."""
    client = TestClient(app)
    _, token = _create_user_with_token(username="sbox_ext_user", role="user")
    headers = _auth(token)

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("FRONTEND_URL", "https://citra.io.vn")
    monkeypatch.setenv("VNPAY_TMN_CODE", "MERCHSBOX")
    monkeypatch.setenv("VNPAY_HASH_SECRET", "ProdStrongVNPaySandboxHmacSecret2026XYZ")
    monkeypatch.setenv("VNPAY_PAYMENT_URL", "https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html")
    monkeypatch.setenv("VNPAY_EXTERNAL_REDIRECT", "true")
    monkeypatch.setenv("ALLOW_VNPAY_SANDBOX_IN_PROD", "false")

    with patch("integrity_checker.api.routes.billing.is_test_runtime", return_value=False):
        sess = client.post(
            "/api/billing/create-checkout-session",
            json={"plan_tier": "pro", "billing_cycle": "monthly"},
            headers=headers,
        )
        assert sess.status_code == 200, sess.text
        session_id = sess.json()["session_id"]

        url_res = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": session_id, "bank_code": "NCB"},
            headers=headers,
        )
        assert url_res.status_code == 200, url_res.text
        url_data = url_res.json()
        assert url_data["external_redirect"] is True
        assert url_data["vnpay_mode"] == "sandbox"

        sbox_svc = VNPayService(is_prod_runtime=True)
        signed_params = sbox_svc.build_signed_return_params(
            txn_ref=url_data["vnp_txn_ref"],
            amount_vnd=url_data["amount_vnd"],
            order_info=url_data["order_info"],
            response_code="00",
        )

        # Verify IPN webhook activates with payment_mode="vnpay_sandbox" and returns RspCode=00
        ipn_resp = client.get("/api/billing/vnpay/ipn", params=signed_params)
        assert ipn_resp.status_code == 200
        assert ipn_resp.json()["RspCode"] == "00"

        # Subsequent ReturnURL callback stays idempotent and keeps payment_mode="vnpay_sandbox"
        ret_resp = client.post(
            "/api/billing/vnpay/verify-return",
            json={"vnp_params": signed_params, "session_id": session_id},
            headers=headers,
        )
        assert ret_resp.status_code == 200, ret_resp.text
        assert ret_resp.json()["transaction"]["payment_mode"] == "vnpay_sandbox"


def test_billing_api_bounds_empty_vnp_params_and_sanitized_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = TestClient(app)
    _, admin_token = _create_user_with_token(username="bill_admin", role="admin")
    _, user_token = _create_user_with_token(username="bill_student", role="user")

    # [API-09] verify-return requires non-empty vnp_params
    assert (
        client.post(
            "/api/billing/vnpay/verify-return",
            json={},
            headers=_auth(user_token),
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/billing/vnpay/verify-return",
            json={"vnp_params": {}},
            headers=_auth(user_token),
        ).status_code
        == 422
    )

    # [API-01] promo_id int32 bounds & offset upper bound
    assert (
        client.patch(
            "/api/billing/admin/promos/0",
            json={"is_active": False},
            headers=_auth(admin_token),
        ).status_code
        == 422
    )
    assert (
        client.delete(
            "/api/billing/admin/promos/9999999999999",
            headers=_auth(admin_token),
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/billing/admin/promos?offset=100001",
            headers=_auth(admin_token),
        ).status_code
        == 422
    )

    # [SEC-10] Untrusted return_url must not echo raw attacker URL/origin in detail
    monkeypatch.setenv("FRONTEND_URL", "https://citra.io.vn")
    sess = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly"},
        headers=_auth(user_token),
    )
    session_id = sess.json()["session_id"]
    bad_ret = client.post(
        "/api/billing/vnpay/create-payment-url",
        json={
            "session_id": session_id,
            "bank_code": "NCB",
            "return_url": "https://evil-phish.example/steal",
        },
        headers=_auth(user_token),
    )
    assert bad_ret.status_code == 400
    assert "evil-phish.example" not in bad_ret.json()["detail"]


# =====================================================================
# 3. Teacher Analytics, Exports, Pagination & Class RBAC
# =====================================================================


def test_teacher_analytics_no_double_count_and_accurate_5yr_recency() -> None:
    client = TestClient(app)
    current_year = datetime.now(UTC).year

    # Direct unit test of _extract_cited_year_for_recency helper
    assert (
        _extract_cited_year_for_recency(
            SimpleNamespace(citation_raw="Old citation pp. 1995-2025"),
            {"cited_year": current_year - 4},
            current_year,
        )
        == current_year - 4
    )
    assert (
        _extract_cited_year_for_recency(
            SimpleNamespace(
                citation_raw="Smith (2018). Title. In Proc. pp. 1998-2025, arXiv:2024.12345, https://example.com/2025/paper"
            ),
            {},
            current_year,
        )
        == 2018
    )
    assert (
        _extract_cited_year_for_recency(
            SimpleNamespace(
                citation_raw="No valid year pp. 2020-2025 doi:10.1000/2024.55 arXiv:2025.0001"
            ),
            {},
            current_year,
        )
        is None
    )

    teacher_id, teacher_token = _create_user_with_token(username="prof_ana", role="teacher")
    student_id, _ = _create_user_with_token(username="stu_ana", role="user")

    session = get_session()
    try:
        repo = Repository(session)
        cls = repo.create_class(name="Research Methods", teacher_id=teacher_id)
        repo.add_student_to_class(cls.id, student_id)
        essay = EssayRecord(
            filename="cohort_test.pdf",
            user_id=student_id,
            class_id=cls.id,
            job_status="completed",
            cis_json=json.dumps({"score": 82.0, "grade": "Good"}),
        )
        session.add(essay)
        session.flush()

        # 1) verified with structured recent year (current_year - 4 => boundary INCLUSIVE recent)
        v1 = VerdictRecord(
            essay_id=essay.id,
            citation_raw="Author A. Recent paper pp. 1990-1999",
            label="verified",
            confidence=0.95,
            features=json.dumps({"cited_year": current_year - 4}),
            triggered_rules=json.dumps([]),
        )
        # 2) incomplete_metadata (metadata_error + R-INCOMPLETE-METADATA) with year = current_year - 5 (NOT recent)
        v2 = VerdictRecord(
            essay_id=essay.id,
            citation_raw=f"Author B ({current_year - 5}). Missing venue pp. 2021-2025 arXiv:2024.99999",
            label="metadata_error",
            confidence=0.6,
            features=json.dumps({}),
            triggered_rules=json.dumps(["R-INCOMPLETE-METADATA"]),
        )
        # 3) genuine metadata_error (NO R-INCOMPLETE-METADATA) with current_year
        v3 = VerdictRecord(
            essay_id=essay.id,
            citation_raw=f"Author C ({current_year}). Wrong journal title",
            label="metadata_error",
            confidence=0.5,
            features=json.dumps({"cited_year": current_year}),
            triggered_rules=json.dumps(["R-VENUE-MISMATCH"]),
        )
        session.add_all([v1, v2, v3])
        session.commit()
        class_id = cls.id
    finally:
        session.close()

    resp = client.get(f"/api/teacher/classes/{class_id}/analytics", headers=_auth(teacher_token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    vb = body["verdict_breakdown"]

    # [TEACHER-03] Disjoint buckets: incomplete_metadata is NOT also counted in metadata_error
    assert vb["verified"] == 1
    assert vb["incomplete_metadata"] == 1
    assert vb["metadata_error"] == 1
    assert sum(vb.values()) == 3

    # Exact 5-year window (>= current_year - 4): v1 (current_year-4) + v3 (current_year) = 2 of 3 (66.7%)
    assert body["recency_5yr_ratio"] == pytest.approx(66.7, abs=0.1)


def test_teacher_exports_utf8_bom_and_compliance_disclaimers() -> None:
    client = TestClient(app)
    teacher_id, teacher_token = _create_user_with_token(
        username="prof_exp", role="teacher", plan_tier="ultra"
    )
    student_id, _ = _create_user_with_token(username="stu_exp", role="user")

    session = get_session()
    try:
        repo = Repository(session)
        cls = repo.create_class(name="Ethics Seminar", teacher_id=teacher_id)
        repo.add_student_to_class(cls.id, student_id)
        essay = EssayRecord(
            filename="ethics.pdf",
            user_id=student_id,
            class_id=cls.id,
            job_status="completed",
            cis_json=json.dumps({"score": 90.0, "grade": "Excellent"}),
        )
        session.add(essay)
        session.flush()
        session.add(
            VerdictRecord(
                essay_id=essay.id,
                citation_raw="Doe (2023). Ethics.",
                label="verified",
                confidence=0.98,
            )
        )
        session.commit()
        class_id = cls.id
        essay_id = essay.id
    finally:
        session.close()

    # [EXPORT-04] Class CSV has UTF-8 BOM + charset=utf-8
    csv_resp = client.get(f"/api/teacher/classes/{class_id}/export.csv", headers=_auth(teacher_token))
    assert csv_resp.status_code == 200
    assert "charset=utf-8" in csv_resp.headers["content-type"].lower()
    assert csv_resp.content.startswith(b"\xef\xbb\xbf")

    # [EXPORT-01] Class ZIP includes bilingual README_COMPLIANCE.txt and cis.disclaimer in summary JSON
    zip_resp = client.get(f"/api/teacher/classes/{class_id}/export.zip", headers=_auth(teacher_token))
    assert zip_resp.status_code == 200
    with zipfile.ZipFile(BytesIO(zip_resp.content), "r") as zf:
        names = set(zf.namelist())
        assert "README_COMPLIANCE.txt" in names
        readme = zf.read("README_COMPLIANCE.txt").decode("utf-8")
        assert "decision-support" in readme.lower()
        assert "hỗ trợ quyết định" in readme.lower() or "giảng viên" in readme.lower()

        summary_path = f"essays/{essay_id}_summary.json"
        assert summary_path in names
        summary = json.loads(zf.read(summary_path).decode("utf-8"))
        assert summary.get("disclaimer")
        assert summary["cis"].get("disclaimer")


def test_teacher_class_rbac_join_code_institution_and_leave_404() -> None:
    client = TestClient(app)
    teacher_id, teacher_token = _create_user_with_token(
        username="prof_tdtu",
        role="teacher",
        institution="Ton Duc Thang University",
        plan_tier="ultra",
    )
    _, same_inst_token = _create_user_with_token(
        username="stu_tdtu",
        role="user",
        institution="ton duc thang university",
    )
    _, other_inst_token = _create_user_with_token(
        username="stu_other",
        role="user",
        institution="Other University",
    )
    _, blank_inst_token = _create_user_with_token(
        username="stu_blank",
        role="user",
        institution=None,
    )

    cls_resp = client.post(
        "/api/teacher/classes",
        json={"name": "NLP Capstone", "description": "Semester 2026-1"},
        headers=_auth(teacher_token),
    )
    assert cls_resp.status_code == 201, cls_resp.text
    class_id = cls_resp.json()["id"]
    join_code = cls_resp.json()["join_code"]
    assert join_code

    # [RBAC-02] Cross-institution join rejected with 403
    bad_join = client.post(
        "/api/teacher/classes/join",
        json={"join_code": join_code},
        headers=_auth(other_inst_token),
    )
    assert bad_join.status_code == 403

    # Matching institution (case-insensitive) succeeds and hides join_code in response
    ok_join = client.post(
        "/api/teacher/classes/join",
        json={"join_code": join_code},
        headers=_auth(same_inst_token),
    )
    assert ok_join.status_code == 200
    assert ok_join.json()["join_code"] is None

    # Student without institution set is still permitted to join
    blank_join = client.post(
        "/api/teacher/classes/join",
        json={"join_code": join_code},
        headers=_auth(blank_inst_token),
    )
    assert blank_join.status_code == 200

    # [RBAC-02] enrolled-classes sets join_code=None for students, retains for teacher/admin
    enrolled = client.get("/api/teacher/enrolled-classes", headers=_auth(same_inst_token))
    assert enrolled.status_code == 200
    assert len(enrolled.json()) == 1
    assert enrolled.json()[0]["join_code"] is None

    # [RBAC-03] leave_class returns identical 404 detail for non-existent vs non-enrolled class
    leave_missing = client.delete("/api/teacher/classes/999999/leave", headers=_auth(other_inst_token))
    leave_not_enrolled = client.delete(
        f"/api/teacher/classes/{class_id}/leave",
        headers=_auth(other_inst_token),
    )
    assert leave_missing.status_code == 404
    assert leave_not_enrolled.status_code == 404
    assert leave_missing.json()["detail"] == leave_not_enrolled.json()["detail"]


def test_teacher_pending_reviews_status_pagination_and_bounds() -> None:
    client = TestClient(app)
    teacher_id, teacher_token = _create_user_with_token(username="prof_rev", role="teacher")
    student_id, _ = _create_user_with_token(username="stu_rev", role="user")

    session = get_session()
    try:
        repo = Repository(session)
        cls = repo.create_class(name="Review Class", teacher_id=teacher_id)
        repo.add_student_to_class(cls.id, student_id)
        essay = EssayRecord(filename="rev.pdf", user_id=student_id, class_id=cls.id, job_status="completed")
        session.add(essay)
        session.flush()
        now = datetime.now(UTC)
        v_pending = VerdictRecord(
            essay_id=essay.id,
            citation_raw="Pending Ref 1",
            label="suspected_hallucination",
            confidence=0.2,
            is_overridden=0,
            validated_at=now - timedelta(minutes=2),
        )
        override_ts = "2026-12-03T05:10:00+00:00"
        v_resolved = VerdictRecord(
            essay_id=essay.id,
            citation_raw="Resolved Ref 2",
            label="verified",
            confidence=0.9,
            is_overridden=1,
            override_note="Verified from library print copy",
            overridden_by="prof_rev",
            features=json.dumps({"overridden_at": override_ts}),
            validated_at=now - timedelta(minutes=1),
        )
        v_resolved_fallback = VerdictRecord(
            essay_id=essay.id,
            citation_raw="Resolved Ref 3 (no features timestamp)",
            label="verified",
            confidence=0.88,
            is_overridden=1,
            override_note="Confirmed via proceedings index",
            overridden_by="prof_rev",
            features=json.dumps({}),
            validated_at=now - timedelta(seconds=30),
        )
        session.add_all([v_pending, v_resolved, v_resolved_fallback])
        session.commit()
        class_id = cls.id
    finally:
        session.close()

    # [TEACHER-04] status=pending|resolved|all + pagination
    r_pend = client.get(
        f"/api/teacher/classes/{class_id}/pending-reviews?status=pending",
        headers=_auth(teacher_token),
    )
    assert r_pend.status_code == 200
    assert len(r_pend.json()) == 1
    assert r_pend.json()[0]["is_overridden"] is False
    assert r_pend.json()[0]["overridden_at"] is None

    r_res = client.get(
        f"/api/teacher/classes/{class_id}/pending-reviews?status=resolved",
        headers=_auth(teacher_token),
    )
    assert r_res.status_code == 200
    resolved_rows = r_res.json()
    assert len(resolved_rows) == 2
    by_raw = {row["citation_raw"]: row for row in resolved_rows}
    assert by_raw["Resolved Ref 2"]["is_overridden"] is True
    assert by_raw["Resolved Ref 2"]["override_note"] == "Verified from library print copy"
    assert by_raw["Resolved Ref 2"]["overridden_at"] == override_ts
    assert by_raw["Resolved Ref 3 (no features timestamp)"]["overridden_at"] is not None

    r_all = client.get(
        f"/api/teacher/classes/{class_id}/pending-reviews?status=all&offset=0&limit=2",
        headers=_auth(teacher_token),
    )
    assert r_all.status_code == 200
    assert len(r_all.json()) == 2

    # Invalid status, limit, offset, and int32 class_id bounds -> 422
    assert (
        client.get(
            f"/api/teacher/classes/{class_id}/pending-reviews?status=bogus",
            headers=_auth(teacher_token),
        ).status_code
        == 422
    )
    assert (
        client.get(
            f"/api/teacher/classes/{class_id}/pending-reviews?limit=501",
            headers=_auth(teacher_token),
        ).status_code
        == 422
    )
    assert (
        client.get("/api/teacher/students?limit=0", headers=_auth(teacher_token)).status_code == 422
    )
    assert (
        client.get("/api/teacher/students?limit=501", headers=_auth(teacher_token)).status_code == 422
    )
    assert (
        client.get(
            "/api/teacher/classes/9999999999999/analytics",
            headers=_auth(teacher_token),
        ).status_code
        == 422
    )


# =====================================================================
# 4. Platform API Hygiene, Security Middleware, System Queue & Nginx
# =====================================================================


def test_global_json_error_handlers_and_security_headers() -> None:
    isolated_app = create_app()

    @isolated_app.get("/api/_test_boom")
    def _boom() -> dict[str, str]:
        raise RuntimeError("sensitive_db_password_leak_should_never_surface")

    @isolated_app.get("/api/_test_sse")
    def _sse() -> PlainTextResponse:
        return PlainTextResponse(
            "data: ok\n\n",
            headers={"Cache-Control": "no-cache, no-transform"},
        )

    client = TestClient(isolated_app, raise_server_exceptions=False)

    # Unhandled 500 -> JSON envelope, never text/plain or raw exception message
    boom = client.get("/api/_test_boom")
    assert boom.status_code == 500
    assert boom.headers["content-type"].startswith("application/json")
    boom_json = boom.json()
    assert boom_json["error_code"] == "INTERNAL_SERVER_ERROR"
    assert "sensitive_db_password_leak" not in boom.text
    assert boom_json.get("request_id")
    assert boom.headers.get("x-request-id") == boom_json["request_id"]
    assert boom.headers.get("cache-control") == "no-store"

    # RequestValidationError (422) -> strips raw "input" payloads ([SEC-10]/[API-01])
    secret_payload = "SUPER_SECRET_RAW_INPUT_DO_NOT_ECHO"
    val_resp = client.post(
        "/api/auth/register",
        json={
            "username": "u",
            "email": "not-an-email",
            "password": secret_payload,
            "privacy_consent": "not-a-boolean",
        },
    )
    assert val_resp.status_code == 422
    val_json = val_resp.json()
    assert val_json["error_code"] == "VALIDATION_ERROR"
    assert secret_payload not in val_resp.text
    assert all("input" not in err for err in val_json["detail"])

    # Security headers: Cache-Control: no-store + COOP on /api/*, without clobbering SSE header
    h_resp = client.get("/api/health")
    assert h_resp.status_code == 200
    assert h_resp.headers.get("cache-control") == "no-store"
    assert h_resp.headers.get("cross-origin-opener-policy") == "same-origin-allow-popups"

    sse_resp = client.get("/api/_test_sse")
    assert sse_resp.status_code == 200
    assert sse_resp.headers.get("cache-control") == "no-cache, no-transform"

    # [API-10] HEAD /api/health returns 200 with empty body
    head_resp = client.head("/api/health")
    assert head_resp.status_code == 200
    assert head_resp.content == b""


def test_system_health_reports_active_and_queued_jobs() -> None:
    client = TestClient(app)
    admin_id, admin_token = _create_user_with_token(username="sys_admin", role="admin")

    session = get_session()
    try:
        session.add_all(
            [
                EssayRecord(filename="q1.pdf", user_id=admin_id, job_status="queued"),
                EssayRecord(filename="q2.pdf", user_id=admin_id, job_status="queued"),
                EssayRecord(filename="p1.pdf", user_id=admin_id, job_status="processing"),
                EssayRecord(filename="d1.pdf", user_id=admin_id, job_status="completed"),
            ]
        )
        session.commit()
    finally:
        session.close()

    resp = client.get("/api/system/health", headers=_auth(admin_token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["active_jobs"] == 1
    assert body["queued_jobs"] == 2


def test_users_audit_export_bounds_sanitized_avatar_and_rate_limits() -> None:
    client = TestClient(app)
    _, admin_token = _create_user_with_token(username="u_admin", role="admin")
    _, user_token = _create_user_with_token(username="u_normal", email="u_normal@tdtu.edu.vn", role="user")

    # [API-01] Int32 path bounds & offset upper bounds across users, audit, export
    assert client.put("/api/users/0", json={"full_name": "X"}, headers=_auth(admin_token)).status_code == 422
    assert client.delete("/api/users/9999999999999", headers=_auth(admin_token)).status_code == 422
    assert client.delete("/api/users/me/api-keys/9999999999999", headers=_auth(user_token)).status_code == 422
    assert client.get("/api/users?offset=100001", headers=_auth(admin_token)).status_code == 422
    assert client.get("/api/audit/log?offset=100001", headers=_auth(admin_token)).status_code == 422
    assert client.get("/api/audit/security-events?offset=100001", headers=_auth(admin_token)).status_code == 422
    assert client.get("/api/export/report?offset=100001", headers=_auth(admin_token)).status_code == 422

    # [SEC-10] Sanitized ValueError in avatar upload (no internal path/secret reflection)
    mock_avatar = MagicMock()
    mock_avatar.validate.side_effect = ValueError("internal_pillow_decoder_path:/srv/secret/file.png")
    with patch("integrity_checker.api.routes.users.get_avatar_service", return_value=mock_avatar):
        av_resp = client.post(
            "/api/users/me/avatar",
            files={"file": ("avatar.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
            headers=_auth(user_token),
        )
        assert av_resp.status_code == 400
        assert "/srv/secret" not in av_resp.json()["detail"]

    # [SEC-05]/[Blind Spot #8] Per-user rate limit on password-setup-email
    limiter = users_routes._sensitive_user_action_limiter
    prev_enforce = limiter.enforce_in_tests
    limiter.enforce_in_tests = True
    try:
        statuses = [
            client.post(
                "/api/users/me/password-setup-email",
                json={"lang": "en"},
                headers=_auth(user_token),
            ).status_code
            for _ in range(limiter.max_attempts + 1)
        ]
        assert statuses[:-1] == [200] * limiter.max_attempts
        assert statuses[-1] == 429
    finally:
        limiter.enforce_in_tests = prev_enforce
        limiter.clear_all()


def test_resolve_rate_limit_key_isolates_campus_nat_users() -> None:
    u1_id, u1_token = _create_user_with_token(username="nat_stu_1", role="user")
    u2_id, u2_token = _create_user_with_token(username="nat_stu_2", role="user")

    shared_req_1 = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"x-real-ip": "203.113.152.10", "authorization": f"Bearer {u1_token}"},
    )
    shared_req_2 = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"x-real-ip": "203.113.152.10", "authorization": f"Bearer {u2_token}"},
    )
    anon_req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"x-real-ip": "203.113.152.10"},
    )

    key_1 = resolve_rate_limit_key("api", shared_req_1)  # type: ignore[arg-type]
    key_2 = resolve_rate_limit_key("api", shared_req_2)  # type: ignore[arg-type]
    key_anon = resolve_rate_limit_key("api", anon_req)  # type: ignore[arg-type]

    assert key_1 == f"api:user:{u1_id}"
    assert key_2 == f"api:user:{u2_id}"
    assert key_1 != key_2
    assert key_anon == "api:ip:203.113.152.10"


def test_nginx_prod_conf_hardening_json_errors_gzip_coop_and_campus_nat() -> None:
    conf = (REPO_ROOT / "web" / "nginx.prod.conf").read_text(encoding="utf-8")

    # Balanced braces sanity check
    assert conf.count("{") == conf.count("}")

    # [PERF-07] font/woff2 must NOT be in gzip_types (already Brotli-compressed)
    gzip_match = re.search(r"gzip_types\s+([^;]+);", conf)
    assert gzip_match is not None
    assert "woff2" not in gzip_match.group(1)

    # [SEC-06] COOP allows Google OAuth popups
    assert 'Cross-Origin-Opener-Policy "same-origin-allow-popups"' in conf

    # [SEC-05]/[Blind Spot #8] password-setup-email covered by auth rate-limit regex
    assert "password-setup-email" in conf

    # [Blind Spot #1] Campus NAT token-keyed user rate limit zone
    assert "citra_api_user_limit" in conf

    # [API-04]/[DASH-03] JSON error locations for 404/413/414/429/502/503/504
    for code in (404, 413, 414, 429, 502, 503, 504):
        loc_match = re.search(
            rf"location\s+@api_error_{code}\s*\{{([^}}]+)\}}",
            conf,
            flags=re.DOTALL,
        )
        assert loc_match is not None, f"Missing @api_error_{code} location"
        block = loc_match.group(1)
        assert "default_type application/json;" in block
        assert f"return {code} " in block
        if code == 429:
            assert "Retry-After" in block
