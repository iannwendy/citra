"""User management routes (admin + self-service).

Admin endpoints under ``/api/users`` (CRUD for all users) require admin role.
Self-service endpoints under ``/api/users/me`` allow any authenticated user
to view/update their own profile, upload avatar, change password.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Header,
    HTTPException,
    Path,
    Query,
    Request,
    UploadFile,
)
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session as SqlSession

from integrity_checker.api.deps import get_current_user, get_db, require_admin
from integrity_checker.api.routes.auth import (
    _USERNAME_FORMAT_ERROR_DETAIL,
    CURRENT_PRIVACY_POLICY_VERSION,
    _create_token,
    _dispatch_email_task,
    _ensure_utc,
    _extract_client_ip,
    _hash_password,
    _is_reserved_username,
    _is_valid_username_format,
    _optional_background_tasks,
    _optional_http_request,
    _resend_activation_rate_limiter,
    _SlidingWindowRateLimiter,
    _verify_password,
)
from integrity_checker.api.services.avatar_service import get_avatar_service
from integrity_checker.api.services.email_service import get_email_service
from integrity_checker.billing.plans import (
    PLAN_TIERS,
    ensure_user_quota_current,
    get_user_subscription_summary,
)
from integrity_checker.config import get_settings, is_test_runtime
from integrity_checker.db.models import VALID_USER_ROLES, User
from integrity_checker.db.models import Session as SessionModel
from integrity_checker.db.repository import Repository, hash_session_token

logger = logging.getLogger(__name__)
router = APIRouter()

_sensitive_user_action_limiter = _SlidingWindowRateLimiter(max_attempts=10, window_seconds=60.0)
_api_key_create_limiter = _SlidingWindowRateLimiter(max_attempts=30, window_seconds=60.0)
_PositiveInt32Path = Annotated[int, Path(ge=1, le=2_147_483_647)]


# ---------- Schemas ----------


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=6, max_length=128)
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, max_length=120)
    role: str = Field(default="user", max_length=30)
    is_active: bool = True
    institution: str | None = Field(default=None, max_length=255)
    can_override_verdicts: bool | None = None
    plan_tier: str | None = Field(default=None, max_length=30)


class UserUpdate(BaseModel):
    """Admin full-update — all fields optional except what's being changed."""

    model_config = ConfigDict(extra="forbid")
    username: str | None = Field(default=None, min_length=3, max_length=50)
    password: str | None = Field(default=None, min_length=6, max_length=128)
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, max_length=120)
    role: str | None = Field(default=None, max_length=30)
    is_active: bool | None = None
    institution: str | None = Field(default=None, max_length=255)
    can_override_verdicts: bool | None = None
    plan_tier: str | None = Field(default=None, max_length=30)


class UserSelfUpdate(BaseModel):
    """Self-service profile update — allows one-time username setup for Google accounts."""

    model_config = ConfigDict(extra="forbid")
    username: str | None = Field(default=None, min_length=3, max_length=50)
    email: EmailStr | None = None
    current_password: str | None = Field(default=None, max_length=256)
    full_name: str | None = Field(default=None, max_length=120)
    complete_onboarding: bool | None = None
    privacy_consent: bool | None = None
    privacy_policy_version: str | None = Field(default=None, max_length=20)


class DeleteMyAccountRequest(BaseModel):
    """Confirmation payload for self-service account deletion & consent withdrawal."""

    model_config = ConfigDict(extra="forbid")
    current_password: str | None = Field(default=None, max_length=256)
    confirm_username: str | None = Field(default=None, max_length=50)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str | None = Field(default=None, max_length=256)
    new_password: str = Field(min_length=6, max_length=128)


class PasswordSetupEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lang: str = Field(default="vi", max_length=10)


class PasswordChangeResponse(BaseModel):
    message: str
    token: str | None = None


class UserResponse(BaseModel):
    id: int
    username: str
    email: str | None
    full_name: str | None
    role: str
    is_active: bool
    email_verified: bool = True
    auth_provider: str = "local"
    google_linked: bool = False
    has_password: bool = True
    can_set_username: bool = False
    needs_onboarding: bool = False
    avatar_url: str | None
    last_login_at: str | None
    created_at: str | None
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


class ApiKeyCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    expires_in_days: int = Field(default=90, ge=1, le=365)


# ---------- Helpers ----------


def _to_response(user: User) -> UserResponse:
    sub = get_user_subscription_summary(user)
    provider = getattr(user, "auth_provider", None) or "local"
    google_linked = bool(getattr(user, "google_id", None)) or ("google" in provider)
    username_customized = bool(getattr(user, "username_customized", True))
    has_password = "local" in provider
    can_set_username = google_linked and not username_customized
    needs_onboarding = (provider == "google") and not username_customized
    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=bool(user.is_active),
        email_verified=bool(getattr(user, "email_verified", True)),
        auth_provider=provider,
        google_linked=google_linked,
        has_password=has_password,
        can_set_username=can_set_username,
        needs_onboarding=needs_onboarding,
        avatar_url=user.avatar_path,
        last_login_at=user.last_login_at.isoformat() if user.last_login_at else None,
        created_at=user.created_at.isoformat() if user.created_at else None,
        institution=user.institution,
        can_override_verdicts=bool(user.can_override_verdicts),
        plan_tier=sub["plan_tier"],
        billing_cycle=sub["billing_cycle"],
        subscription_status=sub["subscription_status"],
        cancel_at_period_end=sub["cancel_at_period_end"],
        current_period_end=sub["current_period_end"],
        quota=sub["quota"],
        privacy_consented_at=(
            consented_dt.isoformat()
            if isinstance((consented_dt := getattr(user, "privacy_consented_at", None)), datetime)
            else None
        ),
        privacy_policy_version=getattr(user, "privacy_policy_version", None),
    )


# ---------- Admin endpoints (existing, extended) ----------


@router.get("", response_model=list[UserResponse])
def list_users(
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    admin: User = Depends(require_admin),
    db=Depends(get_db),
):
    """List users with bounded pagination (admin only)."""
    _ = admin
    repo = Repository(db)
    users = repo.get_all_users(limit=limit, offset=offset)
    return [_to_response(u) for u in users]


@router.post("", response_model=UserResponse)
def create_user(
    request: UserCreate,
    background_tasks: BackgroundTasks | None = Depends(_optional_background_tasks),
    admin: User = Depends(require_admin),
    db=Depends(get_db),
):
    """Create new user (admin only)."""
    repo = Repository(db)
    clean_username = request.username.strip()
    if not _is_valid_username_format(clean_username):
        raise HTTPException(status_code=400, detail=_USERNAME_FORMAT_ERROR_DETAIL)
    clean_email = str(request.email).strip().lower() if request.email else None

    if repo.get_user_by_username(clean_username):
        raise HTTPException(status_code=400, detail="Username already exists")

    if clean_email and repo.get_user_by_email(clean_email):
        raise HTTPException(status_code=400, detail="Email already exists")

    if request.role not in VALID_USER_ROLES:
        raise HTTPException(
            status_code=400,
            detail=f"Role must be one of {list(VALID_USER_ROLES)}",
        )
    if request.plan_tier is not None and request.plan_tier not in PLAN_TIERS:
        raise HTTPException(
            status_code=400,
            detail=f"plan_tier must be one of {list(PLAN_TIERS)}",
        )

    password_hash = _hash_password(request.password)
    user = repo.create_user(
        username=clean_username,
        password_hash=password_hash,
        role=request.role,
        email=clean_email,
        full_name=request.full_name,
        is_active=request.is_active,
        institution=request.institution,
        can_override_verdicts=request.can_override_verdicts,
        plan_tier=request.plan_tier,
    )
    raw_activation_token: str | None = None
    if clean_email and not request.is_active:
        settings = get_settings()
        expires_at = datetime.now(UTC) + timedelta(
            hours=settings.auth.activation_expire_hours
        )
        raw_activation_token, _ = repo.create_auth_token(
            user.id, "activation", expires_at
        )
    repo.log_security_event(
        "admin.user_created",
        actor_id=admin.id,
        actor_username=admin.username,
        actor_role=admin.role,
        target_type="user",
        target_id=user.id,
        metadata={"username": user.username, "role": user.role, "plan_tier": user.plan_tier},
    )
    repo.commit()
    if clean_email and raw_activation_token is not None:
        _dispatch_email_task(
            background_tasks,
            get_email_service().send_activation_email,
            to_email=clean_email,
            username=user.username,
            full_name=user.full_name,
            raw_token=raw_activation_token,
            institution=user.institution,
            lang="vi",
        )
    return _to_response(user)


@router.put("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: _PositiveInt32Path,
    request: UserUpdate,
    admin: User = Depends(require_admin),
    db=Depends(get_db),
):
    """Update user (admin only)."""
    repo = Repository(db)

    existing = repo.get_user_by_id(user_id)
    if not existing:
        raise HTTPException(status_code=404, detail="User not found")

    update_data: dict = {}

    if request.username is not None:
        clean_username = request.username.strip()
        if not _is_valid_username_format(clean_username):
            raise HTTPException(status_code=400, detail=_USERNAME_FORMAT_ERROR_DETAIL)
        if clean_username != existing.username:
            dup = repo.get_user_by_username(clean_username)
            if dup and dup.id != user_id:
                raise HTTPException(status_code=400, detail="Username already exists")
            update_data["username"] = clean_username

    if request.email is not None:
        clean_email = str(request.email).strip().lower()
        if clean_email != (existing.email or "").strip().lower():
            dup = repo.get_user_by_email(clean_email)
            if dup and dup.id != user_id:
                raise HTTPException(status_code=400, detail="Email already exists")
            update_data["email"] = clean_email

    if request.full_name is not None:
        update_data["full_name"] = request.full_name

    if request.role is not None:
        if request.role not in VALID_USER_ROLES:
            raise HTTPException(
                status_code=400,
                detail=f"Role must be one of {list(VALID_USER_ROLES)}",
            )
        # Prevent admin from demoting themselves or another admin away from
        # the only admin account — would lock them out of the system.
        if existing.role == "admin" and request.role != "admin":
            if existing.id == admin.id:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot demote yourself from admin",
                )
            # Count remaining active admins; if this would be the last one, refuse.
            active_admins = [
                u for u in repo.get_all_users() if u.role == "admin" and u.is_active
            ]
            if len(active_admins) <= 1:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot demote the last active admin",
                )
        update_data["role"] = request.role

    if request.is_active is not None:
        if not request.is_active and existing.id == admin.id:
            raise HTTPException(
                status_code=400,
                detail="Cannot deactivate your own account",
            )
        update_data["is_active"] = request.is_active

    if request.institution is not None:
        update_data["institution"] = request.institution

    if request.can_override_verdicts is not None:
        update_data["can_override_verdicts"] = request.can_override_verdicts

    if request.plan_tier is not None:
        if request.plan_tier not in PLAN_TIERS:
            raise HTTPException(
                status_code=400,
                detail=f"plan_tier must be one of {list(PLAN_TIERS)}",
            )
        update_data["plan_tier"] = request.plan_tier

    if request.password is not None:
        update_data["password_hash"] = _hash_password(request.password)

    user = repo.update_user(user_id, **update_data)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if (
        request.is_active is False
        or request.password is not None
        or request.role is not None
        or "email" in update_data
    ):
        repo.delete_user_sessions(user_id)
        repo.revoke_user_api_keys(user_id)
    repo.log_security_event(
        "admin.user_updated",
        actor_id=admin.id,
        actor_username=admin.username,
        actor_role=admin.role,
        target_type="user",
        target_id=user_id,
        metadata={"fields": sorted(k for k in update_data if k != "password_hash")},
    )
    repo.commit()
    return _to_response(user)


@router.delete("/me", response_model=MessageResponse)
def delete_my_account(
    request: DeleteMyAccountRequest | None = None,
    http_request: Request | None = Depends(_optional_http_request),
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """Self-service account deletion & consent withdrawal (Luật 91/2025/QH15, NĐ 356/2025/NĐ-CP).

    NOTE: Registered BEFORE ``DELETE /{user_id}`` so FastAPI matches ``/me`` as a
    literal segment instead of parsing ``"me"`` as an integer ``user_id``.
    """
    _sensitive_user_action_limiter.hit(f"delete_me:{current_user.id}")
    repo = Repository(db)

    if current_user.role == "admin":
        active_admins = [
            u for u in repo.get_all_users() if u.role == "admin" and u.is_active
        ]
        if len(active_admins) <= 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot delete the last active admin account.",
            )

    provider = getattr(current_user, "auth_provider", None) or "local"
    has_password = "local" in provider
    body = request or DeleteMyAccountRequest()

    if has_password:
        if not body.current_password or not _verify_password(
            body.current_password, current_user.password_hash
        ):
            raise HTTPException(
                status_code=400,
                detail="Current password is incorrect.",
            )
    else:
        confirmed = (body.confirm_username or "").strip()
        if not confirmed or confirmed != current_user.username:
            raise HTTPException(
                status_code=400,
                detail="Please enter your exact username to confirm account deletion.",
            )

    repo.log_security_event(
        "user.self_deleted",
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=current_user.role,
        target_type="user",
        target_id=current_user.id,
        ip_address=_extract_client_ip(http_request),
    )
    repo.delete_user_sessions(current_user.id)
    repo.revoke_user_api_keys(current_user.id)
    success = repo.delete_user(current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="User not found")
    repo.commit()
    return MessageResponse(
        message="Your account and personal data have been permanently deleted."
    )


@router.delete("/{user_id}", response_model=MessageResponse)
def delete_user(
    user_id: _PositiveInt32Path,
    admin: User = Depends(require_admin),
    db=Depends(get_db),
):
    """Delete user (admin only). Cannot delete yourself."""
    if admin.id == user_id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")

    repo = Repository(db)
    user = repo.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    target_username = user.username
    target_role = user.role

    # Best-effort: clean up avatar file
    if user.avatar_path:
        get_avatar_service().delete(user.avatar_path)

    repo.log_security_event(
        "admin.user_deleted",
        actor_id=admin.id,
        actor_username=admin.username,
        actor_role=admin.role,
        target_type="user",
        target_id=user_id,
        metadata={"deleted_username": target_username, "deleted_role": target_role},
    )
    success = repo.delete_user(user_id)
    if not success:
        raise HTTPException(status_code=404, detail="User not found")
    repo.commit()
    return MessageResponse(message=f"User {user_id} deleted")


# ---------- Self-service endpoints ----------


@router.get("/me", response_model=UserResponse)
def get_me(
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """Get current user full profile."""
    if isinstance(db, SqlSession) and ensure_user_quota_current(current_user):
        db.commit()
    return _to_response(current_user)


@router.patch("/me", response_model=UserResponse)
def update_me(
    request: UserSelfUpdate,
    background_tasks: BackgroundTasks | None = Depends(_optional_background_tasks),
    authorization: str | None = Header(None),
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """Update own profile (and allow one-time username customization for Google accounts)."""
    repo = Repository(db)

    update_data: dict = {}
    provider = getattr(current_user, "auth_provider", None) or "local"
    google_linked = bool(getattr(current_user, "google_id", None)) or ("google" in provider)
    can_set_username = google_linked and not bool(getattr(current_user, "username_customized", True))

    if request.username is not None:
        new_username = request.username.strip()
        if not _is_valid_username_format(new_username):
            raise HTTPException(status_code=400, detail=_USERNAME_FORMAT_ERROR_DETAIL)
        if new_username != current_user.username:
            if not can_set_username:
                raise HTTPException(
                    status_code=400,
                    detail="Username cannot be changed after initial setup.",
                )
            dup_user = repo.get_user_by_username(new_username)
            if (dup_user and dup_user.id != current_user.id) or _is_reserved_username(new_username):
                raise HTTPException(status_code=400, detail="Username already exists")
            update_data["username"] = new_username
            update_data["username_customized"] = True
            update_data["google_onboarded"] = True
        elif can_set_username:
            update_data["username_customized"] = True
            update_data["google_onboarded"] = True

    if request.complete_onboarding:
        update_data["username_customized"] = True
        update_data["google_onboarded"] = True

    if request.privacy_consent is False:
        raise HTTPException(
            status_code=400,
            detail="PRIVACY_CONSENT_REQUIRED: Privacy policy consent is required.",
        )
    if request.privacy_consent is True:
        update_data["privacy_consented_at"] = datetime.now(UTC)
        update_data["privacy_policy_version"] = (
            request.privacy_policy_version or CURRENT_PRIVACY_POLICY_VERSION
        ).strip()[:20]

    email_changed_to: str | None = None
    if request.email is not None:
        normalized_email = str(request.email).strip().lower()
        current_email = (current_user.email or "").strip().lower()
        if normalized_email != current_email:
            if google_linked and current_email:
                raise HTTPException(
                    status_code=400,
                    detail="Email address is linked to Google Sign-In and cannot be changed.",
                )
            has_local_password = "local" in provider and bool(current_user.password_hash)
            # Rate-limit BEFORE bcrypt verification to prevent unlimited password brute-force / CPU DoS
            _sensitive_user_action_limiter.hit(f"email_change_pw:{current_user.id}")
            if has_local_password:
                if not request.current_password or not _verify_password(
                    request.current_password, current_user.password_hash
                ):
                    raise HTTPException(
                        status_code=400,
                        detail="Current password is required to change your email address.",
                    )
            _resend_activation_rate_limiter.hit(f"email_change:{current_user.id}")
            if not is_test_runtime():
                latest_tok = repo.get_latest_auth_token_for_user(
                    current_user.id, "activation"
                )
                if (
                    latest_tok
                    and (datetime.now(UTC) - _ensure_utc(latest_tok.created_at)).total_seconds()
                    < 60
                ):
                    raise HTTPException(
                        status_code=429,
                        detail="Please wait 60 seconds before changing your email address again.",
                    )
            dup = repo.get_user_by_email(normalized_email)
            if dup and dup.id != current_user.id:
                raise HTTPException(status_code=400, detail="Email already exists")
            update_data["email"] = normalized_email
            update_data["email_verified"] = False
            email_changed_to = normalized_email

    if request.full_name is not None:
        update_data["full_name"] = request.full_name.strip()

    if update_data:
        user = repo.update_user(current_user.id, **update_data)
        raw_activation_token: str | None = None
        if email_changed_to is not None:
            current_bearer = (
                authorization[7:].strip()
                if isinstance(authorization, str)
                and authorization.startswith("Bearer ")
                and not authorization[7:].strip().startswith("citra_live_")
                else None
            )
            sess_query = db.query(SessionModel).filter(
                SessionModel.user_id == current_user.id
            )
            if current_bearer:
                current_hashed = hash_session_token(current_bearer)
                sess_query = sess_query.filter(
                    SessionModel.token.notin_([current_hashed, current_bearer])
                )
            sess_query.delete(synchronize_session=False)
            repo.revoke_user_api_keys(current_user.id)

            settings = get_settings()
            expires_at = datetime.now(UTC) + timedelta(
                hours=settings.auth.activation_expire_hours
            )
            raw_activation_token, _ = repo.create_auth_token(
                current_user.id, "activation", expires_at
            )
            repo.log_security_event(
                "user.email_changed",
                actor_id=current_user.id,
                actor_username=current_user.username,
                actor_role=current_user.role,
                target_type="user",
                target_id=current_user.id,
            )
        repo.commit()
        if email_changed_to is not None and raw_activation_token is not None:
            target_user = user or current_user
            _dispatch_email_task(
                background_tasks,
                get_email_service().send_activation_email,
                to_email=email_changed_to,
                username=target_user.username,
                full_name=target_user.full_name,
                raw_token=raw_activation_token,
                institution=target_user.institution,
                lang="vi",
            )
        if user:
            return _to_response(user)

    return _to_response(current_user)


@router.post("/me/avatar", response_model=UserResponse)
async def upload_my_avatar(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """Upload avatar for the current user. Max 2MB, JPG/PNG/WEBP only."""
    import asyncio

    from integrity_checker.api.services.avatar_service import MAX_BYTES

    _sensitive_user_action_limiter.hit(f"avatar_upload:{current_user.id}")
    avatar_svc = get_avatar_service()
    mime = file.content_type or ""

    # Read in bounded chunks up to MAX_BYTES + 1 to prevent memory exhaustion
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_BYTES:
            raise HTTPException(
                status_code=400,
                detail=f"Avatar file too large. Max size is {MAX_BYTES} bytes (2MB)",
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    def _validate_and_save() -> str:
        avatar_svc.validate(mime, len(content), content)
        return avatar_svc.save(current_user.id, content, mime)

    try:
        avatar_url = await asyncio.to_thread(_validate_and_save)
    except ValueError as exc:
        logger.warning("Avatar upload validation failed for user %s: %s", current_user.id, exc)
        msg_lower = str(exc).lower()
        if "empty" in msg_lower:
            safe_detail = "Avatar file cannot be empty."
        elif "too large" in msg_lower or "max size" in msg_lower:
            safe_detail = f"Avatar file too large. Max size is {MAX_BYTES} bytes (2MB)."
        elif "does not match" in msg_lower:
            safe_detail = "Invalid avatar image: file content does not match declared image type."
        elif "unsupported" in msg_lower or "type" in msg_lower or "mime" in msg_lower:
            safe_detail = "Unsupported avatar file type. Allowed types: JPEG, PNG, WEBP."
        else:
            safe_detail = "Invalid or corrupted avatar image file."
        raise HTTPException(status_code=400, detail=safe_detail) from exc

    repo = Repository(db)
    user = repo.update_user(current_user.id, avatar_path=avatar_url)
    repo.commit()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return _to_response(user)


@router.delete("/me/avatar", response_model=UserResponse)
def delete_my_avatar(
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """Remove current user's avatar."""
    if current_user.avatar_path:
        get_avatar_service().delete(current_user.avatar_path)

    repo = Repository(db)
    user = repo.update_user(current_user.id, avatar_path=None)
    repo.commit()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return _to_response(user)


@router.post("/me/password", response_model=PasswordChangeResponse)
def change_my_password(
    request: PasswordChange,
    http_request: Request | None = Depends(_optional_http_request),
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """Change or set current user's password and revoke all prior sessions and API keys.

    - If the user already has a local password (`has_password=True`), `current_password` is required.
    - If the user signed in via Google only (`auth_provider=='google'`), `current_password` is not required
      for setting their initial password, and `auth_provider` is upgraded to `'local,google'`.
    """
    _sensitive_user_action_limiter.hit(f"change_pw:{current_user.id}")
    provider = getattr(current_user, "auth_provider", None) or "local"
    has_password = "local" in provider

    if has_password:
        if not request.current_password or not _verify_password(
            request.current_password, current_user.password_hash
        ):
            raise HTTPException(status_code=400, detail="Current password is incorrect")

        if request.new_password == request.current_password:
            raise HTTPException(
                status_code=400, detail="New password must be different from current"
            )

    repo = Repository(db)
    update_fields: dict = {"password_hash": _hash_password(request.new_password)}
    if not has_password:
        update_fields["auth_provider"] = (
            "local,google" if "google" in provider else "local"
        )
        update_fields["google_onboarded"] = True
    updated_user = repo.update_user(current_user.id, **update_fields) or current_user
    repo.delete_user_sessions(current_user.id)
    repo.revoke_user_api_keys(current_user.id)
    new_token, expires_at = _create_token(updated_user)
    repo.create_session(current_user.id, new_token, expires_at)
    repo.log_security_event(
        "user.password_changed",
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=current_user.role,
        target_type="user",
        target_id=current_user.id,
        ip_address=_extract_client_ip(http_request),
    )
    repo.session.flush()
    repo.commit()
    return PasswordChangeResponse(
        message="Password changed successfully",
        token=new_token,
    )


@router.post("/me/password-setup-email", response_model=MessageResponse)
def send_my_password_setup_email(
    request: PasswordSetupEmailRequest | None = None,
    background_tasks: BackgroundTasks | None = Depends(_optional_background_tasks),
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """Send a password setup / reset link to the current authenticated user's email address."""
    _sensitive_user_action_limiter.hit(f"pw_setup_email:{current_user.id}")
    if not current_user.email:
        raise HTTPException(
            status_code=400,
            detail="Your account does not have an email address configured.",
        )

    lang = request.lang if request else "vi"
    repo = Repository(db)
    now = datetime.now(UTC)
    if not is_test_runtime():
        latest = repo.get_latest_auth_token_for_user(current_user.id, "password_reset")
        if latest and (now - _ensure_utc(latest.created_at)).total_seconds() < 30:
            raise HTTPException(
                status_code=429,
                detail="Please wait 30 seconds before requesting another password setup email.",
            )

    provider = getattr(current_user, "auth_provider", None) or "local"
    is_initial_google = "local" not in provider
    settings = get_settings()
    expires_at = (
        now + timedelta(hours=24)
        if is_initial_google
        else now + timedelta(minutes=settings.auth.reset_expire_minutes)
    )
    raw_token, _ = repo.create_auth_token(current_user.id, "password_reset", expires_at)
    repo.commit()

    email_svc = get_email_service()
    if is_initial_google:
        _dispatch_email_task(
            background_tasks,
            email_svc.send_google_welcome_email,
            to_email=current_user.email,
            username=current_user.username,
            full_name=current_user.full_name,
            raw_token=raw_token,
            lang=lang,
        )
    else:
        _dispatch_email_task(
            background_tasks,
            email_svc.send_password_reset_email,
            to_email=current_user.email,
            username=current_user.username,
            full_name=current_user.full_name,
            raw_token=raw_token,
            lang=lang,
        )

    return MessageResponse(
        message=f"A password setup link has been sent to {current_user.email}."
    )


# ---------- Personal Developer API Keys (X-API-Key, Task 6.4) ----------


@router.get("/me/api-keys")
def list_my_api_keys(
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> list[dict]:
    """List current user's personal API keys (never returning raw secret or hash)."""
    repo = Repository(db)
    keys = repo.list_api_keys(current_user.id)
    return [
        {
            "id": k.id,
            "name": k.name,
            "key_prefix": k.key_prefix,
            "created_at": k.created_at.isoformat() if k.created_at else None,
            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
            "expires_at": k.expires_at.isoformat() if k.expires_at is not None else None,
            "is_active": bool(k.is_active),
        }
        for k in keys
    ]


@router.post("/me/api-keys")
def create_my_api_key(
    request: ApiKeyCreateRequest,
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    """Create a personal API key (`citra_live_...`). Requires Pro, Ultra, Teacher, or Admin."""
    _api_key_create_limiter.hit(f"api_key_create:{current_user.id}")
    sub = get_user_subscription_summary(current_user)
    effective_tier = str(sub.get("plan_tier") or "basic").lower()
    if current_user.role not in ("admin", "teacher") and effective_tier not in ("pro", "ultra"):
        raise HTTPException(
            status_code=402,
            detail="API_KEY_REQUIRES_PRO: Personal API keys require a CITRA Pro, Ultra, or Instructor account.",
        )

    cleaned_name = request.name.strip()
    if not cleaned_name:
        raise HTTPException(status_code=400, detail="API key name cannot be empty")

    repo = Repository(db)
    if len(repo.list_api_keys(current_user.id)) >= 25:
        raise HTTPException(
            status_code=400,
            detail="Maximum of 25 active API keys per account reached. Please revoke an unused key first.",
        )
    raw_key, key_row = repo.create_api_key(
        current_user.id, cleaned_name, expires_in_days=request.expires_in_days
    )
    repo.log_security_event(
        "user.api_key_created",
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=current_user.role,
        target_type="api_key",
        target_id=key_row.id,
        metadata={"name": cleaned_name, "expires_in_days": request.expires_in_days},
    )
    repo.commit()

    return {
        "id": key_row.id,
        "name": key_row.name,
        "key_prefix": key_row.key_prefix,
        "raw_key": raw_key,
        "created_at": key_row.created_at.isoformat() if key_row.created_at else None,
        "last_used_at": None,
        "expires_at": key_row.expires_at.isoformat() if key_row.expires_at is not None else None,
        "is_active": bool(key_row.is_active),
    }


@router.delete("/me/api-keys/{key_id}")
def revoke_my_api_key(
    key_id: _PositiveInt32Path,
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    """Revoke and delete a personal API key owned by the current user."""
    repo = Repository(db)
    revoked = repo.revoke_api_key(current_user.id, key_id)
    if not revoked:
        raise HTTPException(status_code=404, detail="API key not found")
    repo.log_security_event(
        "user.api_key_revoked",
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=current_user.role,
        target_type="api_key",
        target_id=key_id,
    )
    repo.commit()
    return {"message": "API key revoked", "id": key_id}
