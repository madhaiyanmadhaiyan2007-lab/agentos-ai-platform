"""JWT & OIDC authentication, PBKDF2 password hashing, RBAC, and tenant/ownership enforcement."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Tuple

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from config import get_settings
from database.models import AuditLog, RevokedToken, User
from database.session import db_session_scope, get_db

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEV_JWT_SECRET_PATH = BACKEND_DIR / "data" / ".jwt_secret"
VALID_ROLES = ("admin", "operator", "viewer")
PBKDF2_ITERATIONS = 310_000

_cached_dev_secret: Optional[str] = None
_jwk_clients: dict[str, jwt.PyJWKClient] = {}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random 16-byte per-user salt."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return (
        f"pbkdf2_sha256${PBKDF2_ITERATIONS}$"
        f"{base64.urlsafe_b64encode(salt).decode('ascii')}$"
        f"{base64.urlsafe_b64encode(digest).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash in constant time."""
    if not password or not stored_hash:
        return False
    try:
        algo, iters_str, salt_b64, digest_b64 = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iters = int(iters_str)
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_b64.encode("ascii"))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def get_jwt_secret() -> str:
    """Return configured JWT signing secret or generate a per-workspace dev secret (never hardcoded)."""
    global _cached_dev_secret
    settings = get_settings()
    configured = (settings.auth_jwt_secret or "").strip()
    if configured:
        return configured

    if settings.app_env.lower() == "production":
        raise RuntimeError(
            "AUTH_JWT_SECRET must be explicitly configured when APP_ENV=production."
        )

    if _cached_dev_secret:
        return _cached_dev_secret

    try:
        if DEV_JWT_SECRET_PATH.exists():
            val = DEV_JWT_SECRET_PATH.read_text(encoding="utf-8").strip()
            if len(val) >= 32:
                _cached_dev_secret = val
                return val
        DEV_JWT_SECRET_PATH.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_urlsafe(48)
        DEV_JWT_SECRET_PATH.write_text(generated, encoding="utf-8")
        _cached_dev_secret = generated
        return generated
    except OSError:
        _cached_dev_secret = secrets.token_urlsafe(48)
        return _cached_dev_secret


def create_access_token(user: User, *, expires_minutes: Optional[int] = None) -> Tuple[str, str, datetime]:
    """Mint a signed HS256 JWT access token with unique JTI for revocation support."""
    settings = get_settings()
    now = utc_now()
    ttl = expires_minutes if expires_minutes is not None else max(5, settings.auth_access_token_minutes)
    exp = now + timedelta(minutes=ttl)
    jti = uuid.uuid4().hex
    payload = {
        "sub": user.id,
        "email": user.email,
        "name": user.display_name,
        "role": user.role,
        "tenant_id": user.tenant_id,
        "jti": jti,
        "iss": "agentos",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, get_jwt_secret(), algorithm=settings.auth_jwt_algorithm)
    return token, jti, exp


def _get_jwk_client(jwks_url: str) -> jwt.PyJWKClient:
    client = _jwk_clients.get(jwks_url)
    if client is None:
        client = jwt.PyJWKClient(jwks_url, cache_keys=True)
        _jwk_clients[jwks_url] = client
    return client


def decode_oidc_jwt(id_token: str) -> dict[str, Any]:
    """Verify an external OIDC JWT via JWKS, issuer, and audience checks."""
    settings = get_settings()
    if not settings.auth_oidc_enabled or not settings.auth_oidc_jwks_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OIDC authentication is not configured.",
        )
    try:
        header = jwt.get_unverified_header(id_token)
        alg = str(header.get("alg") or "")
        if alg not in {"RS256", "RS384", "RS512", "ES256", "ES384"}:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unsupported OIDC token algorithm.")
        jwk_client = _get_jwk_client(settings.auth_oidc_jwks_url)
        signing_key = jwk_client.get_signing_key_from_jwt(id_token)
        decode_kwargs: dict[str, Any] = {
            "algorithms": [alg],
            "options": {"require": ["sub", "exp"]},
        }
        if settings.auth_oidc_issuer:
            decode_kwargs["issuer"] = settings.auth_oidc_issuer
        if settings.auth_oidc_audience or settings.auth_oidc_client_id:
            decode_kwargs["audience"] = settings.auth_oidc_audience or settings.auth_oidc_client_id
        return jwt.decode(id_token, signing_key.key, **decode_kwargs)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired OIDC token.",
        ) from exc


def upsert_oidc_user(db: Session, claims: dict[str, Any]) -> User:
    """Map verified OIDC claims into a persisted User record with validated role and tenant."""
    settings = get_settings()
    sub = str(claims.get("sub") or "").strip()
    email = str(claims.get("email") or claims.get("preferred_username") or f"{sub}@oidc.local").strip().lower()
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="OIDC token missing subject.")

    raw_role = str(claims.get(settings.auth_oidc_role_claim) or "operator").strip().lower()
    role = raw_role if raw_role in VALID_ROLES else "viewer"
    tenant_id = str(claims.get(settings.auth_oidc_tenant_claim) or "default").strip()[:64] or "default"
    name = str(claims.get("name") or email.split("@")[0]).strip()[:120]

    user = db.query(User).filter(User.oidc_subject == sub).first()
    if user is None:
        user = db.query(User).filter(User.email == email).first()

    now = utc_now()
    if user is None:
        user = User(
            id=f"usr_{uuid.uuid4().hex[:12]}",
            email=email,
            display_name=name,
            role=role,
            tenant_id=tenant_id,
            password_hash=None,
            auth_provider="oidc",
            oidc_subject=sub,
            is_active=True,
            last_login_at=now,
        )
        db.add(user)
    else:
        user.oidc_subject = sub
        user.auth_provider = "oidc"
        user.display_name = name or user.display_name
        user.role = role
        user.tenant_id = tenant_id
        user.last_login_at = now
    db.commit()
    db.refresh(user)
    return user


def revoke_token_jti(db: Session, jti: str, expires_at: datetime) -> None:
    if not jti:
        return
    if db.get(RevokedToken, jti) is None:
        db.add(RevokedToken(jti=jti, expires_at=expires_at))
        db.commit()


def is_token_revoked(db: Session, jti: str) -> bool:
    if not jti:
        return False
    return db.get(RevokedToken, jti) is not None


def extract_bearer_or_cookie_token(request: Request) -> Optional[str]:
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        candidate = auth_header[7:].strip()
        if candidate:
            return candidate
    settings = get_settings()
    cookie_token = request.cookies.get(settings.auth_cookie_name)
    if cookie_token:
        return cookie_token.strip()
    return None


def decode_and_verify_session(token: str, db: Session) -> tuple[User, dict[str, Any]]:
    """Decode local HS256 JWT (or OIDC JWT if configured) and validate user & revocation status."""
    settings = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        alg = str(header.get("alg") or "")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if alg in {"HS256", "HS384", "HS512"}:
        try:
            payload = jwt.decode(
                token,
                get_jwt_secret(),
                algorithms=[alg],
                issuer="agentos",
                options={"require": ["sub", "exp", "jti"]},
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token is invalid or expired.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        jti = str(payload.get("jti") or "")
        if is_token_revoked(db, jti):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been logged out or revoked.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        user = db.get(User, str(payload.get("sub") or ""))
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account not found or disabled.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user, payload

    if settings.auth_oidc_enabled and alg in {"RS256", "RS384", "RS512", "ES256", "ES384"}:
        claims = decode_oidc_jwt(token)
        jti = str(claims.get("jti") or "")
        if jti and is_token_revoked(db, jti):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="OIDC session has been revoked.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user = upsert_oidc_user(db, claims)
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account is disabled.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user, claims

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unsupported authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """FastAPI dependency enforcing valid JWT/OIDC authentication."""
    token = extract_bearer_or_cookie_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user, payload = decode_and_verify_session(token, db)
    request.state.auth_jti = payload.get("jti")
    request.state.auth_exp = payload.get("exp")
    return user


def _record_authz_denied(user: User, target: str, required_roles: tuple[str, ...]) -> None:
    try:
        with db_session_scope() as db:
            db.add(
                AuditLog(
                    owner_id=user.id,
                    tenant_id=user.tenant_id,
                    task_id=None,
                    event_type="authz_denied",
                    actor=user.email,
                    target=target[:120],
                    risk_level="medium",
                    details={"role": user.role, "required_roles": list(required_roles)},
                )
            )
    except Exception:
        pass


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """Dependency enforcing role-based access control on the backend."""
    normalized = tuple(r.lower() for r in allowed_roles)

    def _checker(request: Request, current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.lower() not in normalized:
            _record_authz_denied(current_user, request.url.path, normalized)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' is not authorized for this action.",
            )
        return current_user

    return _checker


def assert_resource_access(
    user: User,
    *,
    owner_id: Optional[str],
    tenant_id: str,
    allow_legacy_unowned: bool = False,
    resource_label: str = "resource",
) -> None:
    """Enforce strict tenant isolation and per-user resource ownership (IDOR protection)."""
    if (tenant_id or "default") != user.tenant_id:
        _record_authz_denied(user, f"{resource_label}:cross_tenant", (user.role,))
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied to {resource_label} outside your tenant.",
        )
    if user.role.lower() == "admin":
        return
    if owner_id is None:
        if allow_legacy_unowned:
            return
        _record_authz_denied(user, f"{resource_label}:unowned_write", ("admin",))
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Only an administrator can modify unowned legacy {resource_label}s.",
        )
    if owner_id != user.id:
        _record_authz_denied(user, f"{resource_label}:owner_mismatch", (user.role,))
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: you do not own this {resource_label}.",
        )
