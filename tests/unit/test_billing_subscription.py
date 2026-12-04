"""Unit & Integration tests for Premium Subscription Tiers, Quotas & Stripe Demo Billing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from io import BytesIO
from unittest.mock import patch

import fitz
import pytest
from fastapi.testclient import TestClient

from integrity_checker.api.main import app
from integrity_checker.db.models import (
    AuditLog,
    BillingTransaction,
    CitationRecord,
    ClassMembership,
    EssayRecord,
    PromoCode,
    PromoRedemption,
    User,
    VerdictRecord,
)
from integrity_checker.db.models import (
    Class as ClassModel,
)
from integrity_checker.db.models import (
    Session as SessionModel,
)
from integrity_checker.db.repository import Repository
from integrity_checker.db.session import get_session


def _make_pdf_bytes(num_pages: int = 1) -> bytes:
    """Create a valid in-memory PDF with the specified number of pages using PyMuPDF."""
    doc = fitz.open()
    for i in range(num_pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"CITRA Test Manuscript Page {i + 1}\nVaswani et al. (2017)")
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture(autouse=True)
def clean_db():
    """Ensure clean database state before each test."""
    session = get_session()
    session.query(PromoRedemption).delete()
    session.query(PromoCode).delete()
    session.query(BillingTransaction).delete()
    session.query(AuditLog).delete()
    session.query(VerdictRecord).delete()
    session.query(CitationRecord).delete()
    session.query(EssayRecord).delete()
    session.query(ClassMembership).delete()
    session.query(ClassModel).delete()
    session.query(SessionModel).delete()
    session.query(User).delete()
    session.commit()
    session.close()


def _login_user(client: TestClient, username: str = "user", password: str = "user123") -> tuple[str, dict]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return data["token"], data["user"]


def test_public_billing_plans_catalog() -> None:
    """GET /api/billing/plans returns Basic ($0), Pro ($20/mo, $192/yr), Ultra ($200/mo, $1920/yr)."""
    client = TestClient(app)
    resp = client.get("/api/billing/plans")
    assert resp.status_code == 200
    data = resp.json()
    plans = {p["tier"]: p for p in data["plans"]}
    assert list(plans.keys()) == ["basic", "pro", "ultra"]

    # Basic
    assert plans["basic"]["monthly_price_usd"] == 0
    assert plans["basic"]["max_uploads_per_month"] == 3
    assert plans["basic"]["max_file_size_mb"] == 5
    assert plans["basic"]["max_pages_per_pdf"] == 15
    assert plans["basic"]["allowed_export_formats"] == ["json"]

    # Pro ($20/mo, $16/mo annual = $192/yr, save $48 / 20%)
    assert plans["pro"]["monthly_price_usd"] == 20
    assert plans["pro"]["annual_price_usd"] == 192
    assert plans["pro"]["annual_monthly_equiv_usd"] == 16
    assert plans["pro"]["annual_savings_usd"] == 48
    assert plans["pro"]["annual_discount_pct"] == 20
    assert plans["pro"]["highlighted"] is True
    assert plans["pro"]["max_uploads_per_month"] == 50
    assert plans["pro"]["max_file_size_mb"] == 25
    assert plans["pro"]["max_pages_per_pdf"] == 100
    assert set(plans["pro"]["allowed_export_formats"]) == {"json", "csv", "pdf", "docx"}

    # Ultra ($200/mo, $160/mo annual = $1920/yr, save $480 / 20%)
    assert plans["ultra"]["monthly_price_usd"] == 200
    assert plans["ultra"]["annual_price_usd"] == 1920
    assert plans["ultra"]["annual_monthly_equiv_usd"] == 160
    assert plans["ultra"]["annual_savings_usd"] == 480
    assert plans["ultra"]["max_uploads_per_month"] == 1000
    assert plans["ultra"]["max_file_size_mb"] == 100
    assert plans["ultra"]["max_pages_per_pdf"] == 500


def test_default_user_starts_on_basic_plan() -> None:
    """Standard student ('user') logs in with plan_tier='basic' and 3 monthly uploads quota."""
    client = TestClient(app)
    token, user_data = _login_user(client, "user", "user123")
    assert user_data["plan_tier"] == "basic"
    assert user_data["quota"]["monthly_uploads_used"] == 0
    assert user_data["quota"]["monthly_uploads_limit"] == 3
    assert user_data["quota"]["max_file_size_mb"] == 5
    assert user_data["quota"]["max_pages_per_pdf"] == 15
    assert user_data["quota"]["allow_deep_inspector"] is False

    me_resp = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["plan_tier"] == "basic"


def test_basic_user_monthly_upload_quota_enforcement() -> None:
    """Basic user can upload 3 PDFs/month; the 4th upload is blocked with HTTP 402."""
    client = TestClient(app)
    token, _ = _login_user(client, "user", "user123")
    pdf_bytes = _make_pdf_bytes(num_pages=2)

    with patch("integrity_checker.api.routes.essays._run_pipeline_task"):
        for i in range(3):
            resp = client.post(
                "/api/essays",
                files={"file": (f"draft_{i + 1}.pdf", BytesIO(pdf_bytes), "application/pdf")},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200, f"Upload {i + 1} failed: {resp.text}"

        # 4th upload must be rejected with 402 Payment Required
        resp_4th = client.post(
            "/api/essays",
            files={"file": ("draft_4.pdf", BytesIO(pdf_bytes), "application/pdf")},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp_4th.status_code == 402
        assert "3/3" in resp_4th.json()["detail"]


def test_basic_user_file_size_and_page_limit_enforcement() -> None:
    """Basic user is limited to 5 MB and 15 pages per PDF."""
    client = TestClient(app)
    token, _ = _login_user(client, "user", "user123")

    # 1. 18-page PDF exceeds Basic 15-page limit -> HTTP 402
    pdf_18_pages = _make_pdf_bytes(num_pages=18)
    with patch("integrity_checker.api.routes.essays._run_pipeline_task"):
        resp_pages = client.post(
            "/api/essays",
            files={"file": ("long_thesis.pdf", BytesIO(pdf_18_pages), "application/pdf")},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp_pages.status_code == 402
        assert "18 pages" in resp_pages.json()["detail"]
        assert "15 pages" in resp_pages.json()["detail"]

        # 2. >5 MB file exceeds Basic 5 MB limit -> HTTP 413
        oversized_6mb = b"%PDF-1.4\n" + (b"0" * (6 * 1024 * 1024))
        resp_size = client.post(
            "/api/essays",
            files={"file": ("huge_6mb.pdf", BytesIO(oversized_6mb), "application/pdf")},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp_size.status_code == 413
        assert "5MB" in resp_size.json()["detail"]


def test_basic_user_export_format_gating() -> None:
    """Basic user can view JSON report (for web UI) but cannot export PDF, DOCX, or CSV."""
    client = TestClient(app)
    token, user_data = _login_user(client, "user", "user123")

    session = get_session()
    repo = Repository(session)
    essay = repo.create_essay_with_user("student_essay.pdf", 3, user_id=user_data["id"])
    session.add(
        VerdictRecord(
            essay_id=essay.id,
            citation_raw="Vaswani et al. (2017)",
            label="verified",
            confidence=0.95,
            reasoning="Confirmed in Crossref",
            triggered_rules="[]",
            mismatched_fields="[]",
            features="{}",
            mapping_status="matched",
            mapping_confidence=1.0,
        )
    )
    session.commit()
    essay_id = essay.id
    session.close()

    # JSON is allowed for web report rendering
    json_resp = client.get(
        f"/api/essays/{essay_id}/report?format=json",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert json_resp.status_code == 200

    # PDF, DOCX, CSV are locked for Basic users -> 402
    for fmt in ("pdf", "docx", "csv"):
        locked_resp = client.get(
            f"/api/essays/{essay_id}/report?format={fmt}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert locked_resp.status_code == 402
        assert fmt.upper() in locked_resp.json()["detail"]


def test_stripe_demo_checkout_upgrade_to_pro_and_ultra() -> None:
    """End-to-end Stripe Demo flow: Basic user Exhausts Quota -> Upgrades to Pro Annual -> Unlocks 50 uploads & Exports."""
    client = TestClient(app)
    token, user_data = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    # Exhaust 3 free uploads
    session = get_session()
    db_user = session.get(User, user_data["id"])
    assert db_user is not None
    db_user.monthly_uploads_used = 3
    db_user.quota_reset_at = datetime.now(UTC) + timedelta(days=20)
    essay = Repository(session).create_essay_with_user("essay.pdf", 5, user_id=db_user.id)
    essay_id = essay.id
    session.commit()
    session.close()

    # Step 1: Create Stripe Demo Checkout Session for Pro Annual ($192/yr)
    create_resp = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "annual", "force_demo": True},
        headers=headers,
    )
    assert create_resp.status_code == 200
    checkout_data = create_resp.json()
    session_id = checkout_data["session_id"]
    assert session_id.startswith("cs_test_demo_")
    assert checkout_data["amount_usd"] == 192.0
    assert checkout_data["plan_tier"] == "pro"
    assert checkout_data["billing_cycle"] == "annual"

    # Step 2: Fetch Checkout Session Details (as rendered by StripeDemoCheckoutPage)
    details_resp = client.get(f"/api/billing/checkout-session/{session_id}", headers=headers)
    assert details_resp.status_code == 200
    details = details_resp.json()
    assert details["status"] == "pending"
    assert details["monthly_equivalent_usd"] == 16
    assert details["annual_savings_usd"] == 48

    # Step 3: Complete payment via verify-session with Visa 4242
    verify_resp = client.post(
        "/api/billing/verify-session",
        json={"session_id": session_id, "card_last4": "4242", "card_brand": "visa"},
        headers=headers,
    )
    assert verify_resp.status_code == 200
    verified = verify_resp.json()
    assert verified["status"] == "succeeded"
    assert verified["subscription"]["plan_tier"] == "pro"
    assert verified["subscription"]["billing_cycle"] == "annual"
    assert verified["subscription"]["quota"]["monthly_uploads_limit"] == 50
    assert verified["subscription"]["quota"]["allow_deep_inspector"] is True
    assert verified["transaction"]["card_last4"] == "4242"

    # Both /api/auth/me and /api/users/me return the updated subscription & quota on page reload
    for me_endpoint in ("/api/auth/me", "/api/users/me"):
        me_resp = client.get(me_endpoint, headers=headers)
        assert me_resp.status_code == 200
        me_json = me_resp.json()
        assert me_json["plan_tier"] == "pro"
        assert me_json["billing_cycle"] == "annual"
        assert me_json["quota"]["monthly_uploads_limit"] == 50
        assert me_json["quota"]["allow_deep_inspector"] is True

    # Step 4: Verify user can now upload a 20-page PDF (4th upload of the month) AND export PDF/DOCX/CSV
    pdf_20_pages = _make_pdf_bytes(num_pages=20)
    with patch("integrity_checker.api.routes.essays._run_pipeline_task"):
        upload_resp = client.post(
            "/api/essays",
            files={"file": ("pro_thesis.pdf", BytesIO(pdf_20_pages), "application/pdf")},
            headers=headers,
        )
        assert upload_resp.status_code == 200

    for fmt in ("pdf", "docx", "csv"):
        export_resp = client.get(f"/api/essays/{essay_id}/report?format={fmt}", headers=headers)
        assert export_resp.status_code == 200

    # Step 5: Upgrade to Ultra Monthly ($200/mo)
    ultra_checkout = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "ultra", "billing_cycle": "monthly", "force_demo": True},
        headers=headers,
    ).json()
    assert ultra_checkout["amount_usd"] == 200.0
    ultra_verify = client.post(
        "/api/billing/verify-session",
        json={"session_id": ultra_checkout["session_id"], "card_last4": "5555", "card_brand": "mastercard"},
        headers=headers,
    ).json()
    assert ultra_verify["subscription"]["plan_tier"] == "ultra"
    assert ultra_verify["subscription"]["quota"]["monthly_uploads_limit"] == 1000
    assert ultra_verify["subscription"]["quota"]["max_pages_per_pdf"] == 500


def test_subscription_cancel_and_reactivate_lifecycle() -> None:
    """User can cancel at period end, reactivate auto-renewal, or cancel immediately."""
    client = TestClient(app)
    token, _ = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    # Upgrade to Pro Monthly
    checkout = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly", "force_demo": True},
        headers=headers,
    ).json()
    client.post(
        "/api/billing/verify-session",
        json={"session_id": checkout["session_id"]},
        headers=headers,
    )

    # Cancel at period end (retains Pro benefits until period end)
    cancel_resp = client.post("/api/billing/cancel", json={"immediate": False}, headers=headers)
    assert cancel_resp.status_code == 200
    sub = cancel_resp.json()["subscription"]
    assert sub["plan_tier"] == "pro"
    assert sub["cancel_at_period_end"] is True

    # Reactivate auto-renewal
    react_resp = client.post("/api/billing/reactivate", headers=headers)
    assert react_resp.status_code == 200
    assert react_resp.json()["subscription"]["cancel_at_period_end"] is False

    # Immediate downgrade to Basic
    imm_resp = client.post("/api/billing/cancel", json={"immediate": True}, headers=headers)
    assert imm_resp.status_code == 200
    assert imm_resp.json()["subscription"]["plan_tier"] == "basic"
    assert imm_resp.json()["subscription"]["quota"]["monthly_uploads_limit"] == 3


def test_admin_promo_code_crud_and_rbac_enforcement() -> None:
    """Admin can generate, create, update, toggle, and delete 4-16 char promo codes; non-admins get 403."""
    client = TestClient(app)
    user_token, _ = _login_user(client, "user", "user123")
    admin_token, _ = _login_user(client, "admin", "admin123")

    user_headers = {"Authorization": f"Bearer {user_token}"}
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Non-admin is strictly blocked with 403
    assert client.get("/api/billing/admin/promos", headers=user_headers).status_code == 403
    assert (
        client.post(
            "/api/billing/admin/promos",
            json={"code": "SAVE20", "discount_type": "percent", "discount_value": 20},
            headers=user_headers,
        ).status_code
        == 403
    )

    # 2. Admin can auto-generate a random 6-character code
    gen_resp = client.get("/api/billing/admin/promos/generate-code", headers=admin_headers)
    assert gen_resp.status_code == 200
    gen_code = gen_resp.json()["code"]
    assert len(gen_code) == 6
    assert gen_code.isalnum() and gen_code.isupper()

    # 3. Invalid code lengths (<4 or >16 or non-alphanumeric) are rejected ([ADMIN-04])
    for invalid_code in ("ABC", "A1", "AB-123", "AB_123"):
        bad_resp = client.post(
            "/api/billing/admin/promos",
            json={"code": invalid_code, "discount_type": "percent", "discount_value": 20},
            headers=admin_headers,
        )
        assert bad_resp.status_code == 400
        assert "4-16" in bad_resp.json()["detail"]

    too_long_resp = client.post(
        "/api/billing/admin/promos",
        json={"code": "TOOLONGPROMOCODE1", "discount_type": "percent", "discount_value": 20},
        headers=admin_headers,
    )
    assert too_long_resp.status_code in (400, 422)

    # 3b. Valid 4-char and 10-16 char promo codes are accepted and validated ([ADMIN-04])
    for valid_code in ("TDTU", "SUMMER2026", "ACADEMIC2026VIP1"):
        r_ok = client.post(
            "/api/billing/admin/promos",
            json={
                "code": valid_code.lower(),
                "description": f"Campaign {valid_code}",
                "discount_type": "percent",
                "discount_value": 15.0,
                "is_active": True,
            },
            headers=admin_headers,
        )
        assert r_ok.status_code == 201, r_ok.text
        created = r_ok.json()
        assert created["code"] == valid_code
        val_ok = client.post(
            "/api/billing/promo/validate",
            json={"code": valid_code, "plan_tier": "pro", "billing_cycle": "annual"},
            headers=user_headers,
        )
        assert val_ok.status_code == 200, val_ok.text
        assert val_ok.json()["code"] == valid_code
        del_ok = client.delete(
            f"/api/billing/admin/promos/{created['id']}",
            headers=admin_headers,
        )
        assert del_ok.status_code == 200

    # 4. Admin creates a valid 6-char promo code 'SAVE25' (lowercase input normalized to uppercase)
    create_resp = client.post(
        "/api/billing/admin/promos",
        json={
            "code": "save25",
            "description": "Academic Spring 25% Discount",
            "discount_type": "percent",
            "discount_value": 25.0,
            "max_discount_usd": 40.0,
            "min_amount_usd": 15.0,
            "applicable_tiers": "all",
            "applicable_cycles": "all",
            "max_uses": 10,
            "max_uses_per_user": 1,
            "is_active": True,
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    promo = create_resp.json()
    promo_id = promo["id"]
    assert promo["code"] == "SAVE25"
    assert promo["discount_type"] == "percent"
    assert promo["discount_value"] == 25.0
    assert promo["max_discount_usd"] == 40.0
    assert promo["effective_status"] == "active"

    # 5. Duplicate code creation rejected with 409
    dup_resp = client.post(
        "/api/billing/admin/promos",
        json={"code": "SAVE25", "discount_type": "fixed", "discount_value": 10},
        headers=admin_headers,
    )
    assert dup_resp.status_code == 409

    # 6. Admin toggles is_active=False and updates description
    patch_resp = client.patch(
        f"/api/billing/admin/promos/{promo_id}",
        json={"is_active": False, "description": "Paused Campaign"},
        headers=admin_headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["is_active"] is False
    assert patch_resp.json()["effective_status"] == "inactive"
    assert patch_resp.json()["description"] == "Paused Campaign"

    # 7. Admin lists promos and deletes the code
    list_resp = client.get("/api/billing/admin/promos", headers=admin_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["stats"]["total_codes"] == 1

    del_resp = client.delete(f"/api/billing/admin/promos/{promo_id}", headers=admin_headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted_id"] == promo_id


def test_promo_code_checkout_redemption_and_business_rules() -> None:
    """Test applying/removing 6-char promo codes on checkout, discount caps, limits, expiry, and per-user caps."""
    client = TestClient(app)
    admin_token, _ = _login_user(client, "admin", "admin123")
    user_token, _ = _login_user(client, "user", "user123")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # Admin creates:
    # 1) 'PRO50X' -> 50% off Pro plan, max_discount_usd=$60, max_uses=1, max_uses_per_user=1
    client.post(
        "/api/billing/admin/promos",
        json={
            "code": "PRO50X",
            "description": "50% off Pro capped at $60",
            "discount_type": "percent",
            "discount_value": 50,
            "max_discount_usd": 60,
            "applicable_tiers": "pro",
            "applicable_cycles": "all",
            "max_uses": 1,
            "max_uses_per_user": 1,
        },
        headers=admin_headers,
    )
    # 2) 'EXPRD1' -> already expired code
    client.post(
        "/api/billing/admin/promos",
        json={
            "code": "EXPRD1",
            "discount_type": "fixed",
            "discount_value": 10,
            "expires_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        },
        headers=admin_headers,
    )

    # User creates a Pro Annual checkout session ($192.00)
    session_resp = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "annual", "force_demo": True},
        headers=user_headers,
    )
    assert session_resp.status_code == 200
    session_id = session_resp.json()["session_id"]
    assert session_resp.json()["subtotal_usd"] == 192.0
    assert session_resp.json()["amount_usd"] == 192.0

    # Expired promo code is rejected
    exp_apply = client.post(
        f"/api/billing/checkout-session/{session_id}/promo",
        json={"code": "EXPRD1"},
        headers=user_headers,
    )
    assert exp_apply.status_code == 400
    assert "expired" in exp_apply.json()["detail"].lower()

    # Apply 'PRO50X' on $192.00 -> 50% is $96, capped at $60.00 -> final $132.00
    apply_resp = client.post(
        f"/api/billing/checkout-session/{session_id}/promo",
        json={"code": "pro50x"},
        headers=user_headers,
    )
    assert apply_resp.status_code == 200
    details = apply_resp.json()
    assert details["promo_code"] == "PRO50X"
    assert details["subtotal_usd"] == 192.0
    assert details["discount_usd"] == 60.0
    assert details["amount_usd"] == 132.0

    # Remove promo code -> restores $192.00
    remove_resp = client.post(
        f"/api/billing/checkout-session/{session_id}/promo",
        json={"code": ""},
        headers=user_headers,
    )
    assert remove_resp.status_code == 200
    assert remove_resp.json()["promo_code"] is None
    assert remove_resp.json()["discount_usd"] == 0.0
    assert remove_resp.json()["amount_usd"] == 192.0

    # Re-apply 'PRO50X' and finalize payment via Apple Pay
    client.post(
        f"/api/billing/checkout-session/{session_id}/promo",
        json={"code": "PRO50X"},
        headers=user_headers,
    )
    verify_resp = client.post(
        "/api/billing/verify-session",
        json={
            "session_id": session_id,
            "payment_method": "apple_pay",
            "card_brand": "visa",
            "card_last4": "4242",
            "billing_country": "VN",
        },
        headers=user_headers,
    )
    assert verify_resp.status_code == 200
    tx = verify_resp.json()["transaction"]
    assert tx["promo_code"] == "PRO50X"
    assert tx["subtotal_usd"] == 192.0
    assert tx["discount_usd"] == 60.0
    assert tx["amount_usd"] == 132.0
    assert tx["payment_method"] == "apple_pay"

    # Trying to use 'PRO50X' again on a new session fails (exhausted / already used)
    session_2 = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly", "force_demo": True},
        headers=user_headers,
    ).json()["session_id"]
    second_try = client.post(
        f"/api/billing/checkout-session/{session_2}/promo",
        json={"code": "PRO50X"},
        headers=user_headers,
    )
    assert second_try.status_code == 400


def test_apple_pay_google_pay_and_pci_dss_security_guard() -> None:
    """Verify Google Pay, Apple Pay, and PCI-DSS guard against raw card numbers or CVV."""
    client = TestClient(app)
    token, _ = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    checkout = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "ultra", "billing_cycle": "monthly", "force_demo": True},
        headers=headers,
    ).json()
    session_id = checkout["session_id"]

    # 1. PCI-DSS violation: sending raw card_number or cvc in payload must be rejected (HTTP 422)
    pci_bad_1 = client.post(
        "/api/billing/verify-session",
        json={
            "session_id": session_id,
            "card_number": "4242424242424242",
            "cvc": "424",
        },
        headers=headers,
    )
    assert pci_bad_1.status_code == 422

    # 2. PCI-DSS violation: sending >4 digits in card_last4 must be rejected (HTTP 422)
    pci_bad_2 = client.post(
        "/api/billing/verify-session",
        json={
            "session_id": session_id,
            "card_last4": "4242424242424242",
        },
        headers=headers,
    )
    assert pci_bad_2.status_code == 422

    # 3. Valid Google Pay verification succeeds and records payment_method='google_pay'
    gpay_ok = client.post(
        "/api/billing/verify-session",
        json={
            "session_id": session_id,
            "payment_method": "google_pay",
            "card_brand": "mastercard",
            "card_last4": "4444",
            "billing_country": "US",
            "billing_zip": "94103",
        },
        headers=headers,
    )
    assert gpay_ok.status_code == 200
    tx = gpay_ok.json()["transaction"]
    assert tx["payment_method"] == "google_pay"
    assert tx["card_brand"] == "mastercard"
    assert tx["card_last4"] == "4444"
    assert tx["billing_country"] == "US"
    assert tx["billing_zip"] == "94103"


def test_vnpay_payment_url_cryptographic_signing_and_promo_vnd_conversion() -> None:
    """Verify VNPay v2.1.0 URL generation, HMAC-SHA512 checksum signing, and USD->VND conversion with promo codes."""
    from integrity_checker.billing.vnpay import get_vnpay_service

    client = TestClient(app)
    admin_token, _ = _login_user(client, "admin", "admin123")
    token, _ = _login_user(client, "user", "user123")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    headers = {"Authorization": f"Bearer {token}"}

    # Seed 'CITRA2' (-20% off) via admin endpoint
    client.post(
        "/api/billing/admin/promos",
        json={
            "code": "CITRA2",
            "description": "20% off academic research plan",
            "discount_type": "percent",
            "discount_value": 20,
            "applicable_tiers": "all",
            "applicable_cycles": "all",
        },
        headers=admin_headers,
    )

    # 1. Create Pro Annual checkout session ($192.00 USD = 4,800,000 VND)
    checkout = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "annual", "force_demo": True},
        headers=headers,
    ).json()
    session_id = checkout["session_id"]
    assert checkout["amount_usd"] == 192.0
    assert checkout["amount_vnd"] == 4800000

    # 2. Apply default seeded promo code 'CITRA2' (-20% off -> -$38.40 -> $153.60 USD = 3,840,000 VND)
    promo_resp = client.post(
        f"/api/billing/checkout-session/{session_id}/promo",
        json={"code": "CITRA2"},
        headers=headers,
    )
    assert promo_resp.status_code == 200
    promo_details = promo_resp.json()
    assert promo_details["amount_usd"] == 153.6
    assert promo_details["amount_vnd"] == 3840000
    assert promo_details["vnpay"]["vnp_amount"] == 384000000

    # 3. Generate signed VNPay Payment URL
    url_resp = client.post(
        "/api/billing/vnpay/create-payment-url",
        json={"session_id": session_id, "bank_code": "NCB", "locale": "vn"},
        headers=headers,
    )
    assert url_resp.status_code == 200, url_resp.text
    vnp_data = url_resp.json()
    assert vnp_data["amount_vnd"] == 3840000
    assert vnp_data["vnp_amount"] == 384000000
    assert vnp_data["bank_code"] == "NCB"
    assert vnp_data["vnp_txn_ref"].startswith("CITRA")
    assert vnp_data["payment_url"].startswith("https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?")
    assert "vnp_SecureHash=" in vnp_data["payment_url"]
    assert len(vnp_data["vnp_params"]["vnp_SecureHash"]) == 128

    # 4. Verify signature authenticity using VNPayService
    vnpay = get_vnpay_service()
    check = vnpay.verify_return_url(vnp_data["vnp_params"])
    assert check.is_verified is True

    # 5. Tampering with vnp_Amount invalidates HMAC-SHA512 signature immediately
    tampered_params = dict(vnp_data["vnp_params"])
    tampered_params["vnp_Amount"] = "100000"
    tampered_check = vnpay.verify_return_url(tampered_params)
    assert tampered_check.is_verified is False


def test_vnpay_sandbox_authorize_cards_and_return_url_verification() -> None:
    """Test VNPay Sandbox ATM cards (00, 51, 12, wrong OTP 13), VNPAY-QR, ReturnURL verification, and PCI guard."""
    client = TestClient(app)
    token, user_data = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    checkout = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly", "force_demo": True},
        headers=headers,
    ).json()
    session_id = checkout["session_id"]

    # Initialize VNPay payment URL first
    client.post(
        "/api/billing/vnpay/create-payment-url",
        json={"session_id": session_id, "bank_code": "NCB"},
        headers=headers,
    )

    # 1. Test NCB Insufficient Funds Card (9704195798459170488 -> code '51')
    insufficient_resp = client.post(
        "/api/billing/vnpay/sandbox-authorize",
        json={
            "session_id": session_id,
            "bank_code": "NCB",
            "payment_channel": "atm",
            "card_number": "9704195798459170488",
            "card_holder": "NGUYEN VAN A",
            "issue_date": "07/15",
            "otp_code": "123456",
        },
        headers=headers,
    )
    assert insufficient_resp.status_code == 200
    ins_data = insufficient_resp.json()
    assert ins_data["is_success"] is False
    assert ins_data["vnp_response_code"] == "51"
    assert ins_data["transaction"]["status"] == "pending"

    # 2. Test NCB Locked Card (9704193370791314 -> code '12')
    locked_resp = client.post(
        "/api/billing/vnpay/sandbox-authorize",
        json={
            "session_id": session_id,
            "bank_code": "NCB",
            "payment_channel": "atm",
            "card_number": "9704193370791314",
            "card_holder": "NGUYEN VAN A",
            "issue_date": "07/15",
            "otp_code": "123456",
        },
        headers=headers,
    )
    assert locked_resp.status_code == 200
    assert locked_resp.json()["is_success"] is False
    assert locked_resp.json()["vnp_response_code"] == "12"

    # 3. Test Wrong OTP ('999999' != '123456' -> code '13')
    wrong_otp_resp = client.post(
        "/api/billing/vnpay/sandbox-authorize",
        json={
            "session_id": session_id,
            "bank_code": "NCB",
            "payment_channel": "atm",
            "card_number": "9704198526191432198",
            "card_holder": "NGUYEN VAN A",
            "issue_date": "07/15",
            "otp_code": "999999",
        },
        headers=headers,
    )
    assert wrong_otp_resp.status_code == 200
    assert wrong_otp_resp.json()["is_success"] is False
    assert wrong_otp_resp.json()["vnp_response_code"] == "13"

    # 4. Test Official NCB Success Card (9704198526191432198 + OTP 123456 -> code '00')
    ok_resp = client.post(
        "/api/billing/vnpay/sandbox-authorize",
        json={
            "session_id": session_id,
            "bank_code": "NCB",
            "payment_channel": "atm",
            "card_number": "9704198526191432198",
            "card_holder": "NGUYEN VAN A",
            "issue_date": "07/15",
            "otp_code": "123456",
        },
        headers=headers,
    )
    assert ok_resp.status_code == 200, ok_resp.text
    ok_data = ok_resp.json()
    assert ok_data["is_verified"] is True
    assert ok_data["is_success"] is True
    assert ok_data["vnp_response_code"] == "00"
    assert ok_data["amount_vnd"] == 500000
    assert ok_data["transaction"]["status"] == "succeeded"
    assert ok_data["transaction"]["payment_method"] == "vnpay"
    assert ok_data["transaction"]["vnp_bank_code"] == "NCB"
    assert ok_data["transaction"]["card_last4"] == "2198"
    assert ok_data["subscription"]["plan_tier"] == "pro"

    # Ensure raw 19-digit ATM card number is NEVER persisted in DB
    db_session = get_session()
    db_tx = (
        db_session.query(BillingTransaction)
        .filter(BillingTransaction.stripe_session_id == session_id)
        .first()
    )
    assert db_tx is not None
    assert db_tx.card_last4 == "2198"
    assert "9704198526191432198" not in str(db_tx.__dict__)
    db_session.close()

    # 5. Verify signed ReturnURL parameters via POST /api/billing/vnpay/verify-return
    verify_ret = client.post(
        "/api/billing/vnpay/verify-return",
        json={"vnp_params": ok_data["vnp_params"], "session_id": session_id},
        headers=headers,
    )
    assert verify_ret.status_code == 200
    assert verify_ret.json()["status"] == "succeeded"
    assert verify_ret.json()["is_verified"] is True

    # 6. Verify GET /api/billing/vnpay/return redirects (302) to /billing/success
    get_ret = client.get(
        "/api/billing/vnpay/return",
        params=ok_data["vnp_params"],
        follow_redirects=False,
    )
    assert get_ret.status_code == 302
    assert "/billing/success" in get_ret.headers["location"]


def test_vnpay_ipn_webhook_security_tamper_and_idempotency_guards() -> None:
    """Verify VNPay IPN GET endpoint RspCodes: 97 (Checksum), 01 (NotFound), 04 (InvalidAmount), 00 (Success), 02 (AlreadyConfirmed)."""
    from integrity_checker.billing.vnpay import get_vnpay_service

    vnpay = get_vnpay_service()
    client = TestClient(app)
    token, _ = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    # Create a Pro Monthly session ($20 = 500,000 VND -> vnp_Amount = 50000000)
    checkout = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly", "force_demo": True},
        headers=headers,
    ).json()
    session_id = checkout["session_id"]
    url_data = client.post(
        "/api/billing/vnpay/create-payment-url",
        json={"session_id": session_id, "bank_code": "NCB"},
        headers=headers,
    ).json()
    vnp_txn_ref = url_data["vnp_txn_ref"]

    # 1. Invalid Checksum -> RspCode '97'
    bad_hash_params = vnpay.build_signed_return_params(
        vnp_txn_ref=vnp_txn_ref,
        amount_vnd=500000,
        response_code="00",
    )
    bad_hash_params["vnp_SecureHash"] = "0" * 128
    ipn_97 = client.get("/api/billing/vnpay/ipn", params=bad_hash_params)
    assert ipn_97.status_code == 200
    assert ipn_97.json() == {"RspCode": "97", "Message": "Invalid Checksum"}

    # 2. Hash Algorithm Downgrade Attack (vnp_SecureHashType=MD5) -> RspCode '97'
    downgrade_params = vnpay.build_signed_return_params(
        vnp_txn_ref=vnp_txn_ref,
        amount_vnd=500000,
        response_code="00",
    )
    downgrade_params["vnp_SecureHashType"] = "MD5"
    ipn_downgrade = client.get("/api/billing/vnpay/ipn", params=downgrade_params)
    assert ipn_downgrade.status_code == 200
    assert ipn_downgrade.json()["RspCode"] == "97"

    # 3. Unknown Order vnp_TxnRef (with valid signature) -> RspCode '01'
    unknown_order_params = vnpay.build_signed_return_params(
        vnp_txn_ref="CITRA999999UNKNOWN",
        amount_vnd=500000,
        response_code="00",
    )
    ipn_01 = client.get("/api/billing/vnpay/ipn", params=unknown_order_params)
    assert ipn_01.status_code == 200
    assert ipn_01.json() == {"RspCode": "01", "Message": "Order not found"}

    # 4. Amount Tampering Attack (signed 10,000 VND instead of 500,000 VND) -> RspCode '04'
    wrong_amount_params = vnpay.build_signed_return_params(
        vnp_txn_ref=vnp_txn_ref,
        amount_vnd=10000,
        response_code="00",
    )
    ipn_04 = client.get("/api/billing/vnpay/ipn", params=wrong_amount_params)
    assert ipn_04.status_code == 200
    assert ipn_04.json() == {"RspCode": "04", "Message": "Invalid amount"}

    # 5. Valid IPN Call -> RspCode '00' and activates Pro subscription
    valid_ipn_params = vnpay.build_signed_return_params(
        vnp_txn_ref=vnp_txn_ref,
        amount_vnd=500000,
        response_code="00",
        bank_code="VIETCOMBANK",
        card_type="QRCODE",
    )
    ipn_00 = client.get("/api/billing/vnpay/ipn", params=valid_ipn_params)
    assert ipn_00.status_code == 200
    assert ipn_00.json() == {"RspCode": "00", "Message": "Confirm Success"}

    me_resp = client.get("/api/users/me", headers=headers)
    assert me_resp.json()["plan_tier"] == "pro"

    # 6. Duplicate/Replay IPN Call on already-confirmed order -> RspCode '02'
    ipn_02 = client.get("/api/billing/vnpay/ipn", params=valid_ipn_params)
    assert ipn_02.status_code == 200
    assert ipn_02.json() == {"RspCode": "02", "Message": "Order already confirmed"}


def test_production_rejects_demo_sessions_and_verifies_stripe_api(monkeypatch: pytest.MonkeyPatch) -> None:
    """In production runtime, demo checkout sessions are rejected with 403 and non-demo sessions verify with Stripe."""
    from unittest.mock import MagicMock

    client = TestClient(app)
    token, user_data = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create a demo session
    checkout = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly", "force_demo": True},
        headers=headers,
    ).json()
    demo_session_id = checkout["session_id"]

    # Simulate production runtime
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ALLOW_DEMO_CHECKOUT_IN_PROD", raising=False)
    with patch("integrity_checker.api.routes.billing.is_test_runtime", return_value=False):
        resp_demo = client.post(
            "/api/billing/verify-session",
            json={"session_id": demo_session_id},
            headers=headers,
        )
        assert resp_demo.status_code == 403
        assert "Demo checkout sessions are not allowed in production" in resp_demo.json()["detail"]

        # When ALLOW_DEMO_CHECKOUT_IN_PROD=true is explicitly set, demo session succeeds
        monkeypatch.setenv("ALLOW_DEMO_CHECKOUT_IN_PROD", "true")
        resp_demo_allowed = client.post(
            "/api/billing/verify-session",
            json={"session_id": demo_session_id},
            headers=headers,
        )
        assert resp_demo_allowed.status_code == 200

    # 2. Test Stripe API verification for non-demo session (sk_live_ / sk_test_)
    session = get_session()
    repo = Repository(session)
    live_tx = repo.create_billing_transaction(
        user_id=user_data["id"],
        stripe_session_id="cs_live_real_session_12345",
        plan_tier="ultra",
        billing_cycle="monthly",
        subtotal_usd=200.0,
        discount_usd=0.0,
        promo_code=None,
        amount_usd=200.0,
        status="pending",
        payment_mode="stripe_live",
    )
    session.commit()
    session.close()
    _ = live_tx

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_testkey12345")

    mock_unpaid = MagicMock()
    mock_unpaid.status_code = 200
    mock_unpaid.json.return_value = {"id": "cs_live_real_session_12345", "payment_status": "unpaid"}

    with patch("httpx.get", return_value=mock_unpaid) as mock_get:
        resp_unpaid = client.post(
            "/api/billing/verify-session",
            json={"session_id": "cs_live_real_session_12345"},
            headers=headers,
        )
        assert resp_unpaid.status_code == 402
        mock_get.assert_called_once()

    mock_paid = MagicMock()
    mock_paid.status_code = 200
    mock_paid.json.return_value = {
        "id": "cs_live_real_session_12345",
        "payment_status": "paid",
        "amount_total": 20000,
        "currency": "usd",
    }

    with patch("httpx.get", return_value=mock_paid) as mock_get_paid:
        resp_paid = client.post(
            "/api/billing/verify-session",
            json={"session_id": "cs_live_real_session_12345"},
            headers=headers,
        )
        assert resp_paid.status_code == 200
        assert resp_paid.json()["subscription"]["plan_tier"] == "ultra"
        mock_get_paid.assert_called_once()


def test_vnpay_sandbox_disabled_in_prod_and_default_secret_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In production, VNPay sandbox simulator is disabled (403) and default VNPay secret with external redirect is rejected."""
    from integrity_checker.billing.vnpay import (
        VNPAY_DEFAULT_HASH_SECRET,
        VNPayService,
        validate_vnpay_production_secret,
    )

    client = TestClient(app)
    token, _ = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    checkout = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly", "force_demo": True},
        headers=headers,
    ).json()
    session_id = checkout["session_id"]

    # 1. Production runtime blocks /api/billing/vnpay/sandbox-authorize with 403
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ALLOW_VNPAY_SANDBOX_IN_PROD", raising=False)
    with patch("integrity_checker.api.routes.billing.is_test_runtime", return_value=False):
        resp_sandbox = client.post(
            "/api/billing/vnpay/sandbox-authorize",
            json={
                "session_id": session_id,
                "bank_code": "NCB",
                "payment_channel": "qr",
            },
            headers=headers,
        )
        assert resp_sandbox.status_code == 403
        assert "VNPay sandbox simulator is disabled in production" in resp_sandbox.json()["detail"]

    # 2. validate_vnpay_production_secret raises ValueError when VNPAY_HASH_SECRET == VNPAY_DEFAULT_HASH_SECRET and VNPAY_EXTERNAL_REDIRECT=true
    monkeypatch.setenv("VNPAY_EXTERNAL_REDIRECT", "true")
    monkeypatch.setenv("VNPAY_HASH_SECRET", VNPAY_DEFAULT_HASH_SECRET)
    with pytest.raises(ValueError, match="VNPAY_HASH_SECRET"):
        validate_vnpay_production_secret("production")

    # Custom secret passes validation
    monkeypatch.setenv("VNPAY_HASH_SECRET", "CUSTOMPRODVNPAYSECRETKEY2026HMACSHA512OK")
    monkeypatch.setenv("VNPAY_PAYMENT_URL", "https://pay.vnpay.vn/vpcpay.html")
    validate_vnpay_production_secret("production")

    # 3. Verify payment_mode is set to 'vnpay_live' when external_redirect=True on production pay.vnpay.vn URL
    vnpay_live = VNPayService()
    assert vnpay_live.external_redirect is True
    url_data = client.post(
        "/api/billing/vnpay/create-payment-url",
        json={"session_id": session_id, "bank_code": "NCB"},
        headers=headers,
    ).json()
    signed_params = vnpay_live.build_signed_return_params(
        vnp_txn_ref=url_data["vnp_txn_ref"],
        amount_vnd=500000,
        response_code="00",
    )
    ret_resp = client.post(
        "/api/billing/vnpay/verify-return",
        json={"vnp_params": signed_params, "session_id": session_id},
        headers=headers,
    )
    assert ret_resp.status_code == 200
    assert ret_resp.json()["transaction"]["payment_mode"] == "vnpay_live"


def test_sandbox_generate_pdf_enforces_upload_quota_and_reanalyze_uses_background_tasks() -> None:
    """POST /api/essays/sandbox/generate-pdf enforces monthly upload quota (402 MONTHLY_QUOTA_EXCEEDED) and increments usage; reanalyze uses BackgroundTasks outside test runtime."""
    client = TestClient(app)
    token, _ = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    sandbox_payload = {
        "style": "apa",
        "title": "Sandbox Quota Test",
        "items": [
            {
                "title": "Attention Is All You Need",
                "authors": ["Vaswani, A.", "Shazeer, N."],
                "year": "2017",
                "venue": "NeurIPS",
                "cite_in_text": True,
                "include_in_references": True,
            }
        ],
    }

    with patch("integrity_checker.api.routes.essays._run_pipeline_task") as mock_pipe:
        # 1st, 2nd, 3rd sandbox PDF generation + verification succeed and increment monthly_uploads_used
        for _i in range(3):
            resp = client.post(
                "/api/essays/sandbox/generate-pdf",
                json=sandbox_payload,
                headers=headers,
            )
            assert resp.status_code == 200, resp.text
            last_essay_id = resp.json()["essay_id"]

        me_resp = client.get("/api/users/me", headers=headers)
        assert me_resp.json()["quota"]["monthly_uploads_used"] == 3

        # 4th sandbox PDF generation with verification must be rejected with HTTP 402 MONTHLY_QUOTA_EXCEEDED
        resp_4th = client.post(
            "/api/essays/sandbox/generate-pdf",
            json=sandbox_payload,
            headers=headers,
        )
        assert resp_4th.status_code == 402
        detail = resp_4th.json()["detail"]
        assert isinstance(detail, dict)
        assert detail["code"] == "MONTHLY_QUOTA_EXCEEDED"
        assert detail["used"] == 3
        assert detail["limit"] == 3

        # Reanalyze outside test runtime schedules background task and returns status="processing"
        with patch("integrity_checker.api.routes.essays.is_test_runtime", return_value=False):
            re_resp = client.post(f"/api/essays/{last_essay_id}/reanalyze", headers=headers)
            assert re_resp.status_code == 200
            assert re_resp.json()["status"] == "processing"
            assert mock_pipe.call_count == 4


@pytest.mark.asyncio
async def test_pipeline_enforces_max_citations_and_allow_serpapi_fallback(tmp_path) -> None:
    """IntegrityPipeline.run_async caps verifiable citations to max_citations and disables SerpApi when allow_serpapi=False."""
    from unittest.mock import AsyncMock, MagicMock

    from integrity_checker.extraction.base import Document, Page
    from integrity_checker.extraction.document_parser import ParsedDocument
    from integrity_checker.models.citation import Citation, CitationStyle, CitationType
    from integrity_checker.models.source import SourceCandidate, SourceResult
    from integrity_checker.models.validation import CitationVerdict, ValidationLabel
    from integrity_checker.pipeline.integrity_pipeline import IntegrityPipeline

    refs = [
        Citation(
            raw_text=f"[{idx}] Author{idx} (2020). Paper Title Number {idx}.",
            citation_type=CitationType.REFERENCE_LIST,
            style=CitationStyle.IEEE,
            authors=[f"Author{idx}"],
            year=2020,
            title=f"Paper Title Number {idx}",
            numeric_index=idx,
        )
        for idx in range(1, 6)
    ]
    body_cits = [
        Citation(
            raw_text=f"[{idx}]",
            citation_type=CitationType.IN_TEXT,
            style=CitationStyle.IEEE,
            numeric_index=idx,
            page_num=1,
        )
        for idx in range(1, 6)
    ]
    parsed_doc = ParsedDocument(
        document=Document(
            file_path=str(tmp_path / "test.pdf"),
            num_pages=1,
            pages=[Page(page_num=1, text="Body [1] [2] [3] [4] [5]")],
            parser_used="mupdf",
        ),
        body_citations=body_cits,
        references=refs,
        appendix_citations=[],
        parser_warnings=[],
    )

    mock_doc_parser = MagicMock()
    mock_doc_parser.parse.return_value = parsed_doc

    seen_allow_serpapi: list[bool | None] = []

    class DummyOrchestrator:
        async def retrieve(self, citation: Citation, *, allow_serpapi: bool | None = None) -> SourceResult:
            seen_allow_serpapi.append(allow_serpapi)
            return SourceResult(
                citation_raw=citation.raw_text,
                candidates=[
                    SourceCandidate(
                        source_name="crossref",
                        found=True,
                        title=citation.title,
                        authors=citation.authors or [],
                        year=str(citation.year or 2020),
                        confidence=0.95,
                    )
                ],
                sources_queried=["crossref"],
                sources_succeeded=["crossref"],
                sources_failed={},
            )

    mock_checker = MagicMock()
    mock_checker.check.side_effect = lambda cit, src, **kw: CitationVerdict(
        citation=cit,
        label=ValidationLabel.VERIFIED,
        confidence=0.95,
        matched_source=src,
    )

    pdf_file = tmp_path / "test.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 dummy")

    pipeline = IntegrityPipeline(
        document_parser=mock_doc_parser,
        orchestrator=DummyOrchestrator(),  # type: ignore[arg-type]
        checker=mock_checker,
        use_document_parser=True,
        use_report_cache=False,
    )

    report = await pipeline.run_async(
        str(pdf_file),
        essay_id=1,
        max_citations=2,
        allow_serpapi=False,
    )

    # Verdicts are capped at max_citations=2, while extracted_citations retains all 10 (5 in-text + 5 refs)
    assert len(report.verdicts) == 2
    assert len(report.extracted_citations) == 10
    assert report.style_profile is not None
    assert report.style_profile["citations_truncated_by_plan"] is True
    assert report.style_profile["document_diagnostics"]["citations_truncated_by_plan"] is True
    assert report.style_profile["document_diagnostics"]["max_citations_limit"] == 2
    assert report.style_profile["document_diagnostics"]["total_verifiable_citations"] == 5
    assert seen_allow_serpapi == [False, False]

    # Also verify _run_pipeline_task forwards user plan policy max_citations & allow_serpapi
    from integrity_checker.api.routes.essays import _run_pipeline_task

    client = TestClient(app)
    _, user_data = _login_user(client, "user", "user123")
    user_id = user_data["id"]

    session = get_session()
    repo = Repository(session)
    essay_row = repo.create_essay_with_user("plan_cap.pdf", 1, user_id)
    session.commit()
    essay_id = essay_row.id
    session.close()

    spy_pipeline = MagicMock()
    spy_pipeline.run_async = AsyncMock(return_value=report)
    await _run_pipeline_task(
        essay_id=essay_id,
        tmp_path=str(pdf_file),
        user_id=user_id,
        pipeline=spy_pipeline,
        cleanup_file=False,
    )
    spy_pipeline.run_async.assert_called_once()
    call_kwargs = spy_pipeline.run_async.call_args.kwargs
    assert call_kwargs["max_citations"] == 30
    assert call_kwargs["allow_serpapi"] is False


def test_essay_stats_contract_c2_audit_essay_id_and_atomic_promo_redemption() -> None:
    """Verify GET /api/essays/stats (Contract C2), GET /api/audit/log essay_id, and atomic promo redemption."""
    from integrity_checker.db.models import VerdictRecord
    from integrity_checker.models.citation import Citation, CitationStyle, CitationType
    from integrity_checker.models.validation import CitationVerdict, ValidationLabel

    client = TestClient(app)
    user_token, user_data = _login_user(client, "user", "user123")
    admin_token, _ = _login_user(client, "admin", "admin123")
    user_headers = {"Authorization": f"Bearer {user_token}"}
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Initially 0 essays and 0 citations for user
    empty_stats = client.get("/api/essays/stats", headers=user_headers)
    assert empty_stats.status_code == 200
    assert empty_stats.json() == {
        "total_essays": 0,
        "total_citations": 0,
        "verified": 0,
        "metadata_error": 0,
        "suspected_hallucination": 0,
        "unresolved": 0,
        "resource": 0,
        "incomplete_metadata": 0,
    }

    # 2. Seed an essay with verdicts for user and override one verdict to generate audit log
    session = get_session()
    repo = Repository(session)
    essay = repo.create_essay_with_user("stats_test.pdf", 3, user_data["id"])
    verdicts_list = [
        CitationVerdict(
            citation=Citation(
                raw_text="[1] Vaswani et al. (2017)",
                citation_type=CitationType.REFERENCE_LIST,
                style=CitationStyle.IEEE,
            ),
            label=ValidationLabel.VERIFIED,
            confidence=0.98,
        ),
        CitationVerdict(
            citation=Citation(
                raw_text="[2] Hallucinated Author (2099)",
                citation_type=CitationType.REFERENCE_LIST,
                style=CitationStyle.IEEE,
            ),
            label=ValidationLabel.SUSPECTED_HALLUCINATION,
            confidence=0.95,
        ),
    ]
    repo.add_verdicts(essay.id, verdicts_list)
    session.flush()
    v_row = session.query(VerdictRecord).filter(VerdictRecord.essay_id == essay.id).first()
    assert v_row is not None
    repo.log_audit(
        verdict_id=v_row.id,
        original_label="suspected_hallucination",
        new_label="verified",
        user="admin",
        note="Verified manually",
    )

    # 3. Atomic promo redemption guard when max_uses is reached
    promo = repo.create_promo_code(
        code="ATOM01",
        discount_type="percent",
        discount_value=50.0,
        max_uses=1,
        max_uses_per_user=2,
    )
    tx1 = repo.create_billing_transaction(
        user_id=user_data["id"],
        stripe_session_id="cs_test_atom_1",
        plan_tier="pro",
        billing_cycle="monthly",
        amount_usd=10.0,
    )
    tx2 = repo.create_billing_transaction(
        user_id=user_data["id"],
        stripe_session_id="cs_test_atom_2",
        plan_tier="pro",
        billing_cycle="monthly",
        amount_usd=10.0,
    )
    repo.record_promo_redemption(promo, user_data["id"], tx1.id, 10.0)
    with pytest.raises(ValueError, match="maximum redemption limit"):
        repo.record_promo_redemption(promo, user_data["id"], tx2.id, 10.0)

    essay_id = essay.id
    verdict_id = v_row.id
    session.commit()
    session.close()

    # Check GET /api/essays/stats
    stats_resp = client.get("/api/essays/stats", headers=user_headers)
    assert stats_resp.status_code == 200
    stats_data = stats_resp.json()
    assert stats_data["total_essays"] == 1
    assert stats_data["total_citations"] == 2
    assert stats_data["verified"] == 1
    assert stats_data["suspected_hallucination"] == 1

    # Check GET /api/audit/log includes essay_id
    audit_resp = client.get("/api/audit/log", headers=admin_headers)
    assert audit_resp.status_code == 200
    audit_items = audit_resp.json()
    matching = [item for item in audit_items if item["verdict_id"] == verdict_id]
    assert len(matching) == 1
    assert matching[0]["essay_id"] == essay_id


def test_get_all_essays_deduped_scopes_citation_counts_to_matched_essay_ids() -> None:
    """get_all_essays_deduped(user_id=...) scopes CitationRecord count query to matched essay_ids and picks best copy."""
    from integrity_checker.models.citation import Citation, CitationStyle, CitationType

    client = TestClient(app)
    _, user_data = _login_user(client, "user", "user123")
    _, admin_data = _login_user(client, "admin", "admin123")

    session = get_session()
    repo = Repository(session)

    # User uploads "thesis.pdf" twice: first copy has 0 citations, second copy has 2 citations
    e_empty = repo.create_essay_with_user("thesis.pdf", 2, user_data["id"])
    e_populated = repo.create_essay_with_user("thesis.pdf", 2, user_data["id"])
    repo.add_citations(
        e_populated.id,
        [
            Citation(
                raw_text="[1]",
                citation_type=CitationType.IN_TEXT,
                style=CitationStyle.IEEE,
            ),
            Citation(
                raw_text="[1] Vaswani et al. (2017)",
                citation_type=CitationType.REFERENCE_LIST,
                style=CitationStyle.IEEE,
            ),
        ],
    )

    # Admin also uploads a separate essay
    e_admin = repo.create_essay_with_user("admin_doc.pdf", 1, admin_data["id"])
    repo.add_citations(
        e_admin.id,
        [
            Citation(
                raw_text="[1]",
                citation_type=CitationType.IN_TEXT,
                style=CitationStyle.IEEE,
            )
        ],
    )
    session.commit()

    deduped_user = repo.get_all_essays_deduped(user_id=user_data["id"])
    assert len(deduped_user) == 1
    canonical, dupes = deduped_user[0]
    assert canonical.id == e_populated.id
    assert dupes == [e_empty.id]
    session.close()


def test_pipeline_run_async_offloads_parser_and_checker_to_thread(monkeypatch, tmp_path) -> None:
    """Verify IntegrityPipeline.run_async offloads synchronous document_parser.parse and checker.check via asyncio.to_thread."""
    import asyncio
    from unittest.mock import MagicMock

    from integrity_checker.extraction.base import Document, Page
    from integrity_checker.extraction.document_parser import ParsedDocument
    from integrity_checker.models.citation import Citation, CitationStyle, CitationType
    from integrity_checker.models.source import SourceResult
    from integrity_checker.pipeline.integrity_pipeline import IntegrityPipeline

    fake_pdf = tmp_path / "thread_offload.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n%fake\n")

    ref = Citation(
        raw_text="[1] Ref 1 (2020). Title 1.",
        title="Title 1",
        authors=["Author 1"],
        year=2020,
        citation_type=CitationType.REFERENCE_LIST,
        style=CitationStyle.IEEE,
        reference_id="1",
    )
    parsed_doc = ParsedDocument(
        document=Document(
            file_path=fake_pdf,
            num_pages=1,
            pages=[Page(page_num=1, text="Body [1]")],
            parser_used="mupdf",
        ),
        body_citations=[
            Citation(
                raw_text="[1]",
                citation_type=CitationType.IN_TEXT,
                style=CitationStyle.IEEE,
                reference_id="1",
                page_num=1,
            )
        ],
        references=[ref],
        appendix_citations=[],
        parser_warnings=[],
    )

    mock_doc_parser = MagicMock()
    mock_doc_parser.parse.return_value = parsed_doc

    class FakeOrchestrator:
        async def retrieve(self, citation, allow_serpapi=None):
            return SourceResult(
                citation_raw=citation.raw_text,
                candidates=[],
                sources_queried=["crossref"],
                sources_succeeded=["crossref"],
                sources_failed={},
            )

    offloaded_funcs: list[str] = []
    real_to_thread = asyncio.to_thread

    async def spy_to_thread(func, /, *args, **kwargs):
        offloaded_funcs.append(getattr(func, "__name__", str(func)))
        return await real_to_thread(func, *args, **kwargs)

    monkeypatch.setattr("integrity_checker.pipeline.integrity_pipeline.asyncio.to_thread", spy_to_thread)

    pipeline = IntegrityPipeline(
        document_parser=mock_doc_parser,
        orchestrator=FakeOrchestrator(),  # type: ignore[arg-type]
        use_report_cache=False,
    )
    report = asyncio.run(pipeline.run_async(fake_pdf))
    assert len(report.verdicts) == 1
    assert len(offloaded_funcs) >= 2
    assert "check" in offloaded_funcs
    assert mock_doc_parser.parse.call_count == 1


def test_essay_status_falls_back_to_db_when_in_memory_tracker_cleared() -> None:
    """Verify GET /api/essays/{id}/status recovers completed and failed status from DB when in-memory tracker is cleared."""
    from integrity_checker.api.progress import get_tracker

    client = TestClient(app)
    token, user_data = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    session = get_session()
    repo = Repository(session)
    essay_done = repo.create_essay_with_user("multi_worker_done.pdf", 2, user_data["id"])
    essay_failed = repo.create_essay_with_user("multi_worker_failed.pdf", 1, user_data["id"])
    session.commit()
    done_id = essay_done.id
    failed_id = essay_failed.id
    session.close()

    tracker = get_tracker()
    tracker.init(done_id)
    tracker.update(done_id, sources_queried={"crossref": "ok"})
    tracker.complete(done_id)
    # Simulate another worker process where in-memory tracker does not have done_id
    tracker.clear(done_id)
    assert tracker.get(done_id) is None

    done_resp = client.get(f"/api/essays/{done_id}/status", headers=headers)
    assert done_resp.status_code == 200
    done_data = done_resp.json()
    assert done_data["status"] == "completed"
    assert done_data["step"] == "done"
    assert done_data["sources_queried"] == {"crossref": "ok"}

    tracker.init(failed_id)
    tracker.fail(failed_id, "Analysis failed due to an internal processing error.")
    tracker.clear(failed_id)
    assert tracker.get(failed_id) is None

    fail_resp = client.get(f"/api/essays/{failed_id}/status", headers=headers)
    assert fail_resp.status_code == 200
    fail_data = fail_resp.json()
    assert fail_data["status"] == "failed"
    assert "Analysis failed" in (fail_data["error"] or "")


# ==============================================================================
# PHASE 2: VNPay-Only Active Checkout Surface, Promo Waiver & Hardening Tests
# ==============================================================================


def test_vnpay_only_checkout_session_surface_and_bank_code_omission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /checkout-session/{id} exposes VNPay-only methods + full receipt fields, and bank_code=None omits vnp_BankCode."""
    import urllib.parse

    from integrity_checker.billing.vnpay import VNPAY_SANDBOX_TEST_CARDS, get_vnpay_service

    # Verify live-verified official VNPay sandbox error cards (#182-E4)
    assert VNPAY_SANDBOX_TEST_CARDS["insufficient_funds"]["card_number"] == "9704195798459170488"
    assert VNPAY_SANDBOX_TEST_CARDS["locked_card"]["card_number"] == "9704193370791314"

    client = TestClient(app)
    token, _ = _login_user(client, "user", "user123")
    headers = {"Authorization": f"Bearer {token}"}

    checkout = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly"},
        headers=headers,
    ).json()
    session_id = checkout["session_id"]

    # 1. GET /checkout-session/{id} advertises strictly ["vnpay"] and empty supported_card_brands
    #    with no bogus visa/4242 defaults and full receipt fields
    details_resp = client.get(f"/api/billing/checkout-session/{session_id}", headers=headers)
    assert details_resp.status_code == 200
    details = details_resp.json()
    assert details["supported_payment_methods"] == ["vnpay"]
    assert details["supported_card_brands"] == []
    assert details["status"] == "pending"
    assert details["payment_method"] == "vnpay"
    assert details["card_brand"] is None
    assert details["card_last4"] is None
    assert details["invoice_number"].startswith("INV-")
    for field in (
        "status",
        "payment_mode",
        "payment_method",
        "card_brand",
        "card_last4",
        "invoice_number",
        "vnp_txn_ref",
        "vnp_transaction_no",
        "vnp_bank_code",
        "vnp_card_type",
        "vnp_response_code",
        "completed_at",
        "created_at",
    ):
        assert field in details
    assert details["completed_at"] is None
    assert details["created_at"] is not None

    # 2. bank_code=None / omitted / empty string omits vnp_BankCode cleanly per VNPay v2.1.0 spec
    for body_payload in (
        {"session_id": session_id},
        {"session_id": session_id, "bank_code": None},
        {"session_id": session_id, "bank_code": "   "},
    ):
        url_resp = client.post(
            "/api/billing/vnpay/create-payment-url",
            json=body_payload,
            headers=headers,
        )
        assert url_resp.status_code == 200, url_resp.text
        vnp_data = url_resp.json()
        assert vnp_data["bank_code"] == ""
        assert "vnp_BankCode" not in vnp_data["vnp_params"]
        parsed_qs = urllib.parse.parse_qs(urllib.parse.urlsplit(vnp_data["payment_url"]).query)
        assert "vnp_BankCode" not in parsed_qs
        assert get_vnpay_service().verify_return_url(vnp_data["vnp_params"]).is_verified is True

    # 3. Valid explicit channels (VNBANK, INTCARD, TPBANK, etc.) still populate vnp_BankCode
    for code in ("VNBANK", "INTCARD", "TPBANK", "VIETCOMBANK"):
        r_ok = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": session_id, "bank_code": code},
            headers=headers,
        )
        assert r_ok.status_code == 200, r_ok.text
        assert r_ok.json()["vnp_params"]["vnp_BankCode"] == code

    # 4. Unsupported bank_code returns static HTTP 400 with ZERO reflection (#181-F5)
    malicious_bank = "EVILBANK_REFLECT_999"
    bad_bank = client.post(
        "/api/billing/vnpay/create-payment-url",
        json={"session_id": session_id, "bank_code": malicious_bank},
        headers=headers,
    )
    assert bad_bank.status_code == 400
    assert bad_bank.json()["detail"] == "Unsupported VNPay bank_code."
    assert malicious_bank not in bad_bank.text

    bad_sim_bank = client.post(
        "/api/billing/vnpay/sandbox-authorize",
        json={"session_id": session_id, "bank_code": malicious_bank, "payment_channel": "qr"},
        headers=headers,
    )
    assert bad_sim_bank.status_code == 400
    assert bad_sim_bank.json()["detail"] == "Unsupported VNPay bank_code."
    assert malicious_bank not in bad_sim_bank.text

    # 5. Disabled VNPay in production returns supported_payment_methods == []
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("VNPAY_HASH_SECRET", raising=False)
    monkeypatch.setenv("ALLOW_VNPAY_SANDBOX_IN_PROD", "false")
    monkeypatch.setenv("VNPAY_EXTERNAL_REDIRECT", "false")
    with patch("integrity_checker.api.routes.billing.is_test_runtime", return_value=False):
        dis_resp = client.get(f"/api/billing/checkout-session/{session_id}", headers=headers)
        assert dis_resp.status_code == 200
        assert dis_resp.json()["supported_payment_methods"] == []
        assert dis_resp.json()["supported_card_brands"] == []


def test_vnpay_promo_waiver_and_min_amount_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """VIP100 ($0) uses payment_method='promo_waiver' with card_last4=None, and VNPay rejects < 5,000 VND."""
    from integrity_checker.billing.vnpay import VNPayService

    client = TestClient(app)
    admin_token, _ = _login_user(client, "admin", "admin123")
    user_token, _ = _login_user(client, "user", "user123")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # Direct VNPayService minimum-amount guard (0 VND and 2,500 VND < 5,000 VND)
    svc = VNPayService()
    for low_usd in (0.0, -5.0, 0.10):
        with pytest.raises(ValueError, match="5,000 VND"):
            svc.build_payment_url(
                txn_ref="CITRA1VNP00000001",
                amount_usd=low_usd,
                order_info="Low amount check",
            )

    # Seed VIP100 (100% off Pro Monthly), TINY999 ($19.90 fixed off -> $0.10 = 2,500 VND), and CITRA2 (20% off)
    for promo_payload in (
        {
            "code": "VIP100",
            "discount_type": "percent",
            "discount_value": 100.0,
            "applicable_tiers": "pro",
            "applicable_cycles": "monthly",
        },
        {
            "code": "TINY999",
            "discount_type": "fixed",
            "discount_value": 19.90,
            "applicable_tiers": "pro",
            "applicable_cycles": "monthly",
        },
        {
            "code": "CITRA2",
            "discount_type": "percent",
            "discount_value": 20.0,
        },
    ):
        res_p = client.post("/api/billing/admin/promos", json=promo_payload, headers=admin_headers)
        assert res_p.status_code == 201, res_p.text

    # 1. Creating checkout directly with VIP100 sets promo_waiver + card_last4=None
    direct_waiver = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly", "promo_code": "VIP100"},
        headers=user_headers,
    )
    assert direct_waiver.status_code == 200
    direct_sid = direct_waiver.json()["session_id"]
    direct_details = client.get(
        f"/api/billing/checkout-session/{direct_sid}", headers=user_headers
    ).json()
    assert direct_details["payment_mode"] == "promo_waiver"
    assert direct_details["payment_method"] == "promo_waiver"
    assert direct_details["card_brand"] == "promo_waiver"
    assert direct_details["card_last4"] is None

    # VNPay create-payment-url MUST reject $0 promo_waiver with HTTP 400
    vnp_zero = client.post(
        "/api/billing/vnpay/create-payment-url",
        json={"session_id": direct_sid},
        headers=user_headers,
    )
    assert vnp_zero.status_code == 400
    assert (
        vnp_zero.json()["detail"]
        == "Transactions under 5,000 VND cannot be processed via VNPay. Complete activation directly for $0 promo waivers."
    )

    # 2. Applying VIP100 via /promo updates metadata, swapping to CITRA2 restores vnpay/None,
    #    and sub-5,000 VND (TINY999 -> $0.10 = 2,500 VND) is also rejected with HTTP 400
    paid_sid = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly"},
        headers=user_headers,
    ).json()["session_id"]

    # Apply TINY999 -> $0.10 (2,500 VND < 5,000 VND)
    tiny_resp = client.post(
        f"/api/billing/checkout-session/{paid_sid}/promo",
        json={"code": "TINY999"},
        headers=user_headers,
    )
    assert tiny_resp.status_code == 200
    assert tiny_resp.json()["amount_vnd"] == 2500
    vnp_tiny = client.post(
        "/api/billing/vnpay/create-payment-url",
        json={"session_id": paid_sid},
        headers=user_headers,
    )
    assert vnp_tiny.status_code == 400
    assert "5,000 VND" in vnp_tiny.json()["detail"]

    # Apply VIP100 -> $0 promo_waiver
    waiver_apply = client.post(
        f"/api/billing/checkout-session/{paid_sid}/promo",
        json={"code": "VIP100"},
        headers=user_headers,
    )
    assert waiver_apply.status_code == 200
    waiver_json = waiver_apply.json()
    assert waiver_json["payment_mode"] == "promo_waiver"
    assert waiver_json["payment_method"] == "promo_waiver"
    assert waiver_json["card_brand"] == "promo_waiver"
    assert waiver_json["card_last4"] is None

    # Swap to partial promo CITRA2 -> restores vnpay / None / None
    partial_swap = client.post(
        f"/api/billing/checkout-session/{paid_sid}/promo",
        json={"code": "CITRA2"},
        headers=user_headers,
    )
    assert partial_swap.status_code == 200
    partial_json = partial_swap.json()
    assert partial_json["payment_method"] == "vnpay"
    assert partial_json["card_brand"] is None
    assert partial_json["card_last4"] is None

    # Re-apply VIP100 and remove -> restores vnpay / None / None
    client.post(
        f"/api/billing/checkout-session/{paid_sid}/promo",
        json={"code": "VIP100"},
        headers=user_headers,
    )
    removed = client.post(
        f"/api/billing/checkout-session/{paid_sid}/promo",
        json={"code": ""},
        headers=user_headers,
    ).json()
    assert removed["payment_method"] == "vnpay"
    assert removed["card_brand"] is None
    assert removed["card_last4"] is None

    # Forged payment_method="promo_waiver" on a paid ($20) session must be rejected with HTTP 400
    forged_waiver_resp = client.post(
        "/api/billing/verify-session",
        json={"session_id": paid_sid, "payment_method": "promo_waiver"},
        headers=user_headers,
    )
    assert forged_waiver_resp.status_code == 400
    assert (
        forged_waiver_resp.json()["detail"]
        == "Promo waiver payment method requires a 100% discount promo code."
    )

    # 3. Completing $0 promo_waiver via POST /verify-session in production forces promo_waiver / None
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ALLOW_DEMO_CHECKOUT_IN_PROD", raising=False)
    with patch("integrity_checker.api.routes.billing.is_test_runtime", return_value=False):
        verified = client.post(
            "/api/billing/verify-session",
            json={
                "session_id": direct_sid,
                "payment_method": "promo_waiver",
                "card_brand": "promo_waiver",
            },
            headers=user_headers,
        )
        assert verified.status_code == 200, verified.text
        tx = verified.json()["transaction"]
        assert tx["status"] == "succeeded"
        assert tx["payment_mode"] == "promo_waiver"
        assert tx["payment_method"] == "promo_waiver"
        assert tx["card_brand"] == "promo_waiver"
        assert tx["card_last4"] is None


def test_vnpay_paid_callbacks_honor_expired_or_exhausted_promo_and_clear_bogus_card_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Paid VNPay ReturnURL & IPN honor promos that expired/exhausted mid-checkout (#183),
    store card_last4=None (never '2198' or '4242'), clear stale retry fields (#182-E6), and keep
    already-paid cs_vnp_pending_* verify-session idempotent in production ([X-VNPAY-01])."""
    from integrity_checker.billing.vnpay import VNPayService

    client = TestClient(app)
    admin_token, _ = _login_user(client, "admin", "admin123")
    user_token, user_data = _login_user(client, "user", "user123")
    teacher_token, _ = _login_user(client, "teacher", "teacher123")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    user_headers = {"Authorization": f"Bearer {user_token}"}
    teacher_headers = {"Authorization": f"Bearer {teacher_token}"}

    # Seed two promos that will expire / exhaust mid-checkout
    for code in ("LASTSLOT", "EXPIRING"):
        r = client.post(
            "/api/billing/admin/promos",
            json={
                "code": code,
                "discount_type": "percent",
                "discount_value": 20.0,
                "max_uses": 1,
                "max_uses_per_user": 1,
            },
            headers=admin_headers,
        )
        assert r.status_code == 201

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("FRONTEND_URL", "https://citra.io.vn")
    monkeypatch.setenv("VNPAY_TMN_CODE", "PRODTNM2")
    monkeypatch.setenv("VNPAY_HASH_SECRET", "ProdStrongVNPaySecretKey2026ForHardeningTest")
    monkeypatch.setenv("VNPAY_PAYMENT_URL", "https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html")
    monkeypatch.setenv("VNPAY_EXTERNAL_REDIRECT", "true")
    monkeypatch.delenv("ALLOW_DEMO_CHECKOUT_IN_PROD", raising=False)

    with patch("integrity_checker.api.routes.billing.is_test_runtime", return_value=False):
        # --- Path A: ReturnURL honors promo that hits max_uses mid-checkout + [X-VNPAY-01] ---
        sess_ret = client.post(
            "/api/billing/create-checkout-session",
            json={"plan_tier": "pro", "billing_cycle": "monthly", "promo_code": "LASTSLOT"},
            headers=user_headers,
        ).json()
        sid_ret = sess_ret["session_id"]
        assert sid_ret.startswith("cs_vnp_pending_")

        # Inject legacy bogus visa/4242 + stale failed VNPay fields onto pending row to test [X-VNPAY-02] & #182-E6
        db_s = get_session()
        try:
            row = (
                db_s.query(BillingTransaction)
                .filter(BillingTransaction.stripe_session_id == sid_ret)
                .one()
            )
            row.payment_method = "card"
            row.card_brand = "visa"
            row.card_last4 = "4242"
            row.status = "failed"
            row.vnp_txn_ref = "CITRA_STALE_REF_1"
            row.vnp_transaction_no = "15759050"
            row.vnp_card_type = "ATM"
            row.vnp_response_code = "79"
            db_s.commit()
        finally:
            db_s.close()

        # Retry via create-payment-url must clear stale fields + bogus visa/4242 + mint fresh txn_ref
        u_ret = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": sid_ret, "bank_code": "VIETCOMBANK"},
            headers=user_headers,
        )
        assert u_ret.status_code == 200, u_ret.text
        txn_ref_ret = u_ret.json()["vnp_txn_ref"]
        assert txn_ref_ret != "CITRA_STALE_REF_1"

        ret_details = client.get(
            f"/api/billing/checkout-session/{sid_ret}", headers=user_headers
        ).json()
        assert ret_details["status"] == "pending"
        assert ret_details["payment_method"] == "vnpay"
        assert ret_details["card_brand"] is None
        assert ret_details["card_last4"] is None
        assert ret_details["vnp_transaction_no"] is None
        assert ret_details["vnp_card_type"] is None
        assert ret_details["vnp_response_code"] is None

        # Exhaust LASTSLOT mid-checkout while user is on VNPay Gateway
        db_s = get_session()
        try:
            p = db_s.query(PromoCode).filter(PromoCode.code == "LASTSLOT").one()
            p.used_count = 1
            db_s.commit()
        finally:
            db_s.close()

        vnp_svc = VNPayService(is_prod_runtime=True)
        paid_ret_params = vnp_svc.build_signed_return_params(
            txn_ref=txn_ref_ret,
            amount_vnd=u_ret.json()["amount_vnd"],
            order_info=u_ret.json()["order_info"],
            bank_code="VIETCOMBANK",
            card_type="ATM",
            response_code="00",
        )
        verify_ret = client.post(
            "/api/billing/vnpay/verify-return",
            json={"session_id": sid_ret, "vnp_params": paid_ret_params},
            headers=user_headers,
        )
        assert verify_ret.status_code == 200, verify_ret.text
        ret_tx = verify_ret.json()["transaction"]
        assert ret_tx["status"] == "succeeded"
        assert ret_tx["payment_method"] == "vnpay"
        assert ret_tx["card_brand"] == "vietcombank"
        assert ret_tx["card_last4"] is None  # NEVER hardcoded "2198" or "4242"
        assert ret_tx["vnp_bank_code"] == "VIETCOMBANK"
        assert ret_tx["vnp_card_type"] == "ATM"

        # [X-VNPAY-01]: Refreshing plain ?session_id=cs_vnp_pending_* via POST /verify-session
        # in production returns HTTP 200 receipt idempotently (NOT HTTP 403!)
        refresh_verify = client.post(
            "/api/billing/verify-session",
            json={"session_id": sid_ret},
            headers=user_headers,
        )
        assert refresh_verify.status_code == 200, refresh_verify.text
        assert refresh_verify.json()["status"] == "succeeded"
        assert refresh_verify.json()["transaction"]["card_last4"] is None

        # GET /checkout-session/{sid_ret} also returns completed_at and full VNPay receipt metadata
        paid_details = client.get(
            f"/api/billing/checkout-session/{sid_ret}", headers=user_headers
        ).json()
        assert paid_details["status"] == "succeeded"
        assert paid_details["completed_at"] is not None
        assert paid_details["vnp_transaction_no"] == paid_ret_params["vnp_TransactionNo"]
        assert paid_details["vnp_bank_code"] == "VIETCOMBANK"
        assert paid_details["vnp_card_type"] == "ATM"
        assert paid_details["vnp_response_code"] == "00"

        # --- Path B: IPN honors promo that expired mid-checkout & sets card_last4=None ---
        sess_ipn = client.post(
            "/api/billing/create-checkout-session",
            json={"plan_tier": "ultra", "billing_cycle": "monthly", "promo_code": "EXPIRING"},
            headers=teacher_headers,
        ).json()
        sid_ipn = sess_ipn["session_id"]
        u_ipn = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": sid_ipn, "bank_code": "TECHCOMBANK"},
            headers=teacher_headers,
        ).json()

        # Unpaid cs_vnp_pending_* MUST STILL return 403 on verify-session in production
        unpaid_verify = client.post(
            "/api/billing/verify-session",
            json={"session_id": sid_ipn},
            headers=teacher_headers,
        )
        assert unpaid_verify.status_code == 403

        # Expire EXPIRING mid-checkout before VNPay IPN arrives
        db_s = get_session()
        try:
            p2 = db_s.query(PromoCode).filter(PromoCode.code == "EXPIRING").one()
            p2.expires_at = datetime.now(UTC) - timedelta(minutes=5)
            db_s.commit()
        finally:
            db_s.close()

        paid_ipn_params = vnp_svc.build_signed_return_params(
            txn_ref=u_ipn["vnp_txn_ref"],
            amount_vnd=u_ipn["amount_vnd"],
            order_info=u_ipn["order_info"],
            bank_code="TECHCOMBANK",
            card_type="ATM",
            response_code="00",
        )
        ipn_resp = client.get("/api/billing/vnpay/ipn", params=paid_ipn_params)
        assert ipn_resp.status_code == 200
        assert ipn_resp.json() == {"RspCode": "00", "Message": "Confirm Success"}

        ipn_details = client.get(
            f"/api/billing/checkout-session/{sid_ipn}", headers=teacher_headers
        ).json()
        assert ipn_details["status"] == "succeeded"
        assert ipn_details["payment_method"] == "vnpay"
        assert ipn_details["card_brand"] == "techcombank"
        assert ipn_details["card_last4"] is None

        # --- Path C: Non-00 ReturnURL & IPN clear legacy bogus card/visa/4242 ---
        sess_cancel = client.post(
            "/api/billing/create-checkout-session",
            json={"plan_tier": "pro", "billing_cycle": "monthly"},
            headers=user_headers,
        ).json()
        sid_cancel = sess_cancel["session_id"]
        u_cancel = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": sid_cancel, "bank_code": "NCB"},
            headers=user_headers,
        ).json()
        db_s = get_session()
        try:
            row_c = (
                db_s.query(BillingTransaction)
                .filter(BillingTransaction.stripe_session_id == sid_cancel)
                .one()
            )
            row_c.payment_method = "card"
            row_c.card_brand = "visa"
            row_c.card_last4 = "4242"
            db_s.commit()
        finally:
            db_s.close()

        cancel_params = vnp_svc.build_signed_return_params(
            txn_ref=u_cancel["vnp_txn_ref"],
            amount_vnd=u_cancel["amount_vnd"],
            order_info=u_cancel["order_info"],
            bank_code="NCB",
            card_type="ATM",
            response_code="24",
        )
        cancel_ret = client.post(
            "/api/billing/vnpay/verify-return",
            json={"session_id": sid_cancel, "vnp_params": cancel_params},
            headers=user_headers,
        )
        assert cancel_ret.status_code == 400
        cancel_details = client.get(
            f"/api/billing/checkout-session/{sid_cancel}", headers=user_headers
        ).json()
        assert cancel_details["status"] == "canceled"
        assert cancel_details["payment_method"] == "vnpay"
        assert cancel_details["card_brand"] is None
        assert cancel_details["card_last4"] is None
        assert cancel_details["vnp_response_code"] == "24"

        # Non-00 IPN (Code 79) also clears legacy bogus card/visa/4242
        sess_fail_ipn = client.post(
            "/api/billing/create-checkout-session",
            json={"plan_tier": "pro", "billing_cycle": "monthly"},
            headers=user_headers,
        ).json()
        sid_fail_ipn = sess_fail_ipn["session_id"]
        u_fail_ipn = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": sid_fail_ipn, "bank_code": "NCB"},
            headers=user_headers,
        ).json()
        db_s = get_session()
        try:
            row_f = (
                db_s.query(BillingTransaction)
                .filter(BillingTransaction.stripe_session_id == sid_fail_ipn)
                .one()
            )
            row_f.payment_method = "card"
            row_f.card_brand = "visa"
            row_f.card_last4 = "4242"
            db_s.commit()
        finally:
            db_s.close()

        fail_ipn_params = vnp_svc.build_signed_return_params(
            txn_ref=u_fail_ipn["vnp_txn_ref"],
            amount_vnd=u_fail_ipn["amount_vnd"],
            order_info=u_fail_ipn["order_info"],
            bank_code="NCB",
            card_type="ATM",
            response_code="79",
        )
        fail_ipn_resp = client.get("/api/billing/vnpay/ipn", params=fail_ipn_params)
        assert fail_ipn_resp.status_code == 200
        assert fail_ipn_resp.json() == {"RspCode": "00", "Message": "Confirm Success"}
        fail_ipn_details = client.get(
            f"/api/billing/checkout-session/{sid_fail_ipn}", headers=user_headers
        ).json()
        assert fail_ipn_details["status"] == "failed"
        assert fail_ipn_details["payment_method"] == "vnpay"
        assert fail_ipn_details["card_brand"] is None
        assert fail_ipn_details["card_last4"] is None
        assert fail_ipn_details["vnp_response_code"] == "79"

        # Verify pre-existing pre-deploy dirty rows (vnpay_pending & promo_waiver with legacy
        # card/visa/4242) serialize cleanly without VISA 4242, while genuine legacy stripe_demo
        # row (e.g. INV-0004 Mastercard 4444) remains 100% intact
        db_s = get_session()
        try:
            repo_s = Repository(db_s)
            repo_s.create_billing_transaction(
                user_id=user_data["id"],
                stripe_session_id="cs_vnp_pending_predeploy_dirty",
                plan_tier="pro",
                billing_cycle="monthly",
                amount_usd=20.0,
                status="pending",
                payment_mode="vnpay_pending",
                payment_method="card",
                card_brand="visa",
                card_last4="4242",
            )
            repo_s.create_billing_transaction(
                user_id=user_data["id"],
                stripe_session_id="cs_promo_waiver_predeploy_dirty",
                plan_tier="pro",
                billing_cycle="monthly",
                amount_usd=0.0,
                amount_vnd=0,
                status="pending",
                payment_mode="promo_waiver",
                payment_method="card",
                card_brand="visa",
                card_last4="4242",
            )
            repo_s.create_billing_transaction(
                user_id=user_data["id"],
                stripe_session_id="cs_test_legacy_inv0004",
                plan_tier="pro",
                billing_cycle="monthly",
                amount_usd=20.0,
                status="succeeded",
                payment_mode="stripe_demo",
                payment_method="card",
                card_brand="mastercard",
                card_last4="4444",
            )
            db_s.commit()
        finally:
            db_s.close()

        # Check GET /checkout-session/{id} normalization on both pre-deploy dirty rows
        dirty_vnp_details = client.get(
            "/api/billing/checkout-session/cs_vnp_pending_predeploy_dirty",
            headers=user_headers,
        ).json()
        assert dirty_vnp_details["payment_method"] == "vnpay"
        assert dirty_vnp_details["card_brand"] is None
        assert dirty_vnp_details["card_last4"] is None

        dirty_waiver_details = client.get(
            "/api/billing/checkout-session/cs_promo_waiver_predeploy_dirty",
            headers=user_headers,
        ).json()
        assert dirty_waiver_details["payment_method"] == "promo_waiver"
        assert dirty_waiver_details["card_brand"] == "promo_waiver"
        assert dirty_waiver_details["card_last4"] is None

        sub_resp = client.get("/api/billing/subscription", headers=user_headers)
        assert sub_resp.status_code == 200
        tx_by_sid = {t["stripe_session_id"]: t for t in sub_resp.json()["transactions"]}
        assert tx_by_sid["cs_vnp_pending_predeploy_dirty"]["payment_method"] == "vnpay"
        assert tx_by_sid["cs_vnp_pending_predeploy_dirty"]["card_brand"] is None
        assert tx_by_sid["cs_vnp_pending_predeploy_dirty"]["card_last4"] is None
        assert tx_by_sid["cs_promo_waiver_predeploy_dirty"]["payment_method"] == "promo_waiver"
        assert tx_by_sid["cs_promo_waiver_predeploy_dirty"]["card_brand"] == "promo_waiver"
        assert tx_by_sid["cs_promo_waiver_predeploy_dirty"]["card_last4"] is None
        assert tx_by_sid["cs_test_legacy_inv0004"]["payment_method"] == "card"
        assert tx_by_sid["cs_test_legacy_inv0004"]["card_brand"] == "mastercard"
        assert tx_by_sid["cs_test_legacy_inv0004"]["card_last4"] == "4444"


def test_vnpay_security_hardening_f2_f3_f4_f6(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify F2 (return_url control chars & path allowlist), F3 (rate limiter), F4 (ownership before session_id_hint), and F6 (no duplicate session_id)."""
    import urllib.parse

    from integrity_checker.api.routes import billing as billing_mod
    from integrity_checker.billing.vnpay import VNPayService, validate_vnpay_return_url

    monkeypatch.setenv("FRONTEND_URL", "https://citra.io.vn")

    # --- F2: validate_vnpay_return_url rejects ASCII control chars & arbitrary same-origin paths ---
    for bad_url in (
        "https://citra.io.vn/billing/success\t?session_id=cs_1",
        "\thttps://citra.io.vn/billing/success",
        "https://citra.io.vn/billing/success\x00",
        "https://citra.io.vn/billing/success\x7f",
        "https://citra.io.vn/billing/success\r\nSet-Cookie: a=b",
        "https://citra.io.vn/arbitrary-path",
        "https://citra.io.vn/billing/checkout?session_id=cs_1",
        "https://citra.io.vn/billing/success/../admin",
        "https://citra.io.vn//billing/success",
        "/arbitrary-path",
    ):
        with pytest.raises(ValueError):
            validate_vnpay_return_url(bad_url, frontend_url="https://citra.io.vn")

    for good_url in (
        "https://citra.io.vn/billing/success",
        "https://citra.io.vn/billing/success?session_id=cs_vnp_pending_abc",
        "https://citra.io.vn/billing/success/",
        "https://citra.io.vn/api/billing/vnpay/return",
        "https://citra.io.vn/api/billing/vnpay/return?session_id=cs_vnp_pending_abc",
        "/billing/success?session_id=cs_vnp_pending_abc",
    ):
        assert validate_vnpay_return_url(good_url, frontend_url="https://citra.io.vn")

    client = TestClient(app)
    alice_token, _ = _login_user(client, "user", "user123")
    bob_token, _ = _login_user(client, "teacher", "teacher123")
    alice_headers = {"Authorization": f"Bearer {alice_token}"}
    bob_headers = {"Authorization": f"Bearer {bob_token}"}

    sid_alice = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly"},
        headers=alice_headers,
    ).json()["session_id"]

    # F2 via HTTP endpoint: arbitrary same-origin path and leading/trailing/embedded control chars rejected with 400
    for bad_http_url in (
        "https://citra.io.vn/arbitrary-path",
        "https://citra.io.vn/billing/success\t?x=1",
        "\thttps://citra.io.vn/billing/success",
        "https://citra.io.vn/billing/success\t",
        "https://citra.io.vn/billing/success\r\n",
        "\r\nhttps://citra.io.vn/billing/success",
        "\t",
        "https://citra.io.vn/billing/success\x00",
    ):
        r_f2 = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": sid_alice, "return_url": bad_http_url},
            headers=alice_headers,
        )
        assert r_f2.status_code == 400, f"Expected 400 for return_url={bad_http_url!r}"
        assert r_f2.json()["detail"] == "Invalid or untrusted VNPay return_url."

    # Also verify direct VNPayService.build_payment_url rejects leading/trailing control chars
    direct_vnp = VNPayService()
    for bad_svc_url in ("\thttps://citra.io.vn/billing/success", "https://citra.io.vn/billing/success\r\n", "\t"):
        with pytest.raises(ValueError):
            direct_vnp.build_payment_url(
                txn_ref="CITRA1VNPCTRL0001",
                amount_usd=20.0,
                order_info="Control char check",
                return_url=bad_svc_url,
            )

    url_alice = client.post(
        "/api/billing/vnpay/create-payment-url",
        json={"session_id": sid_alice, "bank_code": "NCB"},
        headers=alice_headers,
    )
    assert url_alice.status_code == 200
    u_data = url_alice.json()

    # --- F4: Ownership check (403) executes BEFORE session_id_hint mismatch (400) ---
    vnp_svc = VNPayService()
    signed_alice = vnp_svc.build_signed_return_params(
        txn_ref=u_data["vnp_txn_ref"],
        amount_vnd=u_data["amount_vnd"],
        order_info=u_data["order_info"],
        bank_code="NCB",
        card_type="ATM",
        response_code="00",
    )
    bob_replay_wrong_hint = client.post(
        "/api/billing/vnpay/verify-return",
        json={"session_id": "cs_wrong_hint_from_bob", "vnp_params": signed_alice},
        headers=bob_headers,
    )
    assert bob_replay_wrong_hint.status_code == 403

    alice_wrong_hint = client.post(
        "/api/billing/vnpay/verify-return",
        json={"session_id": "cs_wrong_hint_from_alice", "vnp_params": signed_alice},
        headers=alice_headers,
    )
    assert alice_wrong_hint.status_code == 400

    # --- F6: GET /api/billing/vnpay/return does not prepend duplicate session_id ---
    params_with_sid = {"session_id": sid_alice, **signed_alice}
    ret_with_sid = client.get(
        "/api/billing/vnpay/return",
        params=params_with_sid,
        follow_redirects=False,
    )
    assert ret_with_sid.status_code == 302
    loc_with_sid = ret_with_sid.headers["location"]
    qs_with_sid = urllib.parse.parse_qs(urllib.parse.urlsplit(loc_with_sid).query)
    assert qs_with_sid["session_id"] == [sid_alice]

    # Without session_id in incoming query, GET /vnpay/return injects it exactly once
    ret_without_sid = client.get(
        "/api/billing/vnpay/return",
        params=signed_alice,
        follow_redirects=False,
    )
    assert ret_without_sid.status_code == 302
    loc_without_sid = ret_without_sid.headers["location"]
    qs_without_sid = urllib.parse.parse_qs(urllib.parse.urlsplit(loc_without_sid).query)
    assert qs_without_sid["session_id"] == [sid_alice]

    # --- F3: Per-user rate limiter (20/min) on POST /vnpay/create-payment-url ---
    sid_rl = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly"},
        headers=bob_headers,
    ).json()["session_id"]
    sid_alice_2 = client.post(
        "/api/billing/create-checkout-session",
        json={"plan_tier": "pro", "billing_cycle": "monthly"},
        headers=alice_headers,
    ).json()["session_id"]

    billing_mod._vnpay_url_limiter.clear_all()
    billing_mod._vnpay_url_limiter.enforce_in_tests = True
    try:
        for _ in range(20):
            r_ok = client.post(
                "/api/billing/vnpay/create-payment-url",
                json={"session_id": sid_rl},
                headers=bob_headers,
            )
            assert r_ok.status_code == 200
        r_429 = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": sid_rl},
            headers=bob_headers,
        )
        assert r_429.status_code == 429

        # Different user (Alice) is NOT affected by Bob's per-user rate limit bucket
        r_alice_ok = client.post(
            "/api/billing/vnpay/create-payment-url",
            json={"session_id": sid_alice_2},
            headers=alice_headers,
        )
        assert r_alice_ok.status_code == 200
    finally:
        billing_mod._vnpay_url_limiter.clear_all()
        billing_mod._vnpay_url_limiter.enforce_in_tests = False






