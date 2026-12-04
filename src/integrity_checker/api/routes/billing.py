"""Billing & Subscription routes — Plans catalog, Stripe Checkout, VNPay Gateway v2.1.0, Promo Codes & Admin Management."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
import urllib.parse
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from integrity_checker.api.deps import (
    get_current_user,
    get_current_user_optional,
    get_db,
    require_admin,
)
from integrity_checker.api.routes.auth import (
    _extract_client_ip,
    _SlidingWindowRateLimiter,
    _to_response_dict,
)
from integrity_checker.billing.plans import (
    BILLING_CYCLES,
    PLAN_CATALOG,
    PLAN_TIERS,
    ensure_user_quota_current,
    get_plan_catalog_list,
    get_plan_policy,
    get_user_subscription_summary,
)
from integrity_checker.billing.vnpay import (
    VNPAY_MIN_AMOUNT_VND,
    VNPAY_SANDBOX_TEST_CARDS,
    VNPAY_SUPPORTED_BANKS,
    VNPAY_VALID_BANK_CODES,
    VNPAY_VERSION,
    IpnFailChecksum,
    IpnInvalidAmount,
    IpnOrderAlreadyConfirmed,
    IpnOrderNotFound,
    IpnSuccess,
    IpnUnknownError,
    VNPayService,
    get_vnpay_response_message,
    get_vnpay_runtime_status,
    is_simulated_sandbox_allowed_in_prod,
    is_vnpay_sandbox_url,
    validate_vnpay_production_secret,
    validate_vnpay_return_url,
)
from integrity_checker.config import get_settings, is_test_runtime
from integrity_checker.db.models import BillingTransaction, PromoCode, User
from integrity_checker.db.repository import Repository

logger = logging.getLogger(__name__)

router = APIRouter()

_PROMO_REDEMPTION_LOCK = threading.Lock()
_promo_validate_limiter = _SlidingWindowRateLimiter(max_attempts=20, window_seconds=60.0)
_checkout_create_limiter = _SlidingWindowRateLimiter(max_attempts=15, window_seconds=60.0)
_vnpay_url_limiter = _SlidingWindowRateLimiter(max_attempts=20, window_seconds=60.0)

PROMO_CODE_RE = re.compile(r"^[A-Z0-9]{4,16}$")
VALID_PAYMENT_METHODS = ("card", "apple_pay", "google_pay", "vnpay", "promo_waiver")
VALID_CARD_BRANDS = (
    "visa",
    "mastercard",
    "amex",
    "jcb",
    "discover",
    "apple_pay",
    "google_pay",
    "promo_waiver",
    "vnpay",
    "vnpay_qr",
    "vnpay_vnbank",
    "vnpay_intcard",
    "ncb",
    "vietcombank",
    "techcombank",
    "bidv",
    "vietinbank",
    "mbbank",
    "acb",
    "vpbank",
    "tpbank",
    "agribank",
)
VALID_DISCOUNT_TYPES = ("percent", "fixed")
VALID_APPLICABLE_TIERS = ("all", "pro", "ultra")
VALID_APPLICABLE_CYCLES = ("all", "monthly", "annual")


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


# ---------- Schemas ----------


class CreateCheckoutSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_tier: str = Field(..., max_length=20, description="Target tier: 'pro' or 'ultra'")
    billing_cycle: str = Field(default="monthly", max_length=20, description="'monthly' or 'annual'")
    force_demo: bool = Field(default=False, description="Force built-in Stripe demo sandbox")
    promo_code: str | None = Field(default=None, max_length=16, description="Optional 4-16 char promo code")


class ValidatePromoCodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=1, max_length=16, description="4-16 character promo code")
    plan_tier: str = Field(default="pro", max_length=20, description="'pro' or 'ultra'")
    billing_cycle: str = Field(default="annual", max_length=20, description="'monthly' or 'annual'")


class ApplySessionPromoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(
        default=None,
        max_length=16,
        description="4-16 character promo code to apply, or empty/null to remove",
    )


class VerifyCheckoutSessionRequest(BaseModel):
    """PCI-DSS compliant verification payload — strictly forbids raw PAN/CVV fields."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(..., min_length=5, max_length=120)
    payment_method: str = Field(default="card", max_length=30)
    card_last4: str | None = Field(default=None, max_length=4)
    card_brand: str | None = Field(default=None, max_length=20)
    billing_country: str = Field(default="VN", max_length=10)
    billing_zip: str | None = Field(default=None, max_length=20)
    promo_code: str | None = Field(default=None, max_length=16)

    @field_validator("payment_method")
    @classmethod
    def _validate_payment_method(cls, v: str) -> str:
        normalized = (v or "card").strip().lower()
        if normalized not in VALID_PAYMENT_METHODS:
            raise ValueError(f"Invalid payment_method. Must be one of {VALID_PAYMENT_METHODS}.")
        return normalized

    @field_validator("card_last4")
    @classmethod
    def _validate_card_last4(cls, v: str | None) -> str | None:
        if v is None:
            return None
        raw = v.strip().upper()
        if not raw:
            return None
        if len(raw) > 4:
            raise ValueError("PCI-DSS violation: Only last 4 digits of card may be sent.")
        if raw in ("VNQR", "QR00", "FREE"):
            return raw
        digits = "".join(ch for ch in raw if ch.isdigit())
        if len(digits) > 4:
            raise ValueError("PCI-DSS violation: Only last 4 digits of card may be sent.")
        return digits if len(digits) == 4 else None


class CreateVNPayPaymentUrlRequest(BaseModel):
    """Request payload to build a cryptographically signed VNPay v2.1.0 Payment URL."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(..., min_length=5, max_length=120)
    bank_code: str | None = Field(
        default=None,
        max_length=32,
        description=(
            "Optional VNPay bank/channel code (None omits vnp_BankCode so VNPay displays "
            "all channels enabled on the merchant terminal): VNBANK, INTCARD, NCB, VIETCOMBANK, etc."
        ),
    )
    locale: str = Field(default="vn", max_length=5, description="'vn' or 'en'")
    return_url: str | None = Field(default=None, max_length=500)


class VNPaySandboxAuthorizeRequest(BaseModel):
    """Interactive VNPay v2.1.0 Sandbox authorization request (simulates NCB ATM / VNPAY-QR)."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(..., min_length=5, max_length=120)
    bank_code: str = Field(default="NCB", max_length=32)
    payment_channel: str = Field(default="atm", max_length=20, description="'atm', 'qr', or 'intcard'")
    card_number: str | None = Field(default=None, max_length=32)
    card_holder: str | None = Field(default=None, max_length=80)
    issue_date: str | None = Field(default=None, max_length=10)
    otp_code: str | None = Field(default=None, max_length=10)
    simulate_response_code: str | None = Field(default=None, max_length=10)


class VNPayVerifyReturnRequest(BaseModel):
    """Payload containing VNPay ReturnURL query parameters to verify via HMAC-SHA512."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, max_length=120)
    vnp_params: dict[str, Any] = Field(...)

    @field_validator("vnp_params")
    @classmethod
    def _validate_vnp_params_bounds(cls, v: dict[str, Any]) -> dict[str, Any]:
        if not v:
            raise ValueError("vnp_params must not be empty.")
        if len(v) > 50:
            raise ValueError("vnp_params exceeds maximum allowed parameter count (50).")
        for k, val in v.items():
            if len(str(k)) > 64:
                raise ValueError("vnp_params key exceeds maximum length (64).")
            if val is not None and len(str(val)) > 512:
                raise ValueError("vnp_params value exceeds maximum length (512).")
        return v


class CancelSubscriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    immediate: bool = Field(
        default=False,
        description="If True, immediately downgrade to basic; otherwise cancel at period end.",
    )


class PromoCodeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(
        default=None,
        max_length=16,
        description="4-16 character uppercase alphanumeric code (auto-generated if omitted)",
    )
    description: str | None = Field(default=None, max_length=255)
    discount_type: str = Field(default="percent", max_length=20, description="'percent' or 'fixed'")
    discount_value: float = Field(..., gt=0)
    max_discount_usd: float | None = Field(default=None, ge=0)
    min_amount_usd: float = Field(default=0.0, ge=0)
    applicable_tiers: str = Field(default="all", max_length=20, description="'all', 'pro', or 'ultra'")
    applicable_cycles: str = Field(default="all", max_length=20, description="'all', 'monthly', or 'annual'")
    max_uses: int | None = Field(default=None, ge=1)
    max_uses_per_user: int = Field(default=1, ge=1, le=100)
    is_active: bool = Field(default=True)
    expires_at: datetime | None = Field(default=None)


class PromoCodeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(default=None, max_length=255)
    discount_type: str | None = Field(default=None, max_length=20)
    discount_value: float | None = Field(default=None, gt=0)
    max_discount_usd: float | None = Field(default=None, ge=0)
    min_amount_usd: float | None = Field(default=None, ge=0)
    applicable_tiers: str | None = Field(default=None, max_length=20)
    applicable_cycles: str | None = Field(default=None, max_length=20)
    max_uses: int | None = Field(default=None, ge=1)
    max_uses_per_user: int | None = Field(default=None, ge=1, le=100)
    is_active: bool | None = Field(default=None)
    expires_at: datetime | None = Field(default=None)


# ---------- Helpers ----------


def _serialize_promo(promo: PromoCode) -> dict[str, Any]:
    now = datetime.now(UTC)
    expires_at = _ensure_utc(promo.expires_at)
    is_expired = bool(expires_at is not None and now >= expires_at)
    is_exhausted = bool(
        promo.max_uses is not None and int(promo.used_count or 0) >= int(promo.max_uses)
    )
    effective_status = (
        "inactive"
        if not bool(promo.is_active)
        else "expired"
        if is_expired
        else "exhausted"
        if is_exhausted
        else "active"
    )
    return {
        "id": promo.id,
        "code": promo.code,
        "description": promo.description,
        "discount_type": promo.discount_type,
        "discount_value": float(promo.discount_value),
        "max_discount_usd": float(promo.max_discount_usd) if promo.max_discount_usd is not None else None,
        "min_amount_usd": float(promo.min_amount_usd or 0.0),
        "applicable_tiers": promo.applicable_tiers or "all",
        "applicable_cycles": promo.applicable_cycles or "all",
        "max_uses": promo.max_uses,
        "max_uses_per_user": int(promo.max_uses_per_user or 1),
        "used_count": int(promo.used_count or 0),
        "is_active": bool(promo.is_active),
        "is_expired": is_expired,
        "is_exhausted": is_exhausted,
        "effective_status": effective_status,
        "expires_at": expires_at.isoformat() if expires_at else None,
        "created_by": promo.created_by,
        "created_at": (
            created_dt.isoformat()
            if (created_dt := _ensure_utc(promo.created_at)) is not None
            else None
        ),
        "updated_at": (
            updated_dt.isoformat()
            if (updated_dt := _ensure_utc(promo.updated_at)) is not None
            else None
        ),
    }


def _validate_and_calculate_promo(
    repo: Repository,
    raw_code: str,
    user_id: int,
    plan_tier: str,
    billing_cycle: str,
    subtotal_usd: float,
    current_tx_id: int | None = None,
) -> tuple[PromoCode, float, float]:
    """Validate a 4-16 char promo code against all business rules and return (promo, discount_usd, final_amount_usd)."""
    normalized = (raw_code or "").strip().upper()
    if not PROMO_CODE_RE.match(normalized):
        raise HTTPException(
            status_code=400,
            detail="Promo code must be 4-16 uppercase alphanumeric characters (A-Z, 0-9).",
        )

    promo = repo.get_promo_code_by_code(normalized)
    if not promo:
        raise HTTPException(
            status_code=404,
            detail=f"Promo code '{normalized}' was not found.",
        )

    if not bool(promo.is_active):
        raise HTTPException(
            status_code=400,
            detail=f"Promo code '{normalized}' is currently inactive.",
        )

    now = datetime.now(UTC)
    expires_at = _ensure_utc(promo.expires_at)
    if expires_at is not None and now >= expires_at:
        raise HTTPException(
            status_code=400,
            detail=f"Promo code '{normalized}' has expired.",
        )

    allowed_tier = (promo.applicable_tiers or "all").lower()
    if allowed_tier != "all" and allowed_tier != plan_tier.lower():
        raise HTTPException(
            status_code=400,
            detail=f"Promo code '{normalized}' is only valid for the CITRA {allowed_tier.capitalize()} plan.",
        )

    allowed_cycle = (promo.applicable_cycles or "all").lower()
    if allowed_cycle != "all" and allowed_cycle != billing_cycle.lower():
        raise HTTPException(
            status_code=400,
            detail=f"Promo code '{normalized}' is only valid for {allowed_cycle} billing.",
        )

    min_amount = float(promo.min_amount_usd or 0.0)
    if subtotal_usd < min_amount:
        raise HTTPException(
            status_code=400,
            detail=f"Promo code '{normalized}' requires a minimum order of ${min_amount:.2f} USD.",
        )

    # Check if already redeemed on this exact transaction (idempotent re-verify)
    already_redeemed_on_tx = (
        current_tx_id is not None
        and repo.get_promo_redemption_by_tx(promo.id, current_tx_id) is not None
    )

    if not already_redeemed_on_tx:
        if promo.max_uses is not None and int(promo.used_count or 0) >= int(promo.max_uses):
            raise HTTPException(
                status_code=400,
                detail=f"Promo code '{normalized}' has reached its maximum redemption limit ({promo.max_uses}).",
            )

        user_uses = repo.count_user_promo_redemptions(promo.id, user_id)
        max_per_user = max(1, int(promo.max_uses_per_user or 1))
        if user_uses >= max_per_user:
            raise HTTPException(
                status_code=400,
                detail=f"You have already used promo code '{normalized}' ({user_uses}/{max_per_user} limit).",
            )

    if promo.discount_type == "percent":
        raw_discount = round(subtotal_usd * (float(promo.discount_value) / 100.0), 2)
        if promo.max_discount_usd is not None and float(promo.max_discount_usd) > 0:
            raw_discount = min(raw_discount, round(float(promo.max_discount_usd), 2))
    else:
        raw_discount = round(float(promo.discount_value), 2)

    discount_usd = round(min(subtotal_usd, max(0.0, raw_discount)), 2)
    final_amount_usd = round(max(0.0, subtotal_usd - discount_usd), 2)
    return promo, discount_usd, final_amount_usd


def _normalize_serialized_payment_fields(
    tx: BillingTransaction,
) -> tuple[str, str | None, str | None]:
    """Normalize impossible legacy defaults (card/visa/4242) on pre-deploy VNPay & promo_waiver rows
    while preserving genuine legacy card/wallet rows (e.g. stripe_demo INV-0004 Mastercard 4444)."""
    mode = (tx.payment_mode or "").strip().lower()
    raw_method = (getattr(tx, "payment_method", None) or "").strip().lower()
    card_brand = tx.card_brand
    card_last4 = tx.card_last4

    if mode == "promo_waiver":
        if card_brand == "visa" and card_last4 == "4242":
            return "promo_waiver", "promo_waiver", None
        if card_last4 == "FREE":
            return "promo_waiver", card_brand or "promo_waiver", None
        return "promo_waiver", card_brand or "promo_waiver", card_last4

    if mode.startswith("vnpay_"):
        if raw_method in ("", "card") and card_brand == "visa" and card_last4 == "4242":
            return "vnpay", None, None
        return "vnpay", card_brand, card_last4

    return raw_method or "card", card_brand, card_last4


def _serialize_transaction(tx: BillingTransaction) -> dict[str, Any]:
    policy = get_plan_policy(tx.plan_tier)
    subtotal = float(tx.subtotal_usd if tx.subtotal_usd and tx.subtotal_usd > 0 else tx.amount_usd)
    discount = float(tx.discount_usd or 0.0)
    vnpay = VNPayService()
    amount_vnd = (
        int(raw_tx_vnd)
        if (raw_tx_vnd := getattr(tx, "amount_vnd", None)) is not None
        else vnpay.usd_to_vnd(float(tx.amount_usd))
    )
    resolved_method, resolved_brand, resolved_last4 = _normalize_serialized_payment_fields(tx)
    return {
        "id": tx.id,
        "user_id": tx.user_id,
        "stripe_session_id": tx.stripe_session_id,
        "stripe_payment_intent_id": tx.stripe_payment_intent_id,
        "plan_tier": tx.plan_tier,
        "plan_name": policy.name,
        "billing_cycle": tx.billing_cycle,
        "subtotal_usd": round(subtotal, 2),
        "discount_usd": round(discount, 2),
        "promo_code": tx.promo_code,
        "amount_usd": round(float(tx.amount_usd), 2),
        "amount_vnd": amount_vnd,
        "currency": tx.currency,
        "status": tx.status,
        "payment_mode": tx.payment_mode,
        "payment_method": resolved_method,
        "card_brand": resolved_brand,
        "card_last4": resolved_last4,
        "invoice_number": f"INV-{int(tx.id):04d}" if tx.id is not None else None,
        "billing_country": getattr(tx, "billing_country", None) or "VN",
        "billing_zip": getattr(tx, "billing_zip", None),
        "vnp_txn_ref": getattr(tx, "vnp_txn_ref", None),
        "vnp_transaction_no": getattr(tx, "vnp_transaction_no", None),
        "vnp_bank_code": getattr(tx, "vnp_bank_code", None),
        "vnp_card_type": getattr(tx, "vnp_card_type", None),
        "vnp_response_code": getattr(tx, "vnp_response_code", None),
        "created_at": tx.created_at.isoformat() if tx.created_at else None,
        "paid_at": tx.paid_at.isoformat() if tx.paid_at else None,
    }


def _build_checkout_session_details(
    repo: Repository, tx: BillingTransaction, customer_user: User
) -> dict[str, Any]:
    policy = get_plan_policy(tx.plan_tier)
    is_prod_rt = _is_production_runtime()
    vnpay = VNPayService(is_prod_runtime=is_prod_rt)
    vnpay_status = get_vnpay_runtime_status(vnpay, is_prod_override=is_prod_rt)
    vnpay_enabled = bool(vnpay_status["enabled"])
    vnpay_mode = str(vnpay_status["mode"])
    monthly_equiv = (
        policy.annual_monthly_equiv_usd
        if tx.billing_cycle == "annual"
        else policy.monthly_price_usd
    )
    savings_usd = policy.annual_savings_usd if tx.billing_cycle == "annual" else 0
    subtotal_usd = float(
        tx.subtotal_usd
        if tx.subtotal_usd is not None and tx.subtotal_usd > 0
        else (policy.annual_price_usd if tx.billing_cycle == "annual" else policy.monthly_price_usd)
    )
    discount_usd = float(tx.discount_usd or 0.0)
    amount_usd = round(float(tx.amount_usd), 2)
    subtotal_vnd = vnpay.usd_to_vnd(subtotal_usd)
    discount_vnd = vnpay.usd_to_vnd(discount_usd)
    amount_vnd = vnpay.usd_to_vnd(amount_usd)

    promo_details = None
    if tx.promo_code:
        promo_obj = repo.get_promo_code_by_code(tx.promo_code)
        if promo_obj:
            promo_details = {
                "code": promo_obj.code,
                "description": promo_obj.description,
                "discount_type": promo_obj.discount_type,
                "discount_value": float(promo_obj.discount_value),
                "max_discount_usd": float(promo_obj.max_discount_usd)
                if promo_obj.max_discount_usd is not None
                else None,
                "discount_usd": round(discount_usd, 2),
            }

    supported_methods = ["vnpay"] if vnpay_enabled else []
    resolved_payment_method, resolved_card_brand, resolved_card_last4 = (
        _normalize_serialized_payment_fields(tx)
    )
    paid_at_iso = tx.paid_at.isoformat() if tx.paid_at else None
    return {
        "session_id": tx.stripe_session_id,
        "status": tx.status,
        "payment_mode": tx.payment_mode,
        "payment_method": resolved_payment_method,
        "card_brand": resolved_card_brand,
        "card_last4": resolved_card_last4,
        "invoice_number": f"INV-{int(tx.id):04d}" if tx.id is not None else None,
        "vnp_txn_ref": getattr(tx, "vnp_txn_ref", None),
        "vnp_transaction_no": getattr(tx, "vnp_transaction_no", None),
        "vnp_bank_code": getattr(tx, "vnp_bank_code", None),
        "vnp_card_type": getattr(tx, "vnp_card_type", None),
        "vnp_response_code": getattr(tx, "vnp_response_code", None),
        "created_at": tx.created_at.isoformat() if tx.created_at else None,
        "paid_at": paid_at_iso,
        "completed_at": paid_at_iso,
        "merchant_name": "CITRA (SourceLogic) Inc.",
        "customer_email": customer_user.email or f"{customer_user.username}@citra.edu.vn",
        "customer_name": customer_user.full_name or customer_user.username,
        "plan_tier": tx.plan_tier,
        "plan_name": f"CITRA {policy.name}",
        "billing_cycle": tx.billing_cycle,
        "subtotal_usd": round(subtotal_usd, 2),
        "discount_usd": round(discount_usd, 2),
        "promo_code": tx.promo_code,
        "promo_details": promo_details,
        "amount_usd": amount_usd,
        "subtotal_vnd": subtotal_vnd,
        "discount_vnd": discount_vnd,
        "amount_vnd": amount_vnd,
        "usd_to_vnd_rate": vnpay.usd_to_vnd_rate,
        "monthly_equivalent_usd": monthly_equiv,
        "annual_savings_usd": savings_usd,
        "currency": tx.currency,
        "supported_payment_methods": supported_methods,
        "supported_card_brands": [],
        "vnpay_enabled": vnpay_enabled,
        "vnpay_mode": vnpay_mode,
        "vnpay": {
            "enabled": vnpay_enabled,
            "mode": vnpay_mode,
            "version": VNPAY_VERSION,
            "tmn_code": vnpay.tmn_code,
            "curr_code": "VND",
            "usd_to_vnd_rate": vnpay.usd_to_vnd_rate,
            "subtotal_vnd": subtotal_vnd,
            "discount_vnd": discount_vnd,
            "amount_vnd": amount_vnd,
            "vnp_amount": amount_vnd * 100,
            "vnp_txn_ref": getattr(tx, "vnp_txn_ref", None),
            "external_redirect": vnpay.external_redirect,
            "supported_banks": list(VNPAY_SUPPORTED_BANKS),
            "sandbox_test_cards": (
                VNPAY_SANDBOX_TEST_CARDS if vnpay_mode == "simulated_sandbox" else {}
            ),
        },
        "features_en": list(policy.features_en[:6]),
        "features_vi": list(policy.features_vi[:6]),
    }


# ---------- Public & Customer Endpoints ----------


@router.get("/plans")
def list_billing_plans(
    current_user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return full 3-tier pricing catalog (Basic, Pro, Ultra) and current user subscription if logged in."""
    current_sub = None
    if current_user is not None:
        if ensure_user_quota_current(current_user):
            db.commit()
        current_sub = get_user_subscription_summary(current_user)

    return {
        "plans": get_plan_catalog_list(),
        "current_subscription": current_sub,
    }


@router.get("/subscription")
def get_my_subscription(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return authenticated user's current subscription, quota usage, and billing history."""
    repo = Repository(db)
    if ensure_user_quota_current(current_user):
        repo.commit()

    txs = repo.list_billing_transactions_for_user(current_user.id, limit=30)
    return {
        "subscription": get_user_subscription_summary(current_user),
        "transactions": [_serialize_transaction(t) for t in txs],
    }


@router.post("/promo/validate")
def validate_promo_code_endpoint(
    request: ValidatePromoCodeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Validate a 4-16 character promo code for a target plan & billing cycle and return discount breakdown."""
    _promo_validate_limiter.hit(f"promo:user:{current_user.id}")
    tier = request.plan_tier.strip().lower()
    cycle = request.billing_cycle.strip().lower()
    if tier not in PLAN_TIERS or tier == "basic":
        raise HTTPException(status_code=400, detail="Invalid paid plan_tier. Must be 'pro' or 'ultra'.")
    if cycle not in BILLING_CYCLES:
        raise HTTPException(status_code=400, detail="Invalid billing_cycle. Must be 'monthly' or 'annual'.")

    policy = PLAN_CATALOG[tier]
    subtotal_usd = float(policy.annual_price_usd if cycle == "annual" else policy.monthly_price_usd)
    repo = Repository(db)
    promo, discount_usd, final_amount_usd = _validate_and_calculate_promo(
        repo=repo,
        raw_code=request.code,
        user_id=current_user.id,
        plan_tier=tier,
        billing_cycle=cycle,
        subtotal_usd=subtotal_usd,
    )
    return {
        "valid": True,
        "code": promo.code,
        "description": promo.description,
        "discount_type": promo.discount_type,
        "discount_value": float(promo.discount_value),
        "max_discount_usd": float(promo.max_discount_usd) if promo.max_discount_usd is not None else None,
        "subtotal_usd": round(subtotal_usd, 2),
        "discount_usd": round(discount_usd, 2),
        "final_amount_usd": round(final_amount_usd, 2),
    }


@router.post("/create-checkout-session")
def create_checkout_session(
    request: CreateCheckoutSessionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a Stripe Checkout Session (Real Stripe Test Mode if configured, else Built-in Stripe Demo Sandbox)."""
    _checkout_create_limiter.hit(f"checkout:user:{current_user.id}")
    tier = request.plan_tier.strip().lower()
    cycle = request.billing_cycle.strip().lower()

    if tier not in PLAN_TIERS or tier == "basic":
        raise HTTPException(
            status_code=400,
            detail="Invalid paid plan_tier. Must be 'pro' or 'ultra'.",
        )
    if cycle not in BILLING_CYCLES:
        raise HTTPException(
            status_code=400,
            detail="Invalid billing_cycle. Must be 'monthly' or 'annual'.",
        )

    policy = PLAN_CATALOG[tier]
    subtotal_usd = float(
        policy.annual_price_usd if cycle == "annual" else policy.monthly_price_usd
    )
    discount_usd = 0.0
    amount_usd = subtotal_usd
    applied_promo_code: str | None = None

    repo = Repository(db)
    if request.promo_code and request.promo_code.strip():
        promo, discount_usd, amount_usd = _validate_and_calculate_promo(
            repo=repo,
            raw_code=request.promo_code,
            user_id=current_user.id,
            plan_tier=tier,
            billing_cycle=cycle,
            subtotal_usd=subtotal_usd,
        )
        applied_promo_code = promo.code

    stripe_secret = os.getenv("STRIPE_SECRET_KEY", "").strip()
    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    is_prod = _is_production_runtime()
    vnpay_status = get_vnpay_runtime_status(is_prod_override=is_prod)
    vnpay_enabled = bool(vnpay_status["enabled"])
    vnpay_mode = str(vnpay_status["mode"])
    allow_demo_in_prod = os.getenv("ALLOW_DEMO_CHECKOUT_IN_PROD", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )

    if is_prod and not allow_demo_in_prod and request.force_demo and amount_usd > 0:
        raise HTTPException(
            status_code=403,
            detail="Demo checkout mode is disabled in production.",
        )

    if (
        is_prod
        and not allow_demo_in_prod
        and stripe_secret
        and not stripe_secret.startswith(_STRIPE_ALL_KEY_PREFIXES)
        and amount_usd > 0
    ):
        logger.error("Misconfigured Stripe API key prefix in production runtime")
        raise HTTPException(
            status_code=503,
            detail="Payment gateway is not configured on the server.",
        )

    # Create real Stripe Live / Test Checkout Session via direct REST API (zero external SDK needed)
    if (
        stripe_secret.startswith(_STRIPE_ALL_KEY_PREFIXES)
        and not request.force_demo
        and amount_usd > 0
    ):
        import httpx

        stripe_mode = (
            "stripe_live"
            if stripe_secret.startswith(_STRIPE_LIVE_KEY_PREFIXES)
            else "stripe_test"
        )
        interval = "year" if cycle == "annual" else "month"
        unit_amount_cents = int(round(amount_usd * 100))
        form_data = {
            "payment_method_types[0]": "card",
            "mode": "subscription",
            "customer_email": current_user.email or f"{current_user.username}@citra.edu.vn",
            "line_items[0][price_data][currency]": "usd",
            "line_items[0][price_data][product_data][name]": f"CITRA {policy.name} Plan ({cycle.capitalize()})",
            "line_items[0][price_data][product_data][description]": policy.tagline_en,
            "line_items[0][price_data][unit_amount]": str(unit_amount_cents),
            "line_items[0][price_data][recurring][interval]": interval,
            "line_items[0][quantity]": "1",
            "metadata[user_id]": str(current_user.id),
            "metadata[plan_tier]": tier,
            "metadata[billing_cycle]": cycle,
            "metadata[promo_code]": applied_promo_code or "",
            "success_url": f"{frontend_url}/billing/success?session_id={{CHECKOUT_SESSION_ID}}",
            "cancel_url": f"{frontend_url}/pricing?canceled=1",
        }
        try:
            stripe_resp = httpx.post(
                "https://api.stripe.com/v1/checkout/sessions",
                headers={"Authorization": f"Bearer {stripe_secret}"},
                data=form_data,
                timeout=15.0,
            )
            if stripe_resp.status_code != 200:
                raise RuntimeError(
                    f"Stripe HTTP {stripe_resp.status_code}: {stripe_resp.text[:200]}"
                )
            stripe_payload = stripe_resp.json()
            stripe_session_id = str(stripe_payload.get("id") or "").strip()
            stripe_checkout_url = str(stripe_payload.get("url") or "").strip()
            if not stripe_session_id or not stripe_checkout_url:
                raise RuntimeError("Stripe response missing session id or url")

            tx = repo.create_billing_transaction(
                user_id=current_user.id,
                stripe_session_id=stripe_session_id,
                plan_tier=tier,
                billing_cycle=cycle,
                subtotal_usd=subtotal_usd,
                discount_usd=discount_usd,
                promo_code=applied_promo_code,
                amount_usd=amount_usd,
                status="pending",
                payment_mode=stripe_mode,
                payment_method="card",
            )
            repo.commit()
            return {
                "session_id": stripe_session_id,
                "checkout_url": stripe_checkout_url,
                "mode": stripe_mode,
                "plan_tier": tier,
                "plan_name": policy.name,
                "billing_cycle": cycle,
                "subtotal_usd": subtotal_usd,
                "discount_usd": discount_usd,
                "promo_code": applied_promo_code,
                "amount_usd": amount_usd,
                "transaction_id": tx.id,
                "vnpay_enabled": vnpay_enabled,
                "vnpay_mode": vnpay_mode,
            }
        except Exception as exc:
            logger.error(f"Stripe Checkout Session creation failed: {exc}")
            if is_prod and not allow_demo_in_prod:
                raise HTTPException(
                    status_code=502,
                    detail="Payment gateway is temporarily unavailable.",
                ) from exc
            logger.warning("Falling back to built-in demo checkout in non-production runtime")

    # Full 100% promotional fee waiver ($0.00): safe in production without Stripe or demo mode
    if applied_promo_code and amount_usd <= 0.0:
        session_id = f"cs_promo_waiver_{secrets.token_hex(16)}"
        vnpay = VNPayService(is_prod_runtime=is_prod)
        tx = repo.create_billing_transaction(
            user_id=current_user.id,
            stripe_session_id=session_id,
            plan_tier=tier,
            billing_cycle=cycle,
            subtotal_usd=subtotal_usd,
            discount_usd=discount_usd,
            promo_code=applied_promo_code,
            amount_usd=0.0,
            amount_vnd=0,
            status="pending",
            payment_mode="promo_waiver",
            payment_method="promo_waiver",
            card_brand="promo_waiver",
            card_last4=None,
        )
        repo.commit()
        return {
            "session_id": session_id,
            "checkout_url": f"/billing/checkout?session_id={session_id}",
            "mode": "promo_waiver",
            "plan_tier": tier,
            "plan_name": policy.name,
            "billing_cycle": cycle,
            "subtotal_usd": subtotal_usd,
            "discount_usd": discount_usd,
            "promo_code": applied_promo_code,
            "amount_usd": 0.0,
            "amount_vnd": 0,
            "usd_to_vnd_rate": vnpay.usd_to_vnd_rate,
            "transaction_id": tx.id,
            "vnpay_enabled": vnpay_enabled,
            "vnpay_mode": vnpay_mode,
        }

    # Built-in Interactive Checkout Session (works offline/local in dev; pending VNPay/waiver checkout in prod)
    is_prod_no_stripe = is_prod
    session_id = (
        f"cs_vnp_pending_{secrets.token_hex(16)}"
        if is_prod_no_stripe
        else f"cs_test_demo_{secrets.token_hex(16)}"
    )
    checkout_mode = "vnpay_pending" if is_prod_no_stripe else "stripe_demo"
    vnpay = VNPayService(is_prod_runtime=is_prod)
    amount_vnd = vnpay.usd_to_vnd(amount_usd)
    tx = repo.create_billing_transaction(
        user_id=current_user.id,
        stripe_session_id=session_id,
        plan_tier=tier,
        billing_cycle=cycle,
        subtotal_usd=subtotal_usd,
        discount_usd=discount_usd,
        promo_code=applied_promo_code,
        amount_usd=amount_usd,
        amount_vnd=amount_vnd,
        status="pending",
        payment_mode=checkout_mode,
        payment_method="vnpay",
        card_brand=None,
        card_last4=None,
    )
    repo.commit()

    return {
        "session_id": session_id,
        "checkout_url": f"/billing/checkout?session_id={session_id}",
        "mode": checkout_mode,
        "plan_tier": tier,
        "plan_name": policy.name,
        "billing_cycle": cycle,
        "subtotal_usd": subtotal_usd,
        "discount_usd": discount_usd,
        "promo_code": applied_promo_code,
        "amount_usd": amount_usd,
        "amount_vnd": amount_vnd,
        "usd_to_vnd_rate": vnpay.usd_to_vnd_rate,
        "transaction_id": tx.id,
        "vnpay_enabled": vnpay_enabled,
        "vnpay_mode": vnpay_mode,
    }


@router.get("/checkout-session/{session_id}")
def get_checkout_session_details(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Fetch checkout session summary for the Built-in Stripe Demo Checkout UI."""
    repo = Repository(db)
    tx = repo.get_billing_transaction_by_session(session_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Checkout session not found")
    if tx.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Access denied")

    customer_user = repo.get_user_by_id(tx.user_id) or current_user
    return _build_checkout_session_details(repo, tx, customer_user)


@router.post("/checkout-session/{session_id}/promo")
def apply_or_remove_session_promo(
    session_id: str,
    request: ApplySessionPromoRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Apply or remove a 4-16 character promo code on a pending checkout session."""
    _promo_validate_limiter.hit(f"promo:user:{current_user.id}")
    repo = Repository(db)
    tx = repo.get_billing_transaction_by_session(session_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Checkout session not found")
    if tx.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Access denied")
    if tx.status == "succeeded":
        raise HTTPException(status_code=400, detail="Checkout session has already been paid.")
    if (tx.payment_mode or "").strip().lower() in _STRIPE_HOSTED_MODES:
        raise HTTPException(
            status_code=400,
            detail="Promo codes cannot be modified after a Stripe checkout session is created.",
        )

    policy = get_plan_policy(tx.plan_tier)
    subtotal_usd = float(
        policy.annual_price_usd if tx.billing_cycle == "annual" else policy.monthly_price_usd
    )
    tx.subtotal_usd = subtotal_usd

    raw_code = (request.code or "").strip()
    vnpay = VNPayService()
    if not raw_code:
        # Remove applied promo code & invalidate any prior VNPay txn ref minted for the old amount
        tx.promo_code = None
        tx.discount_usd = 0.0
        tx.amount_usd = subtotal_usd
        tx.amount_vnd = vnpay.usd_to_vnd(subtotal_usd)
        tx.vnp_txn_ref = None
        if tx.payment_mode == "promo_waiver" or tx.payment_method == "promo_waiver":
            tx.payment_mode = "vnpay_pending" if _is_production_runtime() else "stripe_demo"
            tx.payment_method = "vnpay"
            tx.card_brand = None
            tx.card_last4 = None
        repo.commit()
        db.refresh(tx)
    else:
        promo, discount_usd, final_amount_usd = _validate_and_calculate_promo(
            repo=repo,
            raw_code=raw_code,
            user_id=tx.user_id,
            plan_tier=tx.plan_tier,
            billing_cycle=tx.billing_cycle,
            subtotal_usd=subtotal_usd,
            current_tx_id=tx.id,
        )
        tx.promo_code = promo.code
        tx.discount_usd = discount_usd
        tx.amount_usd = final_amount_usd
        tx.amount_vnd = vnpay.usd_to_vnd(final_amount_usd)
        tx.vnp_txn_ref = None
        if final_amount_usd <= 0.0:
            tx.payment_mode = "promo_waiver"
            tx.payment_method = "promo_waiver"
            tx.card_brand = "promo_waiver"
            tx.card_last4 = None
        elif tx.payment_mode == "promo_waiver" or tx.payment_method == "promo_waiver":
            tx.payment_mode = "vnpay_pending" if _is_production_runtime() else "stripe_demo"
            tx.payment_method = "vnpay"
            tx.card_brand = None
            tx.card_last4 = None
        repo.commit()
        db.refresh(tx)

    customer_user = repo.get_user_by_id(tx.user_id) or current_user
    return _build_checkout_session_details(repo, tx, customer_user)


def _activate_paid_transaction(
    repo: Repository,
    db: Session,
    tx: BillingTransaction,
    target_user: User,
    *,
    payment_method: str = "card",
    payment_mode: str | None = None,
    card_brand: str | None = None,
    card_last4: str | None = None,
    billing_country: str = "VN",
    billing_zip: str | None = None,
    promo_code_override: str | None = None,
    vnp_txn_ref: str | None = None,
    vnp_transaction_no: str | None = None,
    vnp_bank_code: str | None = None,
    vnp_card_type: str | None = None,
    vnp_response_code: str | None = None,
    amount_vnd: int | None = None,
    stripe_customer_id: str | None = None,
    stripe_subscription_id: str | None = None,
    stripe_payment_intent_id: str | None = None,
    commit: bool = True,
    honor_paid_webhook_promo: bool = False,
) -> None:
    """Idempotently activate a paid BillingTransaction, redeem promo code, and upgrade user subscription."""
    tx_id = tx.id
    user_id = target_user.id

    with _PROMO_REDEMPTION_LOCK:
        # Release any stale SQLite WAL read snapshot opened before acquiring _PROMO_REDEMPTION_LOCK
        # ONLY when not inside an outer atomic transaction (e.g. Stripe webhook idempotency ledger).
        if commit and not (db.new or db.dirty or db.deleted) and db.in_transaction():
            db.commit()
        if commit:
            db.expire_all()

        fresh_tx = db.get(BillingTransaction, tx_id)
        fresh_user = db.get(User, user_id)
        if fresh_tx is None or fresh_user is None:
            return
        tx = fresh_tx
        target_user = fresh_user

        if tx.status == "succeeded":
            return

        now = datetime.now(UTC)
        vnpay = VNPayService()
        policy = get_plan_policy(tx.plan_tier)
        subtotal_usd = float(
            tx.subtotal_usd
            if tx.subtotal_usd is not None and tx.subtotal_usd > 0
            else (policy.annual_price_usd if tx.billing_cycle == "annual" else policy.monthly_price_usd)
        )
        tx.subtotal_usd = subtotal_usd

        effective_promo_code = (
            promo_code_override.strip().upper()
            if promo_code_override and promo_code_override.strip()
            else tx.promo_code
        )
        if effective_promo_code:
            try:
                promo, discount_usd, final_amount_usd = _validate_and_calculate_promo(
                    repo=repo,
                    raw_code=effective_promo_code,
                    user_id=target_user.id,
                    plan_tier=tx.plan_tier,
                    billing_cycle=tx.billing_cycle,
                    subtotal_usd=subtotal_usd,
                    current_tx_id=tx.id,
                )
                tx.promo_code = promo.code
                tx.discount_usd = discount_usd
                tx.amount_usd = final_amount_usd
                try:
                    repo.record_promo_redemption(
                        promo=promo,
                        user_id=target_user.id,
                        transaction_id=tx.id,
                        discount_usd=discount_usd,
                    )
                except ValueError as exc:
                    if honor_paid_webhook_promo:
                        logger.warning(
                            "Promo redemption limit reached on already-paid callback for tx %s: %s",
                            tx.id,
                            exc,
                        )
                    else:
                        db.rollback()
                        logger.warning("Promo code redemption failed for tx %s: %s", tx.id, exc)
                        raise HTTPException(
                            status_code=400,
                            detail="Promo code could not be redeemed because its usage limit has been reached.",
                        ) from exc
            except HTTPException:
                if honor_paid_webhook_promo:
                    logger.warning(
                        "Honoring already-paid callback for tx %s despite post-checkout promo state",
                        tx.id,
                    )
                else:
                    raise
        else:
            tx.discount_usd = 0.0
            tx.amount_usd = subtotal_usd

        tx.amount_vnd = (
            int(amount_vnd)
            if amount_vnd is not None
            else vnpay.usd_to_vnd(float(tx.amount_usd))
        )
        tx.status = "succeeded"
        tx.paid_at = now
        if payment_mode:
            tx.payment_mode = payment_mode
        tx.payment_method = payment_method

        if payment_method == "vnpay":
            tx.stripe_payment_intent_id = (
                f"vnp_{vnp_transaction_no}"
                if vnp_transaction_no
                else f"vnp_{secrets.token_hex(8)}"
            )
        elif payment_method == "promo_waiver":
            tx.stripe_payment_intent_id = f"pi_waiver_{secrets.token_hex(8)}"
        elif stripe_payment_intent_id and stripe_payment_intent_id.strip():
            tx.stripe_payment_intent_id = stripe_payment_intent_id.strip()[:120]
        elif not tx.stripe_payment_intent_id:
            tx.stripe_payment_intent_id = f"pi_demo_{secrets.token_hex(12)}"

        if payment_method == "promo_waiver":
            tx.card_last4 = None
            tx.card_brand = "promo_waiver"
        elif payment_method == "vnpay":
            if card_last4 is not None and card_last4.strip():
                raw_last4 = card_last4.strip().upper()
                if raw_last4 in ("VNQR", "QR00"):
                    tx.card_last4 = raw_last4
                else:
                    clean_digits = "".join(ch for ch in raw_last4 if ch.isdigit())[-4:]
                    tx.card_last4 = clean_digits if len(clean_digits) == 4 else None
            else:
                tx.card_last4 = None

            if card_brand is not None and card_brand.strip():
                raw_brand = card_brand.strip().lower()[:20]
                tx.card_brand = raw_brand if raw_brand in VALID_CARD_BRANDS else "vnpay"
            else:
                tx.card_brand = None
        else:
            raw_last4 = (card_last4 or "4242").strip().upper()
            if raw_last4 in ("VNQR", "QR00", "FREE"):
                tx.card_last4 = raw_last4
            else:
                clean_digits = "".join(ch for ch in raw_last4 if ch.isdigit())[-4:]
                tx.card_last4 = clean_digits if len(clean_digits) == 4 else "4242"

            raw_brand = (card_brand or "visa").strip().lower()[:20]
            tx.card_brand = raw_brand if raw_brand in VALID_CARD_BRANDS else "visa"
        tx.billing_country = (billing_country or "VN").strip().upper()[:10]
        if billing_zip is not None:
            tx.billing_zip = billing_zip.strip()[:20] or None

        if vnp_txn_ref:
            tx.vnp_txn_ref = vnp_txn_ref[:120]
        if vnp_transaction_no:
            tx.vnp_transaction_no = vnp_transaction_no[:64]
        if vnp_bank_code:
            tx.vnp_bank_code = vnp_bank_code.strip().upper()[:32]
        if vnp_card_type:
            tx.vnp_card_type = vnp_card_type.strip().upper()[:32]
        if vnp_response_code:
            tx.vnp_response_code = vnp_response_code.strip()[:10]

        period_days = 365 if tx.billing_cycle == "annual" else 30
        target_user.plan_tier = tx.plan_tier
        target_user.billing_cycle = tx.billing_cycle
        target_user.subscription_status = "active"
        target_user.cancel_at_period_end = False
        target_user.current_period_start = now
        target_user.current_period_end = now + timedelta(days=period_days)
        if stripe_customer_id and stripe_customer_id.strip():
            target_user.stripe_customer_id = stripe_customer_id.strip()[:120]
        elif not target_user.stripe_customer_id:
            target_user.stripe_customer_id = f"cus_demo_{target_user.id}"
        if stripe_subscription_id and stripe_subscription_id.strip():
            target_user.stripe_subscription_id = stripe_subscription_id.strip()[:120]
        else:
            target_user.stripe_subscription_id = (
                f"sub_vnp_{secrets.token_hex(8)}"
                if payment_method == "vnpay"
                else f"sub_waiver_{secrets.token_hex(8)}"
                if payment_method == "promo_waiver"
                else f"sub_demo_{secrets.token_hex(8)}"
            )
        if target_user.quota_reset_at is None:
            target_user.quota_reset_at = now + timedelta(days=30)

        repo.log_security_event(
            "billing.subscription_activated",
            actor_id=target_user.id,
            actor_username=target_user.username,
            actor_role=target_user.role,
            target_type="billing_transaction",
            target_id=tx.id,
            metadata={
                "plan_tier": tx.plan_tier,
                "billing_cycle": tx.billing_cycle,
                "payment_method": payment_method,
                "amount_usd": float(tx.amount_usd),
            },
        )
        if commit:
            repo.commit()
            db.refresh(target_user)
            db.refresh(tx)
        else:
            db.flush()


_STRIPE_LIVE_KEY_PREFIXES = ("sk_live_", "rk_live_")
_STRIPE_TEST_KEY_PREFIXES = ("sk_test_", "rk_test_")
_STRIPE_ALL_KEY_PREFIXES = _STRIPE_LIVE_KEY_PREFIXES + _STRIPE_TEST_KEY_PREFIXES
_STRIPE_HOSTED_MODES = ("stripe_live", "stripe_test")


def _is_production_runtime() -> bool:
    """Return True when APP_ENV / settings.app.env is production and not in test runtime."""
    from integrity_checker.config import is_production_env

    return is_production_env() and not is_test_runtime()


def _resolve_vnpay_payment_mode(vnpay: VNPayService) -> str:
    """Return honest payment_mode ('vnpay_live' only for non-sandbox external VNPay URLs)."""
    is_sandbox_url = is_vnpay_sandbox_url(vnpay.payment_url)
    if vnpay.external_redirect and not is_sandbox_url:
        return "vnpay_live"
    return "vnpay_sandbox"


def _enforce_vnpay_secret_for_env() -> None:
    """Reject missing/default/weak VNPay hash secrets unconditionally in production,
    unless explicit simulated sandbox mode is enabled with an ephemeral server secret."""
    from integrity_checker.config import is_production_env

    settings = get_settings()
    env_val = (os.getenv("APP_ENV") or settings.app.env or "").strip().lower()
    if is_production_env(env_val):
        if _is_production_runtime() and is_simulated_sandbox_allowed_in_prod():
            return
        try:
            validate_vnpay_production_secret(env_val)
        except ValueError as exc:
            logger.error(f"VNPay production secret validation failed: {exc}")
            raise HTTPException(
                status_code=503,
                detail="Payment gateway is not configured on the server.",
            ) from exc


def _verify_stripe_session_paid(
    session_id: str,
    stripe_secret: str,
    *,
    expected_amount_usd: float | None = None,
    expected_currency: str = "usd",
) -> dict[str, Any]:
    """Verify a Stripe Checkout Session via Stripe HTTP API and require payment_status == 'paid'."""
    import httpx

    try:
        resp = httpx.get(
            f"https://api.stripe.com/v1/checkout/sessions/{session_id}",
            auth=(stripe_secret, ""),
            timeout=10.0,
            follow_redirects=False,
        )
    except Exception as exc:
        logger.error(f"Failed to verify checkout session with Stripe: {exc}")
        raise HTTPException(
            status_code=502,
            detail="Payment gateway is temporarily unavailable.",
        ) from exc

    if resp.status_code != 200:
        raise HTTPException(
            status_code=400,
            detail="Unable to verify checkout session with Stripe.",
        )
    data = resp.json()
    if data.get("payment_status") != "paid":
        raise HTTPException(
            status_code=402,
            detail=f"Stripe checkout session is not paid (payment_status={data.get('payment_status')}).",
        )
    if expected_amount_usd is not None:
        expected_cents = int(round(float(expected_amount_usd) * 100))
        raw_amount_total = data.get("amount_total")
        try:
            actual_cents = int(raw_amount_total) if raw_amount_total is not None else -1
        except (TypeError, ValueError):
            actual_cents = -1
        actual_currency = str(data.get("currency") or "").strip().lower()
        if actual_cents != expected_cents or actual_currency != expected_currency.lower():
            raise HTTPException(
                status_code=400,
                detail="Stripe checkout session amount or currency mismatch.",
            )
    return data


@router.post("/verify-session")
def verify_checkout_session(
    request: VerifyCheckoutSessionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Verify and finalize a Stripe Demo / Test checkout session, activating the user's paid plan."""
    repo = Repository(db)
    tx = repo.get_billing_transaction_by_session(request.session_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Checkout session not found")
    if tx.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Access denied")

    target_user = repo.get_user_by_id(tx.user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    # [X-VNPAY-01] Idempotently return already-succeeded receipts (e.g. VNPay cs_vnp_pending_*
    # refreshes in production) before running demo-session or promo-revalidation guards.
    if tx.status == "succeeded":
        return {
            "status": "succeeded",
            "message": f"Successfully upgraded to CITRA {get_plan_policy(tx.plan_tier).name} ({tx.billing_cycle})!",
            "transaction": _serialize_transaction(tx),
            "subscription": get_user_subscription_summary(target_user),
            "user": _to_response_dict(target_user),
        }

    tx_mode = (tx.payment_mode or "").strip().lower()
    is_stripe_hosted = tx_mode in _STRIPE_HOSTED_MODES
    req_promo_norm = (
        request.promo_code.strip().upper()
        if request.promo_code and request.promo_code.strip()
        else None
    )
    tx_promo_norm = (tx.promo_code or "").strip().upper() or None

    if is_stripe_hosted and req_promo_norm is not None and req_promo_norm != tx_promo_norm:
        raise HTTPException(
            status_code=400,
            detail="Promo codes cannot be modified after a Stripe checkout session is created.",
        )

    # Verify whether a genuine 100% promo waiver reduces the payable amount to $0.00
    is_promo_waiver = False
    candidate_promo = tx_promo_norm if is_stripe_hosted else (req_promo_norm or tx_promo_norm)
    if candidate_promo and not is_stripe_hosted:
        policy = get_plan_policy(tx.plan_tier)
        subtotal_check = float(
            tx.subtotal_usd
            if tx.subtotal_usd is not None and tx.subtotal_usd > 0
            else (
                policy.annual_price_usd
                if tx.billing_cycle == "annual"
                else policy.monthly_price_usd
            )
        )
        _, _, verified_final_usd = _validate_and_calculate_promo(
            repo=repo,
            raw_code=candidate_promo,
            user_id=target_user.id,
            plan_tier=tx.plan_tier,
            billing_cycle=tx.billing_cycle,
            subtotal_usd=subtotal_check,
            current_tx_id=tx.id,
        )
        if verified_final_usd <= 0.0:
            is_promo_waiver = True

    if (
        not is_stripe_hosted
        and req_promo_norm is not None
        and req_promo_norm != tx_promo_norm
        and not is_promo_waiver
    ):
        raise HTTPException(
            status_code=400,
            detail="Promo code must be applied to the checkout session before verification.",
        )

    is_prod = _is_production_runtime()
    allow_demo_in_prod = os.getenv("ALLOW_DEMO_CHECKOUT_IN_PROD", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    is_demo_session = not is_promo_waiver and (
        request.session_id.startswith(("cs_test_demo_", "cs_demo_", "cs_vnp_pending_"))
        or tx_mode in ("demo", "stripe_demo", "vnpay_pending")
    )
    if is_prod and is_demo_session and not allow_demo_in_prod:
        raise HTTPException(
            status_code=403,
            detail="Demo checkout sessions are not allowed in production",
        )

    if not is_promo_waiver and request.payment_method == "promo_waiver":
        raise HTTPException(
            status_code=400,
            detail="Promo waiver payment method requires a 100% discount promo code.",
        )

    stripe_secret = os.getenv("STRIPE_SECRET_KEY", "").strip()
    stripe_customer_id: str | None = None
    stripe_subscription_id: str | None = None
    stripe_payment_intent_id: str | None = None
    if not is_promo_waiver:
        if stripe_secret.startswith(_STRIPE_ALL_KEY_PREFIXES) and not is_demo_session:
            stripe_data = _verify_stripe_session_paid(
                request.session_id,
                stripe_secret,
                expected_amount_usd=float(tx.amount_usd),
                expected_currency=str(tx.currency or "usd"),
            )
            raw_cust = stripe_data.get("customer")
            raw_sub = stripe_data.get("subscription")
            raw_pi = stripe_data.get("payment_intent")
            stripe_customer_id = str(raw_cust).strip() if isinstance(raw_cust, str) and raw_cust.strip() else None
            stripe_subscription_id = str(raw_sub).strip() if isinstance(raw_sub, str) and raw_sub.strip() else None
            stripe_payment_intent_id = str(raw_pi).strip() if isinstance(raw_pi, str) and raw_pi.strip() else None
        elif is_prod and not is_demo_session:
            raise HTTPException(
                status_code=503,
                detail="Payment gateway is not configured on the server.",
            )

    effective_payment_method = "promo_waiver" if is_promo_waiver else request.payment_method
    effective_card_brand = "promo_waiver" if is_promo_waiver else request.card_brand
    effective_card_last4 = None if is_promo_waiver else request.card_last4

    _activate_paid_transaction(
        repo=repo,
        db=db,
        tx=tx,
        target_user=target_user,
        payment_method=effective_payment_method,
        payment_mode="promo_waiver" if is_promo_waiver else None,
        card_brand=effective_card_brand,
        card_last4=effective_card_last4,
        billing_country=request.billing_country,
        billing_zip=request.billing_zip,
        promo_code_override=(
            None if is_stripe_hosted else (req_promo_norm if is_promo_waiver else None)
        ),
        stripe_customer_id=stripe_customer_id,
        stripe_subscription_id=stripe_subscription_id,
        stripe_payment_intent_id=stripe_payment_intent_id,
    )
    db.refresh(tx)
    db.refresh(target_user)

    return {
        "status": "succeeded",
        "message": f"Successfully upgraded to CITRA {get_plan_policy(target_user.plan_tier).name} ({tx.billing_cycle})!",
        "transaction": _serialize_transaction(tx),
        "subscription": get_user_subscription_summary(target_user),
        "user": _to_response_dict(target_user),
    }


# ---------- VNPay Payment Gateway v2.1.0 Endpoints (https://vnpay.js.org/en/) ----------


@router.post("/vnpay/create-payment-url")
def create_vnpay_payment_url(
    payload: CreateVNPayPaymentUrlRequest,
    http_request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Build a cryptographically signed VNPay v2.1.0 Payment URL (HMAC-SHA512) for a checkout session."""
    _vnpay_url_limiter.hit(f"vnpay_url:user:{current_user.id}")
    _enforce_vnpay_secret_for_env()
    repo = Repository(db)
    tx = repo.get_billing_transaction_by_session(payload.session_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Checkout session not found")
    if tx.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Access denied")
    if tx.status == "succeeded":
        raise HTTPException(status_code=400, detail="Checkout session has already been paid.")
    if (tx.payment_mode or "").strip().lower() in _STRIPE_HOSTED_MODES:
        raise HTTPException(
            status_code=400,
            detail="Cannot create a VNPay payment URL for a Stripe-hosted checkout session.",
        )

    raw_bank_code = (payload.bank_code or "").strip().upper()
    bank_code: str | None = raw_bank_code or None
    if bank_code is not None and bank_code not in VNPAY_VALID_BANK_CODES:
        raise HTTPException(
            status_code=400,
            detail="Unsupported VNPay bank_code.",
        )

    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    default_return_url = f"{frontend_url}/billing/success?session_id={tx.stripe_session_id}"
    if payload.return_url is not None and (
        payload.return_url.strip()
        or any(ord(c) < 0x20 or ord(c) == 0x7F for c in payload.return_url)
    ):
        raw_return_url = payload.return_url
    else:
        raw_return_url = default_return_url
    try:
        return_url = validate_vnpay_return_url(raw_return_url, frontend_url=frontend_url)
    except ValueError as exc:
        logger.warning("Invalid VNPay return_url rejected: %s", exc)
        raise HTTPException(
            status_code=400,
            detail="Invalid or untrusted VNPay return_url.",
        ) from exc

    is_prod_rt = _is_production_runtime()
    vnpay = VNPayService(is_prod_runtime=is_prod_rt)
    vnpay_status = get_vnpay_runtime_status(vnpay, is_prod_override=is_prod_rt)
    if not vnpay_status["enabled"]:
        raise HTTPException(
            status_code=503,
            detail="Payment gateway is not configured on the server.",
        )
    policy = get_plan_policy(tx.plan_tier)
    amount_usd = float(tx.amount_usd)
    amount_vnd = vnpay.usd_to_vnd(amount_usd)
    if (
        (tx.payment_mode or "").strip().lower() == "promo_waiver"
        or amount_usd <= 0
        or amount_vnd < VNPAY_MIN_AMOUNT_VND
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Transactions under 5,000 VND cannot be processed via VNPay. "
                "Complete activation directly for $0 promo waivers."
            ),
        )

    # Generate or mint a fresh vnp_TxnRef when retrying a previously failed/canceled attempt
    if not tx.vnp_txn_ref or tx.status in ("failed", "canceled"):
        tx.vnp_txn_ref = f"CITRA{tx.id}VNP{secrets.token_hex(4).upper()}"
        tx.status = "pending"
    tx.payment_method = "vnpay"
    tx.card_brand = None
    tx.card_last4 = None
    tx.vnp_response_code = None
    tx.vnp_transaction_no = None
    tx.vnp_card_type = None
    tx.amount_vnd = amount_vnd
    tx.vnp_bank_code = bank_code
    repo.commit()
    db.refresh(tx)

    extracted_ip = _extract_client_ip(http_request)
    client_ip = extracted_ip if extracted_ip != "unknown" else "127.0.0.1"

    order_info = (
        f"Thanh toan goi CITRA {policy.name} {tx.billing_cycle} "
        f"Ref {tx.vnp_txn_ref}"
    )

    try:
        built = vnpay.build_payment_url(
            txn_ref=tx.vnp_txn_ref,
            amount_usd=amount_usd,
            order_info=order_info,
            ip_addr=client_ip,
            bank_code=bank_code,
            locale=payload.locale,
            return_url=return_url,
        )
    except ValueError as exc:
        logger.warning("VNPay build_payment_url rejected invalid request: %s", exc)
        raise HTTPException(
            status_code=400,
            detail="Invalid VNPay payment request parameters.",
        ) from exc

    return {
        "session_id": tx.stripe_session_id,
        **built,
        "vnpay_enabled": bool(vnpay_status["enabled"]),
        "vnpay_mode": str(vnpay_status["mode"]),
        "supported_banks": list(VNPAY_SUPPORTED_BANKS),
        "sandbox_test_cards": (
            VNPAY_SANDBOX_TEST_CARDS if vnpay_status["mode"] == "simulated_sandbox" else {}
        ),
    }


@router.post("/vnpay/sandbox-authorize")
def authorize_vnpay_sandbox_payment(
    payload: VNPaySandboxAuthorizeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Authorize a payment in the Built-in Interactive VNPay v2.1.0 Sandbox Gateway and return signed ReturnURL params."""
    if _is_production_runtime() and not is_simulated_sandbox_allowed_in_prod():
        raise HTTPException(
            status_code=403,
            detail="VNPay sandbox simulator is disabled in production.",
        )

    repo = Repository(db)
    tx = repo.get_billing_transaction_by_session(payload.session_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Checkout session not found")
    if tx.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Access denied")
    if tx.status == "succeeded":
        raise HTTPException(status_code=400, detail="Checkout session has already been paid.")
    if (tx.payment_mode or "").strip().lower() in _STRIPE_HOSTED_MODES:
        raise HTTPException(
            status_code=400,
            detail="VNPay sandbox simulator cannot be used on a Stripe-hosted checkout session.",
        )

    target_user = repo.get_user_by_id(tx.user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    bank_code = (payload.bank_code or "NCB").strip().upper()
    if bank_code not in VNPAY_VALID_BANK_CODES:
        raise HTTPException(
            status_code=400,
            detail="Unsupported VNPay bank_code.",
        )

    channel = (payload.payment_channel or "atm").strip().lower()
    if channel not in ("atm", "qr", "intcard"):
        raise HTTPException(
            status_code=400,
            detail="Invalid payment_channel. Must be 'atm', 'qr', or 'intcard'.",
        )

    response_code = "00"
    card_last4: str | None = "VNQR" if channel == "qr" else None
    card_type = "QRCODE" if channel == "qr" else ("CREDIT" if channel == "intcard" else "ATM")

    if payload.simulate_response_code and payload.simulate_response_code.strip():
        response_code = payload.simulate_response_code.strip()
    elif channel in ("atm", "intcard"):
        raw_card_digits = re.sub(r"\D", "", payload.card_number or "")
        if not raw_card_digits or len(raw_card_digits) < 12 or len(raw_card_digits) > 19:
            raise HTTPException(
                status_code=400,
                detail="Số thẻ ATM/Ngân hàng không hợp lệ. Vui lòng dùng thẻ test NCB 9704198526191432198.",
            )
        card_last4 = raw_card_digits[-4:]

        holder = (payload.card_holder or "").strip()
        if len(holder) < 2:
            raise HTTPException(
                status_code=400,
                detail="Vui lòng nhập đầy đủ họ tên chủ thẻ (VD: NGUYEN VAN A).",
            )

        issue = (payload.issue_date or "").strip()
        if not re.match(r"^\d{2}/\d{2}$", issue):
            raise HTTPException(
                status_code=400,
                detail="Ngày phát hành thẻ không hợp lệ (định dạng MM/YY, VD: 07/15).",
            )

        otp = (payload.otp_code or "").strip()
        if not otp or not otp.isdigit() or len(otp) != 6:
            raise HTTPException(
                status_code=400,
                detail="Mã xác thực OTP phải gồm đúng 6 chữ số (OTP Sandbox mặc định: 123456).",
            )

        # Match official VNPay Sandbox test card behaviors
        if raw_card_digits == VNPAY_SANDBOX_TEST_CARDS["insufficient_funds"]["card_number"]:
            response_code = "51"
        elif raw_card_digits == VNPAY_SANDBOX_TEST_CARDS["locked_card"]["card_number"]:
            response_code = "12"
        elif raw_card_digits == VNPAY_SANDBOX_TEST_CARDS["no_internet_banking"]["card_number"]:
            response_code = "09"
        elif otp != "123456":
            response_code = "13"
        else:
            response_code = "00"

    vnpay = VNPayService(is_prod_runtime=_is_production_runtime())
    policy = get_plan_policy(tx.plan_tier)
    amount_usd = float(tx.amount_usd)
    amount_vnd = vnpay.usd_to_vnd(amount_usd)
    if (
        (tx.payment_mode or "").strip().lower() == "promo_waiver"
        or amount_usd <= 0
        or amount_vnd < VNPAY_MIN_AMOUNT_VND
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Transactions under 5,000 VND cannot be processed via VNPay. "
                "Complete activation directly for $0 promo waivers."
            ),
        )
    if not tx.vnp_txn_ref or tx.status in ("failed", "canceled"):
        tx.vnp_txn_ref = f"CITRA{tx.id}VNP{secrets.token_hex(4).upper()}"
        tx.status = "pending"
        tx.vnp_transaction_no = None
    tx.payment_method = "vnpay"
    if tx.card_brand == "visa":
        tx.card_brand = None
    if tx.card_last4 == "4242":
        tx.card_last4 = None
    tx.amount_vnd = amount_vnd
    tx.vnp_bank_code = bank_code
    tx.vnp_card_type = card_type
    tx.vnp_response_code = response_code

    order_info = (
        f"Thanh toan goi CITRA {policy.name} {tx.billing_cycle} "
        f"Ref {tx.vnp_txn_ref}"
    )
    signed_return_params = vnpay.build_signed_return_params(
        txn_ref=tx.vnp_txn_ref,
        amount_vnd=amount_vnd,
        order_info=order_info,
        bank_code=bank_code if channel != "qr" else "VNPAYQR",
        card_type=card_type,
        response_code=response_code,
    )

    msg_en, msg_vi = get_vnpay_response_message(response_code)
    if response_code != "00":
        repo.commit()
        db.refresh(tx)
        return {
            "status": "failed",
            "is_verified": True,
            "is_success": False,
            "vnp_response_code": response_code,
            "message_vi": msg_vi,
            "message_en": msg_en,
            "vnp_txn_ref": tx.vnp_txn_ref,
            "vnp_transaction_no": signed_return_params["vnp_TransactionNo"],
            "vnp_bank_code": signed_return_params["vnp_BankCode"],
            "vnp_card_type": card_type,
            "amount_vnd": amount_vnd,
            "vnp_params": signed_return_params,
            "vnp_return_params": signed_return_params,
            "return_url": f"/billing/checkout?session_id={tx.stripe_session_id}",
            "transaction": _serialize_transaction(tx),
            "subscription": get_user_subscription_summary(target_user),
            "user": _to_response_dict(target_user),
        }

    brand_key = "vnpay_qr" if channel == "qr" else bank_code.lower()
    if brand_key not in VALID_CARD_BRANDS:
        brand_key = "vnpay"

    _activate_paid_transaction(
        repo=repo,
        db=db,
        tx=tx,
        target_user=target_user,
        payment_method="vnpay",
        payment_mode=_resolve_vnpay_payment_mode(vnpay),
        card_brand=brand_key,
        card_last4=card_last4,
        billing_country="VN",
        vnp_txn_ref=tx.vnp_txn_ref,
        vnp_transaction_no=signed_return_params["vnp_TransactionNo"],
        vnp_bank_code=signed_return_params["vnp_BankCode"],
        vnp_card_type=card_type,
        vnp_response_code="00",
        amount_vnd=amount_vnd,
    )

    query_str = "&".join(f"{k}={v}" for k, v in signed_return_params.items())
    return {
        "status": "succeeded",
        "is_verified": True,
        "is_success": True,
        "vnp_response_code": "00",
        "message_vi": msg_vi,
        "message_en": msg_en,
        "message": f"Successfully upgraded to CITRA {policy.name} via VNPay!",
        "session_id": tx.stripe_session_id,
        "vnp_txn_ref": tx.vnp_txn_ref,
        "vnp_transaction_no": signed_return_params["vnp_TransactionNo"],
        "vnp_bank_code": signed_return_params["vnp_BankCode"],
        "vnp_card_type": card_type,
        "amount_vnd": amount_vnd,
        "return_url": f"/billing/success?session_id={tx.stripe_session_id}&{query_str}",
        "vnp_params": signed_return_params,
        "vnp_return_params": signed_return_params,
        "transaction": _serialize_transaction(tx),
        "subscription": get_user_subscription_summary(target_user),
        "user": _to_response_dict(target_user),
    }


def _process_vnpay_return_verification(
    query_params: dict[str, Any],
    session_id_hint: str | None,
    current_user: User | None,
    db: Session,
) -> dict[str, Any]:
    """Cryptographically verify VNPay ReturnURL parameters via HMAC-SHA512 and finalize subscription."""
    _enforce_vnpay_secret_for_env()
    vnpay = VNPayService(is_prod_runtime=_is_production_runtime())
    verify_result = vnpay.verify_return_url(query_params)
    if not verify_result.is_verified:
        raise HTTPException(
            status_code=400,
            detail=verify_result.message_en,
        )

    repo = Repository(db)
    tx = repo.get_billing_transaction_by_vnp_txn_ref(verify_result.txn_ref)
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction for vnp_TxnRef not found")

    if current_user and tx.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Access denied")

    if (
        session_id_hint
        and session_id_hint.strip()
        and tx.stripe_session_id != session_id_hint.strip()
    ):
        raise HTTPException(
            status_code=400,
            detail="Checkout session_id does not match vnp_TxnRef transaction.",
        )

    expected_vnd = (
        int(raw_ret_vnd)
        if (raw_ret_vnd := getattr(tx, "amount_vnd", None)) is not None
        else vnpay.usd_to_vnd(float(tx.amount_usd))
    )
    if verify_result.raw_vnp_amount != int(expected_vnd * 100):
        raise HTTPException(
            status_code=400,
            detail=(
                f"VNPay amount mismatch: expected {expected_vnd * 100} "
                f"({expected_vnd:,} VND), got {verify_result.raw_vnp_amount}."
            ),
        )

    if not verify_result.is_success:
        if tx.status != "succeeded":
            tx.status = "canceled" if verify_result.response_code == "24" else "failed"
            tx.payment_method = "vnpay"
            if tx.card_brand == "visa":
                tx.card_brand = None
            if tx.card_last4 == "4242":
                tx.card_last4 = None
            tx.vnp_response_code = verify_result.response_code
            if verify_result.transaction_no:
                tx.vnp_transaction_no = verify_result.transaction_no[:64]
            if verify_result.bank_code:
                tx.vnp_bank_code = verify_result.bank_code.strip().upper()[:32]
            if verify_result.card_type:
                tx.vnp_card_type = verify_result.card_type.strip().upper()[:32]
            repo.commit()
        raise HTTPException(
            status_code=400,
            detail=(
                f"[VNPay Code {verify_result.response_code}] "
                f"{verify_result.message_vi} ({verify_result.message_en})"
            ),
        )

    target_user = repo.get_user_by_id(tx.user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    brand_key = (
        "vnpay_qr"
        if verify_result.card_type == "QRCODE" or verify_result.bank_code == "VNPAYQR"
        else verify_result.bank_code.lower()
    )
    if brand_key not in VALID_CARD_BRANDS:
        brand_key = "vnpay"

    _activate_paid_transaction(
        repo=repo,
        db=db,
        tx=tx,
        target_user=target_user,
        payment_method="vnpay",
        payment_mode=_resolve_vnpay_payment_mode(vnpay),
        card_brand=brand_key,
        card_last4=None,
        billing_country="VN",
        vnp_txn_ref=verify_result.txn_ref,
        vnp_transaction_no=verify_result.transaction_no,
        vnp_bank_code=verify_result.bank_code,
        vnp_card_type=verify_result.card_type,
        vnp_response_code=verify_result.response_code,
        amount_vnd=verify_result.amount_vnd,
        honor_paid_webhook_promo=True,
    )

    return {
        "status": "succeeded",
        "is_verified": True,
        "is_success": True,
        "vnp_response_code": verify_result.response_code,
        "message_vi": verify_result.message_vi,
        "message_en": verify_result.message_en,
        "message": f"Successfully upgraded to CITRA {get_plan_policy(target_user.plan_tier).name} ({tx.billing_cycle}) via VNPay!",
        "vnpay": verify_result.to_dict(),
        "transaction": _serialize_transaction(tx),
        "subscription": get_user_subscription_summary(target_user),
        "user": _to_response_dict(target_user),
    }


@router.post("/vnpay/verify-return")
def verify_vnpay_return_post(
    payload: VNPayVerifyReturnRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Verify VNPay ReturnURL parameters sent from the frontend callback handler."""
    return _process_vnpay_return_verification(
        query_params=payload.vnp_params,
        session_id_hint=payload.session_id,
        current_user=current_user,
        db=db,
    )


@router.get("/vnpay/return")
def verify_vnpay_return_get(
    http_request: Request,
    current_user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Browser ReturnURL handler for VNPay redirects; verifies HMAC-SHA512 and redirects to /billing/success."""
    query_params = dict(http_request.query_params)
    session_id_hint = query_params.get("session_id")
    frontend_url = os.getenv("FRONTEND_URL", "").rstrip("/")

    try:
        res = _process_vnpay_return_verification(
            query_params=query_params,
            session_id_hint=session_id_hint,
            current_user=current_user,
            db=db,
        )
        sid = res["transaction"]["stripe_session_id"]
        qs = http_request.url.query
        existing_sids = http_request.query_params.getlist("session_id")
        if len(existing_sids) == 1 and existing_sids[0].strip() == sid:
            target = f"{frontend_url}/billing/success?{qs}"
        elif existing_sids:
            filtered_pairs = [
                (k, v)
                for k, v in urllib.parse.parse_qsl(qs, keep_blank_values=True)
                if k != "session_id"
            ]
            rebuilt_qs = urllib.parse.urlencode([("session_id", sid), *filtered_pairs])
            target = f"{frontend_url}/billing/success?{rebuilt_qs}"
        elif qs:
            target = f"{frontend_url}/billing/success?session_id={sid}&{qs}"
        else:
            target = f"{frontend_url}/billing/success?session_id={sid}"
        return RedirectResponse(url=target, status_code=302)
    except HTTPException:
        target = f"{frontend_url}/pricing?canceled=1"
        return RedirectResponse(url=target, status_code=302)


@router.get("/vnpay/ipn")
def vnpay_ipn_webhook(
    http_request: Request,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Official VNPay Server-to-Server Instant Payment Notification (IPN) Webhook.

    Strictly follows VNPay IPN specification (https://sandbox.vnpayment.vn/apis/ & vnpay.js.org):
    Always responds with HTTP 200 JSON {"RspCode": "...", "Message": "..."}:
    - 97: Invalid HMAC-SHA512 checksum signature
    - 01: Order (vnp_TxnRef) not found
    - 04: Invalid amount (vnp_Amount mismatch)
    - 02: Order already confirmed (idempotent replay guard)
    - 00: Confirm Success
    """
    try:
        try:
            _enforce_vnpay_secret_for_env()
        except HTTPException:
            return dict(IpnUnknownError)
        query_params = dict(http_request.query_params)
        vnpay = VNPayService(is_prod_runtime=_is_production_runtime())
        verify_result = vnpay.verify_ipn_call(query_params)

        if not verify_result.is_verified:
            return dict(IpnFailChecksum)

        repo = Repository(db)
        tx = repo.get_billing_transaction_by_vnp_txn_ref(verify_result.txn_ref)
        if not tx:
            return dict(IpnOrderNotFound)

        expected_vnd = (
            int(raw_ipn_vnd)
            if (raw_ipn_vnd := getattr(tx, "amount_vnd", None)) is not None
            else vnpay.usd_to_vnd(float(tx.amount_usd))
        )
        if verify_result.raw_vnp_amount != int(expected_vnd * 100):
            return dict(IpnInvalidAmount)

        if tx.status == "succeeded" or (
            not verify_result.is_success and tx.status in ("failed", "canceled")
        ):
            return dict(IpnOrderAlreadyConfirmed)

        if verify_result.is_success:
            target_user = repo.get_user_by_id(tx.user_id)
            if not target_user:
                return dict(IpnOrderNotFound)

            brand_key = (
                "vnpay_qr"
                if verify_result.card_type == "QRCODE" or verify_result.bank_code == "VNPAYQR"
                else verify_result.bank_code.lower()
            )
            if brand_key not in VALID_CARD_BRANDS:
                brand_key = "vnpay"

            _activate_paid_transaction(
                repo=repo,
                db=db,
                tx=tx,
                target_user=target_user,
                payment_method="vnpay",
                payment_mode=_resolve_vnpay_payment_mode(vnpay),
                card_brand=brand_key,
                card_last4=None,
                billing_country="VN",
                vnp_txn_ref=verify_result.txn_ref,
                vnp_transaction_no=verify_result.transaction_no,
                vnp_bank_code=verify_result.bank_code,
                vnp_card_type=verify_result.card_type,
                vnp_response_code=verify_result.response_code,
                amount_vnd=verify_result.amount_vnd,
                honor_paid_webhook_promo=True,
            )
        else:
            tx.status = "canceled" if verify_result.response_code == "24" else "failed"
            tx.payment_method = "vnpay"
            if tx.card_brand == "visa":
                tx.card_brand = None
            if tx.card_last4 == "4242":
                tx.card_last4 = None
            tx.vnp_response_code = verify_result.response_code
            if verify_result.transaction_no:
                tx.vnp_transaction_no = verify_result.transaction_no[:64]
            if verify_result.bank_code:
                tx.vnp_bank_code = verify_result.bank_code.strip().upper()[:32]
            if verify_result.card_type:
                tx.vnp_card_type = verify_result.card_type.strip().upper()[:32]
            repo.commit()

        return dict(IpnSuccess)
    except Exception as exc:
        logger.error(f"VNPay IPN processing error: {exc}")
        return dict(IpnUnknownError)


def _verify_stripe_webhook_signature(
    raw_body: bytes,
    sig_header: str,
    webhook_secret: str,
    *,
    tolerance_seconds: int = 300,
) -> None:
    """Verify Stripe-Signature header (HMAC-SHA256 over '{t}.{payload}') with replay tolerance."""
    if not sig_header or not webhook_secret:
        raise HTTPException(status_code=400, detail="Missing Stripe-Signature header.")
    timestamp_str: str | None = None
    v1_signatures: list[str] = []
    for part in sig_header.split(","):
        kv = part.strip().split("=", 1)
        if len(kv) != 2:
            continue
        k, v = kv[0].strip(), kv[1].strip()
        if k == "t":
            timestamp_str = v
        elif k == "v1" and v:
            v1_signatures.append(v)
    if not timestamp_str or not v1_signatures:
        raise HTTPException(status_code=400, detail="Malformed Stripe-Signature header.")
    try:
        ts_int = int(timestamp_str)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid Stripe-Signature timestamp.") from exc

    if abs(time.time() - ts_int) > tolerance_seconds:
        raise HTTPException(status_code=400, detail="Stripe webhook signature timestamp outside tolerance.")

    signed_payload = f"{timestamp_str}.".encode() + raw_body
    expected_sig = hmac.new(
        webhook_secret.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()
    if not any(hmac.compare_digest(expected_sig, cand.lower()) for cand in v1_signatures):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature.")


@router.post("/stripe/webhook")
async def stripe_webhook(
    http_request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Server-to-server Stripe Webhook handler with HMAC-SHA256 verification and replay protection."""
    import json as _json

    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
    if not webhook_secret:
        raise HTTPException(
            status_code=503,
            detail="Stripe webhook endpoint is not configured on the server.",
        )

    # Bounded streaming body read so oversized payloads are aborted with 413 before buffering RAM
    max_webhook_bytes = 512 * 1024
    chunks: list[bytes] = []
    total_bytes = 0
    async for chunk in http_request.stream():
        if not chunk:
            continue
        total_bytes += len(chunk)
        if total_bytes > max_webhook_bytes:
            raise HTTPException(status_code=413, detail="Webhook payload too large.")
        chunks.append(chunk)
    raw_body = b"".join(chunks)

    sig_header = http_request.headers.get("stripe-signature") or ""
    _verify_stripe_webhook_signature(raw_body, sig_header, webhook_secret)

    try:
        event = _json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, _json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook body.") from exc

    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Invalid Stripe event structure.")

    event_id = str(event.get("id") or "").strip()
    event_type = str(event.get("type") or "").strip()
    if not event_id or not event_type:
        raise HTTPException(status_code=400, detail="Missing Stripe event id or type.")

    repo = Repository(db)
    if not repo.record_stripe_event_if_new(event_id, event_type):
        return {"received": True, "duplicate": True, "event_id": event_id}

    data_obj = (event.get("data") or {}).get("object") or {}
    if not isinstance(data_obj, dict):
        data_obj = {}

    def _resolve_subscription_user(sub_id: str, cust_id: str) -> User | None:
        """Match by stripe_subscription_id first; only fall back to customer_id if no newer sub is active."""
        if sub_id:
            u = repo.get_user_by_stripe_subscription_id(sub_id)
            if u is not None:
                return u
        if cust_id:
            u = repo.get_user_by_stripe_customer_id(cust_id)
            if u is not None:
                if not sub_id or not u.stripe_subscription_id or u.stripe_subscription_id == sub_id:
                    return u
        return None

    try:
        if event_type == "checkout.session.completed":
            session_id = str(data_obj.get("id") or "").strip()
            payment_status = str(data_obj.get("payment_status") or "").strip().lower()
            if session_id and payment_status == "paid":
                tx = repo.get_billing_transaction_by_session(session_id)
                if tx and tx.status != "succeeded":
                    expected_cents = int(round(float(tx.amount_usd) * 100))
                    raw_total = data_obj.get("amount_total")
                    raw_currency = data_obj.get("currency")
                    # Fail closed if amount_total or currency is missing/malformed
                    actual_cents: int | None = None
                    if isinstance(raw_total, int) and not isinstance(raw_total, bool):
                        actual_cents = raw_total
                    elif isinstance(raw_total, str) and raw_total.strip().isdigit():
                        actual_cents = int(raw_total.strip())
                    actual_currency = str(raw_currency or "").strip().lower()
                    expected_currency = str(tx.currency or "usd").strip().lower()
                    if actual_cents is not None and actual_cents == expected_cents and actual_currency == expected_currency:
                        target_user = repo.get_user_by_id(tx.user_id)
                        if target_user is not None:
                            _activate_paid_transaction(
                                repo=repo,
                                db=db,
                                tx=tx,
                                target_user=target_user,
                                payment_method="card",
                                stripe_customer_id=(
                                    str(data_obj.get("customer")).strip()
                                    if isinstance(data_obj.get("customer"), str)
                                    else None
                                ),
                                stripe_subscription_id=(
                                    str(data_obj.get("subscription")).strip()
                                    if isinstance(data_obj.get("subscription"), str)
                                    else None
                                ),
                                stripe_payment_intent_id=(
                                    str(data_obj.get("payment_intent")).strip()
                                    if isinstance(data_obj.get("payment_intent"), str)
                                    else None
                                ),
                                commit=False,
                                honor_paid_webhook_promo=True,
                            )
        elif event_type in ("invoice.paid", "invoice.payment_succeeded"):
            sub_id = str(data_obj.get("subscription") or "").strip()
            cust_id = str(data_obj.get("customer") or "").strip()
            pi_id = str(data_obj.get("payment_intent") or "").strip()
            target_user = _resolve_subscription_user(sub_id, cust_id)
            if target_user is not None:
                now = datetime.now(UTC)
                latest_tx = repo.get_latest_paid_transaction_for_user(target_user.id)
                # Restore plan_tier / billing_cycle if ensure_user_quota_current() downgraded before delayed renewal webhook
                if (
                    (target_user.plan_tier or "basic").lower() == "basic"
                    and latest_tx is not None
                    and latest_tx.status == "succeeded"
                    and (latest_tx.plan_tier or "").lower() in ("pro", "ultra")
                ):
                    target_user.plan_tier = latest_tx.plan_tier.lower()
                    if not target_user.billing_cycle and latest_tx.billing_cycle:
                        target_user.billing_cycle = latest_tx.billing_cycle
                period_days = 365 if (target_user.billing_cycle or "").lower() == "annual" else 30
                new_period_end = now + timedelta(days=period_days)
                lines_data = (data_obj.get("lines") or {}).get("data") or []
                if isinstance(lines_data, list) and lines_data and isinstance(lines_data[0], dict):
                    period_obj = lines_data[0].get("period") or {}
                    raw_end = period_obj.get("end") if isinstance(period_obj, dict) else None
                    if isinstance(raw_end, (int, float)) and raw_end > now.timestamp():
                        new_period_end = datetime.fromtimestamp(float(raw_end), tz=UTC)
                target_user.subscription_status = "active"
                target_user.cancel_at_period_end = False
                target_user.current_period_end = new_period_end
                if sub_id:
                    target_user.stripe_subscription_id = sub_id[:120]
                if pi_id and latest_tx is not None:
                    # Always record the most recent invoice payment_intent for Month 2+ refund/dispute matching
                    latest_tx.stripe_payment_intent_id = pi_id[:120]
                repo.log_security_event(
                    "billing.stripe_invoice_paid",
                    target_type="user",
                    target_id=target_user.id,
                    metadata={"event_id": event_id, "subscription_id": sub_id, "payment_intent": pi_id},
                )
        elif event_type == "customer.subscription.deleted":
            sub_id = str(data_obj.get("id") or "").strip()
            cust_id = str(data_obj.get("customer") or "").strip()
            target_user = _resolve_subscription_user(sub_id, cust_id)
            if target_user is not None:
                target_user.plan_tier = "basic"
                target_user.billing_cycle = None
                target_user.subscription_status = "canceled"
                target_user.cancel_at_period_end = False
                target_user.current_period_end = None
                target_user.stripe_subscription_id = None
                repo.log_security_event(
                    "billing.stripe_subscription_deleted",
                    target_type="user",
                    target_id=target_user.id,
                    metadata={"event_id": event_id, "subscription_id": sub_id},
                )
        elif event_type in ("charge.refunded", "charge.dispute.created"):
            # Only revoke on full refund for charge.refunded; disputes always revoke immediately
            should_revoke = True
            if event_type == "charge.refunded":
                is_full_flag = data_obj.get("refunded") is True
                raw_amt = data_obj.get("amount")
                raw_ref = data_obj.get("amount_refunded")
                has_full_amounts = (
                    isinstance(raw_amt, (int, float))
                    and isinstance(raw_ref, (int, float))
                    and raw_amt > 0
                    and raw_ref >= raw_amt
                )
                # Backward-compatible when neither refunded flag nor amounts are supplied in minimal fixtures
                if "refunded" in data_obj or ("amount" in data_obj and "amount_refunded" in data_obj):
                    should_revoke = is_full_flag or has_full_amounts
            if should_revoke:
                pi_id = str(data_obj.get("payment_intent") or "").strip()
                cust_id = str(data_obj.get("customer") or "").strip()
                sub_id = str(data_obj.get("subscription") or "").strip()
                tx = repo.get_billing_transaction_by_payment_intent(pi_id) if pi_id else None
                if tx is not None:
                    tx.status = "refunded" if event_type == "charge.refunded" else "disputed"
                    target_user = repo.get_user_by_id(tx.user_id)
                else:
                    target_user = _resolve_subscription_user(sub_id, cust_id)
                    if target_user is None:
                        meta = data_obj.get("metadata")
                        if isinstance(meta, dict) and str(meta.get("user_id") or "").isdigit():
                            target_user = repo.get_user_by_id(int(meta["user_id"]))
                    # Stripe Dispute objects carry `charge` without top-level `customer`; resolve customer via Stripe API
                    if target_user is None and event_type == "charge.dispute.created":
                        charge_id = str(data_obj.get("charge") or "").strip()
                        stripe_secret = os.getenv("STRIPE_SECRET_KEY", "").strip()
                        if (
                            re.fullmatch(r"(?:ch|py)_[A-Za-z0-9_]{4,120}", charge_id)
                            and stripe_secret.startswith(_STRIPE_ALL_KEY_PREFIXES)
                        ):
                            import httpx

                            try:
                                async with httpx.AsyncClient(
                                    trust_env=False, follow_redirects=False, timeout=10.0
                                ) as sc:
                                    ch_resp = await sc.get(
                                        f"https://api.stripe.com/v1/charges/{charge_id}",
                                        auth=(stripe_secret, ""),
                                    )
                                if ch_resp.status_code == 200:
                                    ch_data = ch_resp.json()
                                    resolved_cust = str(ch_data.get("customer") or "").strip()
                                    if resolved_cust:
                                        target_user = repo.get_user_by_stripe_customer_id(
                                            resolved_cust
                                        )
                            except Exception as exc:
                                logger.warning(
                                    "Could not resolve Stripe dispute charge customer: {}", exc
                                )
                    if target_user is not None:
                        latest_tx = repo.get_latest_paid_transaction_for_user(target_user.id)
                        if latest_tx is not None:
                            latest_tx.status = "refunded" if event_type == "charge.refunded" else "disputed"
                if target_user is not None:
                    target_user.plan_tier = "basic"
                    target_user.billing_cycle = None
                    target_user.subscription_status = "canceled"
                    target_user.cancel_at_period_end = False
                    target_user.current_period_end = None
                    target_user.stripe_subscription_id = None
                    repo.log_security_event(
                        f"billing.{event_type.replace('.', '_')}",
                        target_type="user",
                        target_id=target_user.id,
                        metadata={"event_id": event_id, "payment_intent": pi_id},
                    )
        elif event_type == "invoice.payment_failed":
            sub_id = str(data_obj.get("subscription") or "").strip()
            cust_id = str(data_obj.get("customer") or "").strip()
            target_user = _resolve_subscription_user(sub_id, cust_id)
            if target_user is not None:
                target_user.subscription_status = "past_due"
                repo.log_security_event(
                    "billing.stripe_invoice_payment_failed",
                    target_type="user",
                    target_id=target_user.id,
                    metadata={"event_id": event_id, "subscription_id": sub_id},
                )

        repo.commit()
    except Exception:
        db.rollback()
        raise
    return {"received": True, "event_id": event_id, "event_type": event_type}


def _sync_live_stripe_subscription(
    sub_id: str | None,
    *,
    action: str,
) -> None:
    """Propagate cancel/reactivate mutations to Stripe API for live Stripe subscription IDs."""
    cleaned_sub = (sub_id or "").strip()
    if not cleaned_sub or not cleaned_sub.startswith("sub_") or cleaned_sub.startswith(("sub_demo_", "sub_vnp_", "sub_waiver_")):
        return
    stripe_secret = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not stripe_secret.startswith(_STRIPE_ALL_KEY_PREFIXES):
        return
    import httpx

    try:
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=10.0) as client:
            if action == "cancel_immediate":
                resp = client.delete(
                    f"https://api.stripe.com/v1/subscriptions/{cleaned_sub}",
                    auth=(stripe_secret, ""),
                )
            elif action == "cancel_at_period_end":
                resp = client.post(
                    f"https://api.stripe.com/v1/subscriptions/{cleaned_sub}",
                    auth=(stripe_secret, ""),
                    data={"cancel_at_period_end": "true"},
                )
            elif action == "reactivate":
                resp = client.post(
                    f"https://api.stripe.com/v1/subscriptions/{cleaned_sub}",
                    auth=(stripe_secret, ""),
                    data={"cancel_at_period_end": "false"},
                )
            else:
                return
        if resp.status_code >= 400:
            raise RuntimeError(f"Stripe HTTP {resp.status_code}")
    except Exception as exc:
        logger.error(f"Stripe subscription sync failed ({action}): {exc}")
        if _is_production_runtime():
            raise HTTPException(
                status_code=502,
                detail="Payment gateway is temporarily unavailable.",
            ) from exc


@router.post("/cancel")
def cancel_subscription(
    request: CancelSubscriptionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Cancel auto-renewal at period end or downgrade immediately to Basic."""
    repo = Repository(db)
    if ensure_user_quota_current(current_user):
        repo.commit()
    current_tier = (current_user.plan_tier or "basic").lower()
    if current_tier == "basic":
        raise HTTPException(
            status_code=400,
            detail="You are currently on the free Basic plan.",
        )

    _sync_live_stripe_subscription(
        current_user.stripe_subscription_id,
        action="cancel_immediate" if request.immediate else "cancel_at_period_end",
    )

    if request.immediate:
        current_user.plan_tier = "basic"
        current_user.billing_cycle = None
        current_user.subscription_status = "canceled"
        current_user.cancel_at_period_end = False
        current_user.current_period_end = None
        current_user.stripe_subscription_id = None
        msg = "Subscription canceled immediately. Your account is now on the Basic plan."
    else:
        current_user.cancel_at_period_end = True
        msg = "Subscription auto-renewal canceled. You will retain paid benefits until the end of your billing period."

    repo.log_security_event(
        "billing.subscription_canceled",
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=current_user.role,
        target_type="user",
        target_id=current_user.id,
        metadata={"immediate": bool(request.immediate), "previous_tier": current_tier},
    )
    repo.commit()
    db.refresh(current_user)

    return {
        "message": msg,
        "subscription": get_user_subscription_summary(current_user),
        "user": _to_response_dict(current_user),
    }


@router.post("/reactivate")
def reactivate_subscription(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Resume auto-renewal for a subscription scheduled to cancel at period end."""
    repo = Repository(db)
    if ensure_user_quota_current(current_user):
        repo.commit()
        db.refresh(current_user)
    if (current_user.plan_tier or "basic").lower() == "basic":
        raise HTTPException(
            status_code=400,
            detail="No active paid subscription to reactivate.",
        )
    sub_status = (current_user.subscription_status or "").strip().lower()
    if sub_status != "active" or not bool(current_user.cancel_at_period_end):
        raise HTTPException(
            status_code=400,
            detail="Only active subscriptions scheduled for cancellation can be reactivated.",
        )
    period_end = _ensure_utc(current_user.current_period_end)
    if period_end is not None and period_end <= datetime.now(UTC):
        raise HTTPException(
            status_code=400,
            detail="Your paid billing period has already expired. Please purchase a new subscription.",
        )

    _sync_live_stripe_subscription(
        current_user.stripe_subscription_id,
        action="reactivate",
    )

    current_user.cancel_at_period_end = False
    current_user.subscription_status = "active"
    repo.log_security_event(
        "billing.subscription_reactivated",
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=current_user.role,
        target_type="user",
        target_id=current_user.id,
        metadata={"plan_tier": current_user.plan_tier},
    )
    repo.commit()
    db.refresh(current_user)

    return {
        "message": "Subscription auto-renewal has been reactivated.",
        "subscription": get_user_subscription_summary(current_user),
        "user": _to_response_dict(current_user),
    }


# ---------- Admin Promo Code Management Endpoints ----------


def _validate_promo_fields(
    discount_type: str,
    discount_value: float,
    applicable_tiers: str,
    applicable_cycles: str,
) -> tuple[str, float, str, str]:
    dtype = (discount_type or "percent").strip().lower()
    if dtype not in VALID_DISCOUNT_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Invalid discount_type. Must be 'percent' or 'fixed'.",
        )
    dval = float(discount_value)
    if dtype == "percent" and (dval <= 0 or dval > 100):
        raise HTTPException(
            status_code=400,
            detail="Percentage discount must be between 1% and 100%.",
        )
    if dtype == "fixed" and (dval <= 0 or dval > 2000):
        raise HTTPException(
            status_code=400,
            detail="Fixed discount must be between $0.01 and $2,000.00 USD.",
        )

    tiers = (applicable_tiers or "all").strip().lower()
    if tiers not in VALID_APPLICABLE_TIERS:
        raise HTTPException(
            status_code=400,
            detail="Invalid applicable_tiers. Must be 'all', 'pro', or 'ultra'.",
        )

    cycles = (applicable_cycles or "all").strip().lower()
    if cycles not in VALID_APPLICABLE_CYCLES:
        raise HTTPException(
            status_code=400,
            detail="Invalid applicable_cycles. Must be 'all', 'monthly', or 'annual'.",
        )
    return dtype, dval, tiers, cycles


@router.get("/admin/promos")
def admin_list_promo_codes(
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List promotional codes and redemption telemetry (Admin only)."""
    _ = admin_user
    repo = Repository(db)
    promos = repo.list_promo_codes()[offset : offset + limit]
    return {
        "stats": repo.get_promo_summary_stats(),
        "promos": [_serialize_promo(p) for p in promos],
    }


@router.get("/admin/promos/generate-code")
def admin_generate_promo_code(
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Generate a unique 6-character uppercase alphanumeric promo code (Admin only)."""
    _ = admin_user
    repo = Repository(db)
    return {"code": repo.generate_unique_promo_code()}


@router.post("/admin/promos", status_code=201)
def admin_create_promo_code(
    request: PromoCodeCreateRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a new 4-16 character promo code (Admin only)."""
    repo = Repository(db)
    raw_code = (request.code or "").strip().upper()
    if not raw_code:
        code = repo.generate_unique_promo_code()
    else:
        if not PROMO_CODE_RE.match(raw_code):
            raise HTTPException(
                status_code=400,
                detail="Promo code must be 4-16 uppercase alphanumeric characters (A-Z, 0-9).",
            )
        code = raw_code

    if repo.get_promo_code_by_code(code) is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Promo code '{code}' already exists.",
        )

    dtype, dval, tiers, cycles = _validate_promo_fields(
        request.discount_type,
        request.discount_value,
        request.applicable_tiers,
        request.applicable_cycles,
    )

    promo = repo.create_promo_code(
        code=code,
        description=(request.description or "").strip() or None,
        discount_type=dtype,
        discount_value=dval,
        max_discount_usd=request.max_discount_usd,
        min_amount_usd=request.min_amount_usd,
        applicable_tiers=tiers,
        applicable_cycles=cycles,
        max_uses=request.max_uses,
        max_uses_per_user=request.max_uses_per_user,
        is_active=request.is_active,
        expires_at=_ensure_utc(request.expires_at),
        created_by=admin_user.id,
    )
    repo.log_security_event(
        "admin.promo_created",
        actor_id=admin_user.id,
        actor_username=admin_user.username,
        actor_role=admin_user.role,
        target_type="promo_code",
        target_id=promo.id,
        metadata={"code": promo.code, "discount_type": dtype, "discount_value": dval},
    )
    repo.commit()
    db.refresh(promo)
    return _serialize_promo(promo)


@router.patch("/admin/promos/{promo_id}")
@router.put("/admin/promos/{promo_id}")
def admin_update_promo_code(
    promo_id: Annotated[int, Path(ge=1, le=2_147_483_647)],
    request: PromoCodeUpdateRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Update an existing promo code's status, limits, or discount settings (Admin only)."""
    repo = Repository(db)
    promo = repo.get_promo_code_by_id(promo_id)
    if not promo:
        raise HTTPException(status_code=404, detail="Promo code not found")

    dtype, dval, tiers, cycles = _validate_promo_fields(
        request.discount_type if request.discount_type is not None else promo.discount_type,
        request.discount_value if request.discount_value is not None else float(promo.discount_value),
        request.applicable_tiers if request.applicable_tiers is not None else promo.applicable_tiers,
        request.applicable_cycles if request.applicable_cycles is not None else promo.applicable_cycles,
    )

    updates: dict[str, Any] = {
        "discount_type": dtype,
        "discount_value": dval,
        "applicable_tiers": tiers,
        "applicable_cycles": cycles,
    }
    fields_set = request.model_fields_set
    if "description" in fields_set:
        updates["description"] = (request.description or "").strip() or None
    if "max_discount_usd" in fields_set:
        updates["max_discount_usd"] = request.max_discount_usd
    if "min_amount_usd" in fields_set and request.min_amount_usd is not None:
        updates["min_amount_usd"] = float(request.min_amount_usd)
    if "max_uses" in fields_set:
        updates["max_uses"] = request.max_uses
    if "max_uses_per_user" in fields_set and request.max_uses_per_user is not None:
        updates["max_uses_per_user"] = int(request.max_uses_per_user)
    if "is_active" in fields_set and request.is_active is not None:
        updates["is_active"] = request.is_active
    if "expires_at" in fields_set:
        updates["expires_at"] = _ensure_utc(request.expires_at)

    updated = repo.update_promo_code(promo_id, **updates)
    repo.log_security_event(
        "admin.promo_updated",
        actor_id=admin_user.id,
        actor_username=admin_user.username,
        actor_role=admin_user.role,
        target_type="promo_code",
        target_id=promo_id,
        metadata={"code": promo.code, "fields": sorted(updates.keys())},
    )
    repo.commit()
    assert updated is not None
    db.refresh(updated)
    return _serialize_promo(updated)


@router.delete("/admin/promos/{promo_id}")
def admin_delete_promo_code(
    promo_id: Annotated[int, Path(ge=1, le=2_147_483_647)],
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Delete a promo code (Admin only)."""
    repo = Repository(db)
    promo = repo.get_promo_code_by_id(promo_id)
    if not promo:
        raise HTTPException(status_code=404, detail="Promo code not found")
    code = promo.code
    repo.delete_promo_code(promo_id)
    repo.log_security_event(
        "admin.promo_deleted",
        actor_id=admin_user.id,
        actor_username=admin_user.username,
        actor_role=admin_user.role,
        target_type="promo_code",
        target_id=promo_id,
        metadata={"code": code},
    )
    repo.commit()
    return {
        "message": f"Promo code '{code}' deleted.",
        "deleted_id": promo_id,
        "code": code,
    }
