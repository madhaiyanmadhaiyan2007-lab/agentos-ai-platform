"""Authentication, session cookie/JWT issuance, OIDC exchange, and Admin RBAC routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import desc
from sqlalchemy.orm import Session

from config import get_settings
from database.models import AuditLog, User
from database.session import get_db
from models.schemas import (
    AuthStatusResponse,
    AuthTokenResponse,
    OIDCTokenExchangeRequest,
    RoleUpdateRequest,
    UserLoginRequest,
    UserOut,
    UserRegisterRequest,
)
from services.auth import (
    create_access_token,
    decode_oidc_jwt,
    get_current_user,
    hash_password,
    require_roles,
    revoke_token_jti,
    upsert_oidc_user,
    utc_now,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session_cookie(response: Response, token: str, max_age_seconds: int) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        max_age=max_age_seconds,
        path="/",
    )


def _write_auth_audit(
    db: Session,
    *,
    event_type: str,
    actor: str,
    target: str,
    owner_id: str | None = None,
    tenant_id: str = "default",
    risk_level: str = "low",
    details: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            owner_id=owner_id,
            tenant_id=tenant_id,
            task_id=None,
            event_type=event_type,
            actor=actor,
            target=target[:120],
            risk_level=risk_level,
            details=details,
        )
    )
    db.commit()


@router.get("/status", response_model=AuthStatusResponse)
def auth_status(db: Session = Depends(get_db)) -> AuthStatusResponse:
    """Public capability endpoint indicating bootstrap state and OIDC configuration."""
    settings = get_settings()
    has_users = db.query(User.id).first() is not None
    return AuthStatusResponse(
        auth_required=True,
        has_users=has_users,
        allow_self_registration=settings.auth_allow_self_registration,
        oidc_enabled=settings.auth_oidc_enabled,
        oidc_issuer=settings.auth_oidc_issuer if settings.auth_oidc_enabled else "",
        oidc_client_id=settings.auth_oidc_client_id if settings.auth_oidc_enabled else "",
        demo_viewer_enabled=settings.demo_viewer_enabled,
        demo_viewer_email=settings.demo_viewer_email if settings.demo_viewer_enabled else "",
    )


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: UserRegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Create initial Admin user (when empty) or register a new Operator account."""
    settings = get_settings()
    has_users = db.query(User.id).first() is not None
    if not settings.auth_allow_self_registration and (
        has_users or settings.app_env.lower() == "production"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration is disabled; contact an administrator.",
        )

    existing = db.query(User).filter(User.email == payload.email).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    assigned_role = "admin" if not has_users else "operator"
    user = User(
        id=f"usr_{uuid.uuid4().hex[:12]}",
        email=payload.email,
        display_name=payload.display_name.strip(),
        role=assigned_role,
        tenant_id=payload.tenant_id,
        password_hash=hash_password(payload.password),
        auth_provider="local",
        is_active=True,
        last_login_at=utc_now(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token, _jti, exp = create_access_token(user)
    ttl = max(60, int((exp - utc_now()).total_seconds()))
    _set_session_cookie(response, token, ttl)
    _write_auth_audit(
        db,
        event_type="auth_registered",
        actor=user.email,
        target=user.id,
        owner_id=user.id,
        tenant_id=user.tenant_id,
        details={"role": user.role, "bootstrap_admin": not has_users},
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=ttl,
        user=UserOut.model_validate(user),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login_user(
    payload: UserLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Authenticate local credentials and issue signed JWT + HttpOnly session cookie."""
    user = db.query(User).filter(User.email == payload.email).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        _write_auth_audit(
            db,
            event_type="auth_login_failed",
            actor=payload.email,
            target="local_login",
            risk_level="medium",
            details={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled.",
        )

    user.last_login_at = utc_now()
    db.commit()
    db.refresh(user)

    token, _jti, exp = create_access_token(user)
    ttl = max(60, int((exp - utc_now()).total_seconds()))
    _set_session_cookie(response, token, ttl)
    _write_auth_audit(
        db,
        event_type="auth_login",
        actor=user.email,
        target=user.id,
        owner_id=user.id,
        tenant_id=user.tenant_id,
        details={"role": user.role},
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=ttl,
        user=UserOut.model_validate(user),
    )


@router.post("/oidc/token", response_model=AuthTokenResponse)
def exchange_oidc_token(
    payload: OIDCTokenExchangeRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Verify an OIDC ID/access token against configured JWKS and issue an AgentOS session."""
    claims = decode_oidc_jwt(payload.id_token)
    user = upsert_oidc_user(db, claims)
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is disabled.")

    token, _jti, exp = create_access_token(user)
    ttl = max(60, int((exp - utc_now()).total_seconds()))
    _set_session_cookie(response, token, ttl)
    _write_auth_audit(
        db,
        event_type="auth_oidc_login",
        actor=user.email,
        target=user.id,
        owner_id=user.id,
        tenant_id=user.tenant_id,
        details={"role": user.role},
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=ttl,
        user=UserOut.model_validate(user),
    )


@router.post("/logout")
def logout_user(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Revoke active JWT JTI and clear session cookie."""
    settings = get_settings()
    jti = getattr(request.state, "auth_jti", None)
    raw_exp = getattr(request.state, "auth_exp", None)
    exp_dt = (
        datetime.fromtimestamp(int(raw_exp), tz=timezone.utc)
        if raw_exp
        else utc_now()
    )
    if jti:
        revoke_token_jti(db, str(jti), exp_dt)

    response.delete_cookie(key=settings.auth_cookie_name, path="/")
    _write_auth_audit(
        db,
        event_type="auth_logout",
        actor=current_user.email,
        target=current_user.id,
        owner_id=current_user.id,
        tenant_id=current_user.tenant_id,
    )
    return {"ok": True, "message": "Signed out cleanly."}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return currently authenticated user profile, role, and tenant."""
    return UserOut.model_validate(current_user)


@router.get("/users")
def list_tenant_users(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    """Admin-only listing of users within the administrator's tenant."""
    rows = (
        db.query(User)
        .filter(User.tenant_id == current_user.tenant_id)
        .order_by(desc(User.created_at))
        .all()
    )
    return {"users": [UserOut.model_validate(u) for u in rows], "total": len(rows)}


@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: str,
    payload: RoleUpdateRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserOut:
    """Admin-only role & activation management scoped to current tenant."""
    target = db.get(User, user_id)
    if target is None or target.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target.id == current_user.id and (payload.role != "admin" or payload.is_active is False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot demote or disable their own active session.",
        )

    target.role = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active
    db.commit()
    db.refresh(target)
    _write_auth_audit(
        db,
        event_type="user_role_updated",
        actor=current_user.email,
        target=target.id,
        owner_id=current_user.id,
        tenant_id=current_user.tenant_id,
        risk_level="medium",
        details={"new_role": target.role, "is_active": target.is_active},
    )
    return UserOut.model_validate(target)
