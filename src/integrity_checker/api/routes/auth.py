"""Auth routes — login, logout, me, register, activate, forgot-password, reset-password."""

from __future__ import annotations

import ipaddress
import logging
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import bcrypt
import httpx
import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as SqlSession

from integrity_checker.api.deps import get_current_user, get_db
from integrity_checker.api.services.email_service import get_email_service
from integrity_checker.billing.plans import (
    ensure_user_quota_current,
    get_user_subscription_summary,
)
from integrity_checker.config import get_settings, is_production_env, is_test_runtime
from integrity_checker.db.models import ApiKey, AuthToken, User
from integrity_checker.db.repository import Repository

logger = logging.getLogger(__name__)

router = APIRouter()

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]+$")
_USERNAME_FORMAT_ERROR_DETAIL = (
    "Username must be 3-50 characters, start and end with a letter or number, "
    "and contain only letters, numbers, dots, underscores, or hyphens."
)

_RESERVED_USERNAMES = frozenset(
    {
        "admin",
        "administrator",
        "teacher",
        "user",
        "root",
        "system",
        "support",
        "citra",
        "api",
        "auth",
        "me",
        "null",
        "undefined",
    }
)


def _is_valid_username_format(username: str) -> bool:
    """Validate username is 3-50 chars, [a-zA-Z0-9._-], no leading/trailing punctuation or '..'."""
    if len(username) < 3 or len(username) > 50:
        return False
    if not _USERNAME_RE.match(username):
        return False
    if username[0] in "._-" or username[-1] in "._-":
        return False
    if ".." in username:
        return False
    return True


def _is_reserved_username(username: str) -> bool:
    """Return True if username is a reserved system/demo handle (case-insensitive)."""
    normalized = username.strip().lower()
    return normalized in _RESERVED_USERNAMES or normalized in _get_hardcoded_users()


_COMMON_WEAK_PASSWORDS: frozenset[str] = frozenset(
    {
        "password",
        "password1",
        "password123",
        "12345678",
        "123456789",
        "1234567890",
        "qwerty123",
        "qwertyuiop",
        "admin1234",
        "welcome1",
        "welcome123",
        "letmein1",
        "iloveyou",
        "abc12345",
        "citra123",
        "citra2026",
        "student123",
    }
)


def _validate_password(password: str, *, min_length: int = 8) -> None:
    """Validate password against null bytes, whitespace, min length, common passwords, and bcrypt 72-byte limit."""
    if "\x00" in password:
        raise HTTPException(
            status_code=400,
            detail="Password contains invalid null characters.",
        )
    if not password.strip():
        raise HTTPException(
            status_code=400,
            detail="Password cannot be blank or whitespace only.",
        )
    if len(password) < min_length:
        raise HTTPException(
            status_code=400,
            detail=f"Password must be at least {min_length} characters long.",
        )
    if len(password.encode("utf-8")) > 72:
        raise HTTPException(
            status_code=400,
            detail="Password cannot exceed 72 UTF-8 bytes.",
        )
    if password.strip().lower() in _COMMON_WEAK_PASSWORDS:
        raise HTTPException(
            status_code=400,
            detail="This password is too common. Please choose a stronger password.",
        )


class _SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding window rate limiter for auth endpoints."""

    MAX_KEYS: int = 4096

    def __init__(
        self,
        max_attempts: int = 10,
        window_seconds: float = 60.0,
        max_keys: int = MAX_KEYS,
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._attempts: OrderedDict[str, list[float]] = OrderedDict()
        self._lock = threading.Lock()
        self.enforce_in_tests: bool = False

    def _evict_expired_and_cap_unlocked(self, cutoff: float) -> None:
        expired_keys = [
            k
            for k, ts_list in self._attempts.items()
            if not ts_list or ts_list[-1] <= cutoff
        ]
        for k in expired_keys:
            self._attempts.pop(k, None)
        while len(self._attempts) > self.max_keys:
            self._attempts.popitem(last=False)

    def _is_enforced(self) -> bool:
        if self.enforce_in_tests:
            return True
        if (
            "_login_rate_limiter" in globals()
            and _login_rate_limiter is not self
            and _login_rate_limiter.enforce_in_tests
        ):
            return True
        return not is_test_runtime()

    def check(self, key: str) -> None:
        """Raise HTTP 429 if key has exceeded max_attempts within window_seconds."""
        if not self._is_enforced():
            return
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            history = [t for t in self._attempts.get(key, []) if t > cutoff]
            if not history:
                self._attempts.pop(key, None)
                return
            self._attempts[key] = history
            self._attempts.move_to_end(key)
            if len(history) >= self.max_attempts:
                raise HTTPException(
                    status_code=429,
                    detail="Too many authentication attempts. Please try again in a minute.",
                )

    def record_failure(self, key: str) -> None:
        """Record a failed attempt for key."""
        if not self._is_enforced():
            return
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            history = [t for t in self._attempts.get(key, []) if t > cutoff]
            history.append(now)
            self._attempts[key] = history
            self._attempts.move_to_end(key)
            if len(self._attempts) > self.max_keys:
                self._evict_expired_and_cap_unlocked(cutoff)

    def hit(self, key: str) -> None:
        """Atomically check and consume one attempt for endpoints where every request counts."""
        if not self._is_enforced():
            return
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            history = [t for t in self._attempts.get(key, []) if t > cutoff]
            if len(history) >= self.max_attempts:
                self._attempts[key] = history
                self._attempts.move_to_end(key)
                raise HTTPException(
                    status_code=429,
                    detail="Too many authentication attempts. Please try again in a minute.",
                )
            history.append(now)
            self._attempts[key] = history
            self._attempts.move_to_end(key)
            if len(self._attempts) > self.max_keys:
                self._evict_expired_and_cap_unlocked(cutoff)

    def reset(self, key: str) -> None:
        """Clear attempts for key after a successful login."""
        with self._lock:
            self._attempts.pop(key, None)

    def clear_all(self) -> None:
        with self._lock:
            self._attempts.clear()
        if "_login_rate_limiter" in globals() and self is _login_rate_limiter:
            for sibling in (
                globals().get("_login_ip_rate_limiter"),
                globals().get("_register_rate_limiter"),
                globals().get("_resend_activation_rate_limiter"),
                globals().get("_forgot_password_rate_limiter"),
                globals().get("_token_verify_rate_limiter"),
            ):
                if sibling is not None and sibling is not self:
                    sibling.clear_all()


_login_rate_limiter = _SlidingWindowRateLimiter(max_attempts=10, window_seconds=60.0)
_login_ip_rate_limiter = _SlidingWindowRateLimiter(max_attempts=30, window_seconds=60.0)
_register_rate_limiter = _SlidingWindowRateLimiter(max_attempts=5, window_seconds=60.0)
_resend_activation_rate_limiter = _SlidingWindowRateLimiter(max_attempts=5, window_seconds=60.0)
_forgot_password_rate_limiter = _SlidingWindowRateLimiter(max_attempts=5, window_seconds=60.0)
_token_verify_rate_limiter = _SlidingWindowRateLimiter(max_attempts=10, window_seconds=60.0)

_DUMMY_BCRYPT_HASH: bytes = bcrypt.hashpw(
    b"citra-dummy-timing-equalizer-password", bcrypt.gensalt()
)


def _normalize_valid_ip(raw_ip: str | None) -> str | None:
    """Return normalized IP string if ``raw_ip`` is a valid IPv4/IPv6 address, else None."""
    if not raw_ip:
        return None
    cand = raw_ip.strip()
    if not cand:
        return None
    try:
        return str(ipaddress.ip_address(cand))
    except ValueError:
        return None


def _is_trusted_proxy_peer(host: str) -> bool:
    """Return True if ``host`` is a local/Docker reverse proxy or Starlette testclient."""
    if not host:
        return False
    if host in ("testclient", "localhost"):
        return True
    try:
        addr = ipaddress.ip_address(host)
        return bool(addr.is_loopback or addr.is_private)
    except ValueError:
        return False


def _extract_client_ip(http_request: Request | None) -> str:
    """Extract client IP using spoof-resistant X-Real-IP / trusted-proxy semantics."""
    if http_request is None or not hasattr(http_request, "headers"):
        return "unknown"

    client_obj = getattr(http_request, "client", None)
    client_host = (
        str(client_obj.host).strip()
        if client_obj and getattr(client_obj, "host", None)
        else ""
    )

    # Only inspect forwarded headers when the immediate socket peer is a trusted proxy
    if _is_trusted_proxy_peer(client_host):
        explicit_xff = os.getenv("TRUST_X_FORWARDED_FOR", "").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        # In cloud-LB deployments (TRUST_X_FORWARDED_FOR=true), prefer rightmost X-Forwarded-For
        # so an untrusted client cannot spoof X-Real-IP past a load balancer that only sets XFF.
        if explicit_xff:
            forwarded = (http_request.headers.get("x-forwarded-for") or "").strip()
            if forwarded:
                valid_ips = [
                    norm
                    for part in forwarded.split(",")
                    if (norm := _normalize_valid_ip(part)) is not None
                ]
                if valid_ips:
                    return valid_ips[-1]
        else:
            real_ip = _normalize_valid_ip(http_request.headers.get("x-real-ip"))
            if real_ip:
                return real_ip

        if client_host == "testclient":
            forwarded = (http_request.headers.get("x-forwarded-for") or "").strip()
            if forwarded:
                valid_ips = [
                    norm
                    for part in forwarded.split(",")
                    if (norm := _normalize_valid_ip(part)) is not None
                ]
                if valid_ips:
                    return valid_ips[-1]

    if client_host:
        return client_host
    return "unknown"


def resolve_rate_limit_key(
    prefix: str,
    http_request: Request | None,
    user: User | None = None,
) -> str:
    """Resolve a campus-NAT-safe rate limit key: prefer authenticated ``user:<id>`` over client IP.

    Prevents 40 students/reviewers behind one shared university NAT IP from colliding on a
    single IP rate-limit bucket while keeping anonymous traffic IP-keyed.
    """
    if user is not None and getattr(user, "id", None) is not None:
        return f"{prefix}:user:{user.id}"

    if http_request is not None and hasattr(http_request, "headers"):
        raw_auth = (http_request.headers.get("authorization") or "").strip()
        if raw_auth.startswith("Bearer "):
            candidate_tok = raw_auth[7:].strip()
            if candidate_tok and not candidate_tok.startswith(("citra_live_", "sha256:")):
                try:
                    settings = get_settings()
                    claims = jwt.decode(
                        candidate_tok,
                        settings.auth.jwt_secret,
                        algorithms=["HS256"],
                    )
                    sub = str(claims.get("sub") or "").strip()
                    if sub:
                        return f"{prefix}:user:{sub}"
                except jwt.InvalidTokenError:
                    pass

    return f"{prefix}:ip:{_extract_client_ip(http_request)}"


def is_demo_admin_restricted(user: User | None) -> bool:
    """Return True when DEMO_USERS_ENABLED is explicitly active and caller is the demo admin account."""
    if user is None:
        return False
    raw_flag = os.getenv("DEMO_USERS_ENABLED", "").strip().lower()
    if raw_flag not in ("true", "1", "yes"):
        return False
    if not _is_demo_enabled():
        return False
    email = (getattr(user, "email", None) or "").strip().lower()
    return email == HARDCODED_USER_EMAILS["admin"]


def _is_demo_enabled() -> bool:
    """Check if demo users (admin/teacher/user) are enabled at runtime.

    In production, demo users are OFF by default unless the operator explicitly sets
    ``DEMO_USERS_ENABLED=true`` (honoring quick demo-login deployments while keeping
    debug/outbox endpoints strictly disabled in production).
    """
    settings = get_settings()
    app_env = (os.getenv("APP_ENV") or settings.app.env or "").strip().lower()
    demo_enabled = os.getenv("DEMO_USERS_ENABLED", "").strip().lower()

    # Disabled explicitly
    if demo_enabled in ("false", "0", "no"):
        return False

    # Enabled explicitly (honored in all environments including production demo deployments)
    if demo_enabled in ("true", "1", "yes"):
        return True

    # Never auto-enable in production when DEMO_USERS_ENABLED is unset
    if is_production_env(app_env):
        return False

    # Auto-enable in test/dev environments
    if app_env in ("test", "testing", "development", "dev") or is_test_runtime():
        return True

    return False


def _get_hardcoded_users() -> dict[str, tuple[str, str]]:
    """Load hardcoded credentials if demo mode is enabled."""
    if not _is_demo_enabled():
        return {}

    return {
        "admin": ("admin123", "admin"),
        "teacher": ("teacher123", "teacher"),
        "user": ("user123", "user"),
    }


# Load hardcoded users - this is checked at runtime via _is_demo_enabled()
# Keeping this for backwards compatibility, but login should use _get_hardcoded_users()
HARDCODED_USERS: dict[str, tuple[str, str]] = {}  # Will be checked via _is_demo_enabled() in login

# Default emails for the hardcoded demo users (assigned on first login)
HARDCODED_USER_EMAILS = {
    "admin": "admin@example.com",
    "teacher": "teacher@example.com",
    "user": "user@example.com",
}

# Default full names for the hardcoded demo users
HARDCODED_USER_FULL_NAMES = {
    "admin": "Administrator",
    "teacher": "Demo Teacher",
    "user": "Demo User",
}


CURRENT_PRIVACY_POLICY_VERSION = "1.0"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class GoogleLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credential: str | None = Field(default=None, max_length=8192)
    access_token: str | None = Field(default=None, max_length=4096)
    code: str | None = Field(default=None, max_length=2048)
    redirect_uri: str | None = Field(default=None, max_length=512)
    privacy_consent: bool | None = None
    privacy_policy_version: str | None = Field(default=None, max_length=20)


class GoogleConfigResponse(BaseModel):
    enabled: bool
    client_id: str | None = None


class PublicAuthConfigResponse(BaseModel):
    demo_mode: bool
    google_enabled: bool
    google_client_id: str | None = None


class DemoStatusResponse(BaseModel):
    demo_mode: bool


class LoginResponse(BaseModel):
    token: str
    user: dict


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)
    institution: str | None = Field(default=None, max_length=255)
    lang: str = Field(default="vi", max_length=10)
    privacy_consent: bool = False
    privacy_policy_version: str | None = Field(default=None, max_length=20)


class RegisterResponse(BaseModel):
    message: str
    username: str
    email: str
    requires_activation: bool = True
    email_sent: bool = True


class ActivateAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=512)


class ActivateAccountResponse(BaseModel):
    message: str
    username: str
    email: str
    activated: bool = True
    already_active: bool = False


class ResendActivationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identifier: str = Field(min_length=1, max_length=255)
    lang: str = Field(default="vi", max_length=10)


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    lang: str = Field(default="vi", max_length=10)


class VerifyResetTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=512)


class VerifyResetTokenResponse(BaseModel):
    valid: bool
    username: str | None = None
    email: str | None = None
    reason: str | None = None
    message: str


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=512)
    new_password: str = Field(min_length=6, max_length=128)
    lang: str = Field(default="vi", max_length=10)


class UserResponse(BaseModel):
    id: int
    username: str
    email: str | None = None
    full_name: str | None = None
    role: str
    is_active: bool = True
    email_verified: bool = True
    auth_provider: str = "local"
    google_linked: bool = False
    has_password: bool = True
    can_set_username: bool = False
    needs_onboarding: bool = False
    avatar_url: str | None = None
    last_login_at: str | None = None
    created_at: str | None = None
    institution: str | None = None
    can_override_verdicts: bool = False
    plan_tier: str = "basic"
    billing_cycle: str | None = None
    subscription_status: str = "active"
    cancel_at_period_end: bool = False
    current_period_end: str | None = None
    quota: dict | None = None
    privacy_consented_at: str | None = None
    privacy_policy_version: str | None = None


class MessageResponse(BaseModel):
    message: str


def _hash_password(password: str, *, min_length: int = 8) -> str:
    _validate_password(password, min_length=min_length)
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode()


def _verify_password(password: str, hashed: str) -> bool:
    pw_bytes = password.encode("utf-8")
    if (
        not hashed
        or len(pw_bytes) > 72
        or not hashed.startswith(("$2a$", "$2b$", "$2y$"))
    ):
        bcrypt.checkpw(pw_bytes[:72], _DUMMY_BCRYPT_HASH)
        return False
    try:
        return bcrypt.checkpw(pw_bytes, hashed.encode("utf-8"))
    except (ValueError, TypeError):
        bcrypt.checkpw(pw_bytes[:72], _DUMMY_BCRYPT_HASH)
        return False


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def _safe_send_email(fn, *args, **kwargs) -> None:
    """Execute an email send callable safely in a background task without crashing the worker."""
    try:
        fn(*args, **kwargs)
    except Exception as exc:
        logger.warning(
            "Background email dispatch failed (%s): %s",
            getattr(fn, "__name__", fn),
            exc,
        )


def _optional_http_request(request: Request) -> Request:
    return request


def _optional_background_tasks(background_tasks: BackgroundTasks) -> BackgroundTasks:
    return background_tasks


def _dispatch_email_task(
    background_tasks: BackgroundTasks | None,
    fn,
    *args,
    **kwargs,
) -> bool:
    """Schedule email sending via FastAPI BackgroundTasks when available, or run safely inline."""
    if isinstance(background_tasks, BackgroundTasks):
        background_tasks.add_task(_safe_send_email, fn, *args, **kwargs)
        return True
    try:
        fn(*args, **kwargs)
        return True
    except Exception as exc:
        logger.warning(
            "Email dispatch failed (%s): %s",
            getattr(fn, "__name__", fn),
            exc,
        )
        return False


def _to_response_dict(user: User) -> dict:
    sub = get_user_subscription_summary(user)
    provider = getattr(user, "auth_provider", None) or "local"
    google_linked = bool(getattr(user, "google_id", None)) or ("google" in provider)
    username_customized = bool(getattr(user, "username_customized", True))
    has_password = "local" in provider
    can_set_username = google_linked and not username_customized
    needs_onboarding = (provider == "google") and not username_customized
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": bool(user.is_active),
        "email_verified": bool(getattr(user, "email_verified", True)),
        "auth_provider": provider,
        "google_linked": google_linked,
        "has_password": has_password,
        "can_set_username": can_set_username,
        "needs_onboarding": needs_onboarding,
        "avatar_url": user.avatar_path,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "institution": user.institution,
        "can_override_verdicts": bool(user.can_override_verdicts),
        "plan_tier": sub["plan_tier"],
        "billing_cycle": sub["billing_cycle"],
        "subscription_status": sub["subscription_status"],
        "cancel_at_period_end": sub["cancel_at_period_end"],
        "current_period_end": sub["current_period_end"],
        "quota": sub["quota"],
        "privacy_consented_at": (
            consented_dt.isoformat()
            if isinstance((consented_dt := getattr(user, "privacy_consented_at", None)), datetime)
            else None
        ),
        "privacy_policy_version": getattr(user, "privacy_policy_version", None),
    }


def _create_token(user: User) -> tuple[str, datetime]:
    settings = get_settings()
    expires_at = datetime.now(UTC) + timedelta(hours=settings.auth.token_expire_hours)
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),  # JWT requires sub to be a string
        "username": user.username,
        "role": user.role,
        "exp": expires_at,
        "iat": now,
        # Cryptographically random jti ensures unpredictable unique token IDs
        "jti": secrets.token_hex(16),
    }
    token = jwt.encode(payload, settings.auth.jwt_secret, algorithm="HS256")
    return token, expires_at


@router.post("/login", response_model=LoginResponse)
def login(
    request: LoginRequest,
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Login with username/email and password.

    Supports both hardcoded demo credentials (admin/user) and any user stored in
    the database. If a user exists in the DB, their stored password hash is used
    (allowing admin-created users and password changes to work). Hardcoded credentials
    create the user on first login if needed.
    """
    repo = Repository(db)
    user: User | None = None
    identifier = request.username.strip()
    client_ip = _extract_client_ip(http_request)
    rate_key = f"{client_ip}:{identifier.lower()}"
    _login_ip_rate_limiter.check(client_ip)
    _login_rate_limiter.check(rate_key)

    # Check DB first by username, then by email if identifier contains '@'
    db_user = repo.get_user_by_username(identifier)
    if not db_user and "@" in identifier:
        db_user = repo.get_user_by_email(identifier)

    if db_user:
        user = db_user
        if not _verify_password(request.password, user.password_hash):
            _login_ip_rate_limiter.record_failure(client_ip)
            _login_rate_limiter.record_failure(rate_key)
            repo.log_security_event(
                "auth.login_failed",
                actor_id=user.id,
                actor_username=user.username,
                actor_role=user.role,
                ip_address=client_ip,
                metadata={"reason": "invalid_password"},
            )
            repo.commit()
            raise HTTPException(status_code=401, detail="Invalid username or password")
        if not user.is_active:
            if not getattr(user, "email_verified", True):
                raise HTTPException(
                    status_code=403,
                    detail="ACCOUNT_NOT_ACTIVATED: Account is not activated yet. Please check your email for the activation link.",
                )
            raise HTTPException(
                status_code=403,
                detail="ACCOUNT_DEACTIVATED: Your account has been deactivated by an administrator.",
            )
    else:
        # Equalize response timing against bcrypt checkpw to prevent username enumeration
        bcrypt.checkpw(request.password.encode("utf-8")[:72], _DUMMY_BCRYPT_HASH)
        # No DB user — check hardcoded credentials (for demo/admin accounts)
        hardcoded_users = _get_hardcoded_users()
        if identifier not in hardcoded_users:
            _login_ip_rate_limiter.record_failure(client_ip)
            _login_rate_limiter.record_failure(rate_key)
            repo.log_security_event(
                "auth.login_failed",
                actor_username=identifier[:120],
                ip_address=client_ip,
                metadata={"reason": "unknown_account"},
            )
            repo.commit()
            raise HTTPException(status_code=401, detail="Invalid username or password")
        expected_password, role = hardcoded_users[identifier]
        if not secrets.compare_digest(request.password, expected_password):
            _login_ip_rate_limiter.record_failure(client_ip)
            _login_rate_limiter.record_failure(rate_key)
            repo.log_security_event(
                "auth.login_failed",
                actor_username=identifier[:120],
                ip_address=client_ip,
                metadata={"reason": "invalid_demo_password"},
            )
            repo.commit()
            raise HTTPException(status_code=401, detail="Invalid username or password")
        # Create DB entry on first login for hardcoded demo users (allows 7-char demo 'user123')
        password_hash = _hash_password(request.password, min_length=6)
        user = repo.create_user(
            username=identifier,
            password_hash=password_hash,
            role=role,
            email=HARDCODED_USER_EMAILS.get(identifier),
            full_name=HARDCODED_USER_FULL_NAMES.get(identifier),
            is_active=True,
            email_verified=True,
        )

    _login_rate_limiter.reset(rate_key)

    # Stamp last_login_at every login
    repo.update_last_login(user.id)

    # Create session
    token, expires_at = _create_token(user)
    repo.create_session(user.id, token, expires_at)
    repo.log_security_event(
        "auth.login_success",
        actor_id=user.id,
        actor_username=user.username,
        actor_role=user.role,
        ip_address=client_ip,
    )
    repo.commit()

    return LoginResponse(token=token, user=_to_response_dict(user))


_DEFAULT_GOOGLE_CLIENT_ID = (
    "429053368516-7uia3j5uavajvbkhd7hq6lih9a65n22u.apps.googleusercontent.com"
)
_DISABLED_GOOGLE_SENTINELS = frozenset({"disabled", "false", "none", "off", "0"})


def _get_google_client_config() -> tuple[str, str]:
    """Return (google_client_id, google_client_secret) from env, settings, or .env."""
    settings = get_settings()
    app_env = (os.getenv("APP_ENV") or settings.app.env or "").strip().lower()
    is_prod_env = app_env in ("production", "prod", "live")

    if "GOOGLE_CLIENT_ID" in os.environ:
        client_id = os.environ["GOOGLE_CLIENT_ID"].strip()
    else:
        client_id = (settings.auth.google_client_id or "").strip()

    if client_id.lower() in _DISABLED_GOOGLE_SENTINELS:
        return "", ""
    if client_id.startswith("your-google-client-id"):
        client_id = ""

    if "GOOGLE_CLIENT_SECRET" in os.environ:
        client_secret = os.environ["GOOGLE_CLIENT_SECRET"].strip()
    else:
        client_secret = (settings.auth.google_client_secret or "").strip()
    if client_secret.startswith("your-google-client-secret"):
        client_secret = ""

    explicit_env_cid = "GOOGLE_CLIENT_ID" in os.environ
    if not client_id and not is_test_runtime() and not is_prod_env and not explicit_env_cid:
        try:
            from dotenv import dotenv_values

            from integrity_checker.config import PROJECT_ROOT

            for candidate_env in (PROJECT_ROOT / ".env", Path(".env")):
                if candidate_env.exists():
                    vals = dotenv_values(candidate_env)
                    file_cid = (vals.get("GOOGLE_CLIENT_ID") or "").strip()
                    file_csec = (vals.get("GOOGLE_CLIENT_SECRET") or "").strip()
                    if file_cid.lower() in _DISABLED_GOOGLE_SENTINELS:
                        return "", ""
                    if file_cid and not file_cid.startswith("your-google-client-id"):
                        client_id = file_cid
                    if file_csec and not file_csec.startswith("your-google-client-secret"):
                        client_secret = client_secret or file_csec
                    if client_id:
                        break
        except Exception:
            pass

    if not client_id or client_id.startswith("your-google-client-id"):
        if is_prod_env or is_test_runtime():
            return "", ""
        client_id = _DEFAULT_GOOGLE_CLIENT_ID

    return client_id, client_secret


def _verify_google_payload(
    request: GoogleLoginRequest,
    client_id: str,
    client_secret: str,
) -> dict:
    """Verify Google ID token, OAuth2 access_token, or authorization code with Google APIs."""
    id_token = (request.credential or "").strip()
    access_token = (request.access_token or "").strip()
    auth_code = (request.code or "").strip()

    if not id_token and not access_token and not auth_code:
        raise HTTPException(
            status_code=400,
            detail="Missing Google authentication token (credential, access_token, or code).",
        )

    try:
        with httpx.Client(timeout=10.0) as client:
            if auth_code:
                if not client_secret:
                    raise HTTPException(
                        status_code=400,
                        detail="GOOGLE_CLIENT_SECRET is required on the server for authorization code exchange.",
                    )
                token_resp = client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "code": auth_code,
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "redirect_uri": request.redirect_uri or "postmessage",
                        "grant_type": "authorization_code",
                    },
                )
                if token_resp.status_code != 200:
                    raise HTTPException(
                        status_code=401,
                        detail="Invalid or expired Google authorization code.",
                    )
                token_data = token_resp.json()
                access_token = (token_data.get("access_token") or "").strip()
                id_token = (token_data.get("id_token") or "").strip()
                if not access_token and not id_token:
                    raise HTTPException(
                        status_code=401,
                        detail="Google token exchange did not return a valid token.",
                    )

            if id_token and not access_token:
                info_resp = client.get(
                    "https://oauth2.googleapis.com/tokeninfo",
                    params={"id_token": id_token},
                )
                if info_resp.status_code != 200:
                    raise HTTPException(
                        status_code=401,
                        detail="Invalid or expired Google ID token.",
                    )
                info = info_resp.json()
                token_aud = info.get("aud")
                if client_id and token_aud != client_id:
                    raise HTTPException(
                        status_code=401,
                        detail="Google ID token audience mismatch.",
                    )
                token_iss = info.get("iss")
                if token_iss and token_iss not in (
                    "accounts.google.com",
                    "https://accounts.google.com",
                ):
                    raise HTTPException(
                        status_code=401,
                        detail="Invalid Google ID token issuer.",
                    )
                return info

            # Verify access_token audience and fetch userinfo
            token_check = client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"access_token": access_token},
            )
            if token_check.status_code != 200:
                raise HTTPException(
                    status_code=401,
                    detail="Invalid or expired Google access token.",
                )
            token_meta = token_check.json()
            token_aud = (
                token_meta.get("aud")
                or token_meta.get("azp")
                or token_meta.get("issued_to")
            )
            if client_id and token_aud != client_id:
                raise HTTPException(
                    status_code=401,
                    detail="Google access token audience mismatch.",
                )

            userinfo_resp = client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if userinfo_resp.status_code != 200:
                raise HTTPException(
                    status_code=401,
                    detail="Failed to retrieve Google user profile.",
                )
            userinfo = userinfo_resp.json()
            meta_sub = str(token_meta.get("sub") or "").strip()
            info_sub = str(userinfo.get("sub") or "").strip()
            if meta_sub and info_sub and meta_sub != info_sub:
                raise HTTPException(
                    status_code=401,
                    detail="Google token subject mismatch.",
                )
            return userinfo
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Google OAuth verification failed: %s", exc)
        raise HTTPException(
            status_code=502,
            detail="Could not reach Google authentication servers. Please try again.",
        ) from exc


def _generate_unique_google_username(
    repo: Repository, email: str, full_name: str | None
) -> str:
    """Generate a unique valid username (3-50 chars, [a-zA-Z0-9._-]) from a Google email."""
    local_part = email.split("@", 1)[0].lower()
    cleaned = re.sub(r"[^a-z0-9._-]", "_", local_part)
    cleaned = re.sub(r"\.{2,}", ".", cleaned)
    cleaned = re.sub(r"_{2,}", "_", cleaned).strip("._-")
    if len(cleaned) < 3:
        if full_name:
            slug = re.sub(r"[^a-z0-9]", "", full_name.lower())
            cleaned = f"{cleaned}_{slug}".strip("._-")
        if len(cleaned) < 3:
            cleaned = f"user_{cleaned}".strip("._-") if cleaned else "scholar"
        if len(cleaned) < 3:
            cleaned = "scholar"
    base = cleaned[:42].strip("._-") or "scholar"
    candidate = base
    suffix = 1
    while repo.get_user_by_username(candidate) or _is_reserved_username(candidate):
        candidate = f"{base}_{suffix}"
        suffix += 1
    return candidate


@router.get("/google/config", response_model=GoogleConfigResponse)
def get_google_auth_config():
    """Return public Google OAuth configuration (whether enabled and client_id)."""
    client_id, _ = _get_google_client_config()
    return GoogleConfigResponse(
        enabled=bool(client_id),
        client_id=client_id or None,
    )


@router.get("/config", response_model=PublicAuthConfigResponse)
def get_public_auth_config():
    """Return public auth configuration including Public Demo mode and Google OAuth flags."""
    client_id, _ = _get_google_client_config()
    return PublicAuthConfigResponse(
        demo_mode=_is_demo_enabled(),
        google_enabled=bool(client_id),
        google_client_id=client_id or None,
    )


@router.get("/demo-status", response_model=DemoStatusResponse)
def get_demo_status():
    """Return whether public demo accounts are enabled on this deployment."""
    return DemoStatusResponse(demo_mode=_is_demo_enabled())


@router.post("/google", response_model=LoginResponse)
def google_login(
    request: GoogleLoginRequest,
    background_tasks: BackgroundTasks | None = Depends(_optional_background_tasks),
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Sign in or register with a Google account (ID token, access token, or auth code)."""
    client_id, client_secret = _get_google_client_config()
    if not client_id:
        raise HTTPException(
            status_code=503,
            detail="GOOGLE_NOT_CONFIGURED: Google Sign-In is not configured on the server (missing GOOGLE_CLIENT_ID).",
        )

    client_ip = _extract_client_ip(http_request)
    google_ip_key = f"google:{client_ip}"
    _login_rate_limiter.check(google_ip_key)
    try:
        profile = _verify_google_payload(request, client_id, client_secret)
    except HTTPException as exc:
        if exc.status_code in (400, 401, 403):
            _login_rate_limiter.record_failure(google_ip_key)
        raise

    google_id = str(profile.get("sub") or "").strip()
    email = str(profile.get("email") or "").strip().lower()
    email_verified = profile.get("email_verified") in (True, "true", "True", 1, "1")
    full_name = str(profile.get("name") or "").strip() or None
    picture = str(profile.get("picture") or "").strip() or None

    if not google_id or not email:
        raise HTTPException(
            status_code=400,
            detail="Google account did not provide a valid user ID and email address.",
        )

    if not email_verified:
        raise HTTPException(
            status_code=403,
            detail="Google email address is not verified.",
        )

    rate_key = f"google:{email}"
    _login_rate_limiter.check(rate_key)

    repo = Repository(db)
    user = repo.get_user_by_google_id(google_id)
    if not user:
        user = repo.get_user_by_email(email)

    if user:
        existing_gid = getattr(user, "google_id", None)
        if existing_gid and existing_gid != google_id:
            raise HTTPException(
                status_code=403,
                detail="This email is already linked to a different Google account.",
            )

        # Check if account was deactivated by an administrator
        if not user.is_active and getattr(user, "email_verified", True):
            raise HTTPException(
                status_code=403,
                detail="ACCOUNT_DEACTIVATED: Your account has been deactivated by an administrator.",
            )

        was_unverified = not bool(getattr(user, "email_verified", True))
        current_provider = getattr(user, "auth_provider", None) or "local"
        if was_unverified and current_provider == "local" and not existing_gid:
            from integrity_checker.db.models import Class, ClassMembership, EssayRecord

            has_existing_data = (
                db.scalars(
                    select(EssayRecord.id).where(EssayRecord.user_id == user.id).limit(1)
                ).first()
                is not None
                or db.scalars(
                    select(ClassMembership.id)
                    .where(ClassMembership.student_id == user.id)
                    .limit(1)
                ).first()
                is not None
                or db.scalars(
                    select(Class.id).where(Class.teacher_id == user.id).limit(1)
                ).first()
                is not None
            )
            if has_existing_data:
                # Detach unverified pre-squatted email from populated local account
                db.execute(
                    delete(AuthToken).where(
                        AuthToken.user_id == user.id,
                        AuthToken.token_type == "activation",
                    )
                )
                user.email = None
                user.email_verified = True
                db.flush()
                user = None

    if user:
        # Prevent OAuth Pre-Hijacking: if local email was never verified, wipe local password
        # and revoke any prior sessions, API keys, and pending auth tokens on that row.
        was_unverified = not bool(getattr(user, "email_verified", True))
        existing_gid = getattr(user, "google_id", None)
        updates: dict = {}
        if existing_gid != google_id:
            updates["google_id"] = google_id
        current_provider = getattr(user, "auth_provider", None) or "local"
        if was_unverified:
            updates["password_hash"] = ""
            updates["auth_provider"] = "google"
            updates["is_active"] = True
            updates["email_verified"] = True
            updates["username_customized"] = False
            updates["google_onboarded"] = False
            if full_name:
                updates["full_name"] = full_name[:120]
            repo.delete_user_sessions(user.id)
            db.execute(delete(ApiKey).where(ApiKey.user_id == user.id))
            db.execute(delete(AuthToken).where(AuthToken.user_id == user.id))
        else:
            if "google" not in current_provider:
                updates["auth_provider"] = (
                    f"{current_provider},google" if current_provider else "google"
                )
            if not user.is_active:
                updates["is_active"] = True
            if not user.full_name and full_name:
                updates["full_name"] = full_name[:120]
        if not user.avatar_path and picture and picture.startswith("https://"):
            updates["avatar_path"] = picture[:500]
        if request.privacy_consent and not getattr(user, "privacy_consented_at", None):
            updates["privacy_consented_at"] = datetime.now(UTC)
            updates["privacy_policy_version"] = (
                request.privacy_policy_version or CURRENT_PRIVACY_POLICY_VERSION
            )[:20]
        if updates:
            user = repo.update_user(user.id, **updates) or user

        # If this Google-only account has never received an initial password setup email, send one
        if (getattr(user, "auth_provider", None) == "google") and user.email:
            latest_tok = repo.get_latest_auth_token_for_user(user.id, "password_reset")
            if not latest_tok:
                setup_expires = datetime.now(UTC) + timedelta(hours=24)
                setup_token, _ = repo.create_auth_token(
                    user.id, "password_reset", setup_expires
                )
                _dispatch_email_task(
                    background_tasks,
                    get_email_service().send_google_welcome_email,
                    to_email=user.email,
                    username=user.username,
                    full_name=user.full_name,
                    raw_token=setup_token,
                    lang="vi",
                )
    else:
        username = _generate_unique_google_username(repo, email, full_name)
        random_password_hash = _hash_password(secrets.token_urlsafe(32))
        safe_picture = (
            picture[:500] if picture and picture.startswith("https://") else None
        )
        consented_at = datetime.now(UTC) if request.privacy_consent else None
        policy_ver = (
            (request.privacy_policy_version or CURRENT_PRIVACY_POLICY_VERSION)[:20]
            if request.privacy_consent
            else None
        )
        user = repo.create_user(
            username=username,
            password_hash=random_password_hash,
            role="user",
            email=email,
            full_name=full_name[:120] if full_name else None,
            avatar_path=safe_picture,
            is_active=True,
            email_verified=True,
            google_id=google_id,
            auth_provider="google",
            username_customized=False,
            privacy_consented_at=consented_at,
            privacy_policy_version=policy_ver,
        )
        # Issue a 24-hour initial password setup token and email the link to the user's Google email
        setup_expires = datetime.now(UTC) + timedelta(hours=24)
        setup_token, _ = repo.create_auth_token(user.id, "password_reset", setup_expires)
        _dispatch_email_task(
            background_tasks,
            get_email_service().send_google_welcome_email,
            to_email=email,
            username=username,
            full_name=user.full_name,
            raw_token=setup_token,
            lang="vi",
        )

    _login_rate_limiter.reset(google_ip_key)
    _login_rate_limiter.reset(rate_key)
    repo.update_last_login(user.id)

    token, expires_at = _create_token(user)
    repo.create_session(user.id, token, expires_at)
    repo.log_security_event(
        "auth.google_login_success",
        actor_id=user.id,
        actor_username=user.username,
        actor_role=user.role,
        ip_address=_extract_client_ip(http_request),
    )
    repo.commit()

    return LoginResponse(token=token, user=_to_response_dict(user))


@router.post("/register", response_model=RegisterResponse)
def register(
    request: RegisterRequest,
    background_tasks: BackgroundTasks | None = Depends(_optional_background_tasks),
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Self-register a new account (creates inactive user and sends HTML activation email)."""
    client_ip = _extract_client_ip(http_request)
    _register_rate_limiter.hit(f"register:{client_ip}")

    if not request.privacy_consent:
        raise HTTPException(
            status_code=400,
            detail="PRIVACY_CONSENT_REQUIRED: You must agree to the Personal Data Protection Policy before creating an account.",
        )

    username = request.username.strip()
    if not _is_valid_username_format(username):
        raise HTTPException(
            status_code=400,
            detail=_USERNAME_FORMAT_ERROR_DETAIL,
        )

    email = request.email.strip().lower()
    repo = Repository(db)

    if repo.get_user_by_username(username) or _is_reserved_username(username):
        raise HTTPException(status_code=400, detail="Username already exists")

    if repo.get_user_by_email(email):
        raise HTTPException(status_code=400, detail="Email already registered")

    password_hash = _hash_password(request.password)
    full_name = request.full_name.strip() if request.full_name else None
    institution = request.institution.strip() if request.institution else None
    policy_version = (
        request.privacy_policy_version or CURRENT_PRIVACY_POLICY_VERSION
    ).strip()[:20]

    user = repo.create_user(
        username=username,
        password_hash=password_hash,
        role="user",
        email=email,
        full_name=full_name,
        institution=institution,
        is_active=False,
        email_verified=False,
        privacy_consented_at=datetime.now(UTC),
        privacy_policy_version=policy_version,
    )

    settings = get_settings()
    expires_at = datetime.now(UTC) + timedelta(hours=settings.auth.activation_expire_hours)
    raw_token, _ = repo.create_auth_token(user.id, "activation", expires_at)
    repo.commit()

    email_sent = _dispatch_email_task(
        background_tasks,
        get_email_service().send_activation_email,
        to_email=email,
        username=username,
        full_name=full_name,
        raw_token=raw_token,
        institution=institution,
        lang=request.lang,
    )

    repo.log_security_event(
        "auth.register",
        actor_id=user.id,
        actor_username=user.username,
        actor_role=user.role,
        ip_address=_extract_client_ip(http_request),
    )
    repo.commit()
    return RegisterResponse(
        message="Account created successfully. Please check your email to activate your account.",
        username=username,
        email=email,
        requires_activation=True,
        email_sent=email_sent,
    )


def _perform_account_activation(raw_token: str, db) -> ActivateAccountResponse:
    repo = Repository(db)
    token_row = repo.get_auth_token(raw_token, "activation")
    if not token_row:
        raise HTTPException(status_code=400, detail="Invalid activation token.")

    user = repo.get_user_by_id(token_row.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if token_row.used_at is not None:
        if user.is_active and getattr(user, "email_verified", False):
            return ActivateAccountResponse(
                message="Account is already activated. You can sign in now.",
                username=user.username,
                email=user.email or "",
                activated=True,
                already_active=True,
            )
        raise HTTPException(
            status_code=400,
            detail="This activation link has already been used. Please request a new activation email.",
        )

    now = datetime.now(UTC)
    if _ensure_utc(token_row.expires_at) < now:
        raise HTTPException(
            status_code=400,
            detail="Activation link has expired. Please request a new activation email.",
        )

    repo.update_user(user.id, is_active=True, email_verified=True)
    repo.mark_auth_token_used(token_row)
    repo.commit()

    return ActivateAccountResponse(
        message="Account activated successfully! You can now sign in.",
        username=user.username,
        email=user.email or "",
        activated=True,
        already_active=False,
    )


@router.post("/activate", response_model=ActivateAccountResponse)
def activate_account(
    request: ActivateAccountRequest,
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Activate an account using the one-time token sent via email."""
    client_ip = _extract_client_ip(http_request)
    _token_verify_rate_limiter.hit(f"activate:{client_ip}")
    return _perform_account_activation(request.token, db)


@router.get("/activate", response_model=ActivateAccountResponse, deprecated=True)
def activate_account_get(
    token: str = Query(..., min_length=1, max_length=512),
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Deprecated GET variant of account activation (use POST /api/auth/activate)."""
    client_ip = _extract_client_ip(http_request)
    _token_verify_rate_limiter.hit(f"activate:{client_ip}")
    return _perform_account_activation(token, db)


@router.post("/resend-activation", response_model=MessageResponse)
def resend_activation(
    request: ResendActivationRequest,
    background_tasks: BackgroundTasks | None = Depends(_optional_background_tasks),
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Resend the account activation email by email or username without enumerating accounts."""
    client_ip = _extract_client_ip(http_request)
    _resend_activation_rate_limiter.hit(f"resend:{client_ip}")

    generic_msg = (
        "If an unactivated account matches that username or email, "
        "a new activation email has been sent."
    )
    identifier = request.identifier.strip()
    repo = Repository(db)

    user = (
        repo.get_user_by_email(identifier)
        if "@" in identifier
        else repo.get_user_by_username(identifier)
    )
    if not user:
        user = repo.get_user_by_username(identifier) or repo.get_user_by_email(identifier)

    if not user or not user.email:
        return MessageResponse(message=generic_msg)

    if getattr(user, "email_verified", True):
        return MessageResponse(message=generic_msg)

    now = datetime.now(UTC)
    if not is_test_runtime():
        latest = repo.get_latest_auth_token_for_user(user.id, "activation")
        if latest and (now - _ensure_utc(latest.created_at)).total_seconds() < 60:
            return MessageResponse(message=generic_msg)

    settings = get_settings()
    expires_at = now + timedelta(hours=settings.auth.activation_expire_hours)
    raw_token, _ = repo.create_auth_token(user.id, "activation", expires_at)
    repo.commit()

    _dispatch_email_task(
        background_tasks,
        get_email_service().send_activation_email,
        to_email=user.email,
        username=user.username,
        full_name=user.full_name,
        raw_token=raw_token,
        institution=user.institution,
        lang=request.lang,
    )

    return MessageResponse(message=generic_msg)


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    request: ForgotPasswordRequest,
    background_tasks: BackgroundTasks | None = Depends(_optional_background_tasks),
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Issue a one-time password reset token and send the HTML reset email."""
    client_ip = _extract_client_ip(http_request)
    _forgot_password_rate_limiter.hit(f"forgot:{client_ip}")

    email = request.email.strip().lower()
    repo = Repository(db)
    user = repo.get_user_by_email(email)

    generic_msg = "If an account with that email exists, a password reset link has been sent."
    if not user or not user.email:
        return MessageResponse(message=generic_msg)

    now = datetime.now(UTC)
    if not is_test_runtime():
        latest = repo.get_latest_auth_token_for_user(user.id, "password_reset")
        if latest and (now - _ensure_utc(latest.created_at)).total_seconds() < 30:
            # Return identical 200 response to avoid account enumeration oracle
            return MessageResponse(message=generic_msg)

    settings = get_settings()
    expires_at = now + timedelta(minutes=settings.auth.reset_expire_minutes)
    raw_token, _ = repo.create_auth_token(user.id, "password_reset", expires_at)
    repo.commit()

    _dispatch_email_task(
        background_tasks,
        get_email_service().send_password_reset_email,
        to_email=user.email,
        username=user.username,
        full_name=user.full_name,
        raw_token=raw_token,
        lang=request.lang,
    )

    repo.log_security_event(
        "auth.forgot_password_requested",
        actor_id=user.id,
        actor_username=user.username,
        actor_role=user.role,
        ip_address=_extract_client_ip(http_request),
    )
    repo.commit()
    return MessageResponse(message=generic_msg)


def _perform_verify_reset_token(token: str, db) -> VerifyResetTokenResponse:
    repo = Repository(db)
    token_row = repo.get_auth_token(token, "password_reset")
    if not token_row:
        return VerifyResetTokenResponse(
            valid=False,
            reason="invalid",
            message="Invalid password reset link.",
        )

    if token_row.used_at is not None:
        return VerifyResetTokenResponse(
            valid=False,
            reason="used",
            message="This password reset link has already been used.",
        )

    now = datetime.now(UTC)
    if _ensure_utc(token_row.expires_at) < now:
        return VerifyResetTokenResponse(
            valid=False,
            reason="expired",
            message="This password reset link has expired.",
        )

    user = repo.get_user_by_id(token_row.user_id)
    if not user:
        return VerifyResetTokenResponse(
            valid=False,
            reason="invalid",
            message="User account not found.",
        )
    if not user.is_active and getattr(user, "email_verified", True):
        return VerifyResetTokenResponse(
            valid=False,
            reason="deactivated",
            message="Account has been deactivated by an administrator.",
        )

    return VerifyResetTokenResponse(
        valid=True,
        username=user.username,
        email=user.email,
        message="Token is valid.",
    )


@router.post("/verify-reset-token", response_model=VerifyResetTokenResponse)
def verify_reset_token_post(
    request: VerifyResetTokenRequest,
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Verify password reset token via POST JSON body (avoids leaking secret token in URL/logs)."""
    client_ip = _extract_client_ip(http_request)
    _token_verify_rate_limiter.hit(f"verify_reset:{client_ip}")
    return _perform_verify_reset_token(request.token, db)


@router.get("/verify-reset-token", response_model=VerifyResetTokenResponse, deprecated=True)
def verify_reset_token(
    token: str = Query(..., min_length=1, max_length=512),
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Legacy GET variant — prefer POST /api/auth/verify-reset-token."""
    client_ip = _extract_client_ip(http_request)
    _token_verify_rate_limiter.hit(f"verify_reset:{client_ip}")
    return _perform_verify_reset_token(token, db)


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    request: ResetPasswordRequest,
    background_tasks: BackgroundTasks | None = Depends(_optional_background_tasks),
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Reset a user's password using a valid password_reset token and revoke all sessions & API keys."""
    client_ip = _extract_client_ip(http_request)
    _token_verify_rate_limiter.hit(f"reset_pw:{client_ip}")

    repo = Repository(db)
    token_row = repo.get_auth_token(request.token, "password_reset")
    if not token_row:
        raise HTTPException(status_code=400, detail="Invalid password reset token.")

    if token_row.used_at is not None:
        raise HTTPException(
            status_code=400,
            detail="This password reset link has already been used.",
        )

    now = datetime.now(UTC)
    if _ensure_utc(token_row.expires_at) < now:
        raise HTTPException(
            status_code=400,
            detail="Password reset link has expired. Please request a new one.",
        )

    user = repo.get_user_by_id(token_row.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if not user.is_active and getattr(user, "email_verified", True):
        raise HTTPException(
            status_code=403,
            detail="ACCOUNT_DEACTIVATED: Your account has been deactivated by an administrator.",
        )

    update_fields: dict = {"password_hash": _hash_password(request.new_password)}
    # If user had not activated via email yet, proving email ownership via reset link activates it
    if not getattr(user, "email_verified", True):
        update_fields["email_verified"] = True
        update_fields["is_active"] = True
    if getattr(user, "auth_provider", "local") == "google":
        update_fields["auth_provider"] = "local,google"
        update_fields["google_onboarded"] = True

    repo.update_user(user.id, **update_fields)
    repo.mark_auth_token_used(token_row)
    repo.delete_user_sessions(user.id)
    repo.revoke_user_api_keys(user.id)
    repo.log_security_event(
        "auth.password_reset",
        actor_id=user.id,
        actor_username=user.username,
        actor_role=user.role,
        target_type="user",
        target_id=user.id,
        ip_address=client_ip,
    )
    repo.commit()

    if user.email:
        _dispatch_email_task(
            background_tasks,
            get_email_service().send_password_changed_email,
            to_email=user.email,
            username=user.username,
            full_name=user.full_name,
            lang=request.lang,
        )

    return MessageResponse(
        message="Password has been reset successfully. You can now sign in with your new password."
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    authorization: str | None = Header(None),
    http_request: Request | None = Depends(_optional_http_request),
    db=Depends(get_db),
):
    """Logout current user.

    Gracefully handles missing/invalid/expired tokens by just deleting the session
    if it exists. This ensures the client-side logout always succeeds.
    """
    repo = Repository(db)

    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
        # Require a structurally valid signed JWT (ignoring exp) before revoking DB sessions
        # so a leaked DB sha256 digest can never be replayed to log out arbitrary users.
        if token and not token.startswith("sha256:"):
            settings = get_settings()
            try:
                jwt.decode(
                    token,
                    settings.auth.jwt_secret,
                    algorithms=["HS256"],
                    options={"verify_exp": False},
                )
            except jwt.InvalidTokenError:
                token = ""
        else:
            token = ""
        if token:
            sess = repo.get_session_by_token(token)
            if sess is not None:
                repo.log_security_event(
                    "auth.logout",
                    actor_id=sess.user_id,
                    ip_address=_extract_client_ip(http_request),
                )
                repo.delete_session(token)

    repo.commit()
    return MessageResponse(message="Logged out successfully")


@router.get("/me", response_model=UserResponse)
def get_me(
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """Get current user info (full profile)."""
    if isinstance(db, SqlSession) and ensure_user_quota_current(current_user):
        db.commit()
    return UserResponse(**_to_response_dict(current_user))


@router.get("/dev/latest-email")
def get_latest_dev_email(email: str = Query(..., min_length=3)):
    """Dev/test-only helper to inspect the latest transactional email sent to an address.

    Strictly disabled (HTTP 404) in production unconditionally — even if
    ``DEMO_USERS_ENABLED=true`` is set for quick demo-account logins (SEC-CRIT-01).
    """
    settings = get_settings()
    app_env = (os.getenv("APP_ENV") or settings.app.env or "").strip().lower()
    if is_production_env(app_env):
        raise HTTPException(status_code=404, detail="Not found")
    if app_env not in ("development", "dev", "test", "testing") and not is_test_runtime():
        raise HTTPException(status_code=404, detail="Not found")
    if not settings.app.debug and not is_test_runtime():
        raise HTTPException(status_code=404, detail="Not found")

    target = email.strip().lower()
    outbox = get_email_service().outbox
    for msg in reversed(outbox):
        if msg.to_email.strip().lower() == target:
            return {
                "to_email": msg.to_email,
                "subject": msg.subject,
                "template_type": msg.template_type,
                "action_url": msg.action_url,
                "token": msg.token,
                "delivered_via_smtp": msg.delivered_via_smtp,
                "sent_at": msg.sent_at.isoformat(),
            }
    raise HTTPException(status_code=404, detail="No email found for recipient")
