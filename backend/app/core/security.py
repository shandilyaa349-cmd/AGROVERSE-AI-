"""Authentication, JWT access/refresh tokens, Argon2 hashing, RBAC, and RLS binding."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.models import Company, Membership, Organization, RefreshToken, User

_ph = PasswordHasher()
_dummy_password_hash = _ph.hash(secrets.token_urlsafe(32))
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def verify_login_password(password: str, user: User | None) -> bool:
    """Perform a password hash verification for unknown accounts as well."""
    return verify_password(password, user.password_hash if user else _dummy_password_hash)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: uuid.UUID,
    org_id: uuid.UUID,
    role: str,
    session_id: str | None = None,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, str, datetime]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    jti = str(uuid.uuid4())
    payload = {
        "sub": str(user_id),
        "org_id": str(org_id),
        "role": role,
        "type": "access",
        "jti": jti,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    if session_id:
        payload["sid"] = session_id
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, jti, exp


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    org_id: uuid.UUID,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, str, datetime]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + (expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))
    jti = str(uuid.uuid4())
    payload = {
        "sub": str(user_id),
        "org_id": str(org_id),
        "role": role,
        "type": "refresh",
        "jti": jti,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, jti, exp


def create_file_download_token(
    *,
    file_id: uuid.UUID,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
    expires_seconds: Optional[int] = None,
) -> tuple[str, int]:
    settings = get_settings()
    ttl = expires_seconds or settings.DOWNLOAD_TOKEN_EXPIRE_SECONDS
    now = datetime.now(timezone.utc)
    exp = now + timedelta(seconds=ttl)
    payload = {
        "sub": str(user_id),
        "org_id": str(org_id),
        "role": role,
        "file_id": str(file_id),
        "type": "file_download",
        "jti": secrets.token_hex(12),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, ttl


def create_email_verification_token(
    *,
    user_id: uuid.UUID,
    email: str,
    expires_hours: int = 24,
) -> tuple[str, str, datetime]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(hours=expires_hours)
    jti = str(uuid.uuid4())
    payload = {
        "sub": str(user_id),
        "email": email.strip().lower(),
        "type": "email_verification",
        "jti": jti,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, jti, exp


def decode_jwt_token(token: str, *, expected_type: str) -> dict:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            issuer=settings.JWT_ISSUER,
            audience=settings.JWT_AUDIENCE,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "jti", "type"]},
        )
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        ) from exc

    if payload.get("type") != expected_type:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token type: expected '{expected_type}'.",
        )
    return payload


@dataclass
class AuthContext:
    user: User
    org: Organization
    membership: Membership
    role: str
    user_id: uuid.UUID
    org_id: uuid.UUID
    session_id: str


def get_rls_db(request: Request):
    """Yield a DB session; if a valid bearer token is present, bind RLS context automatically."""
    db = SessionLocal()
    try:
        set_rls_context(db, role="anonymous", bypass=False)
        yield db
    finally:
        db.close()


def _resolve_auth_from_token(token: str, request: Request, db: Session) -> AuthContext:
    payload = decode_jwt_token(token, expected_type="access")
    try:
        user_id = uuid.UUID(payload["sub"])
        org_id = uuid.UUID(payload["org_id"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token subject or organization claim.",
        ) from exc

    # Lookup user & membership with temporary bypass, then immediately lock session RLS to tenant
    set_rls_context(db, bypass=True)
    session_id = payload.get("sid")
    if not isinstance(session_id, str) or not session_id or not (
        db.query(RefreshToken.id).filter(
            RefreshToken.session_id == session_id,
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        ).first()
    ):
        set_rls_context(db, role="anonymous", bypass=False)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or revoked.")
    user = db.get(User, user_id)
    if not user or not user.is_active or user.deleted_at is not None:
        set_rls_context(db, role="anonymous", bypass=False)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account inactive or missing.")

    membership = (
        db.query(Membership)
        .filter(Membership.user_id == user_id, Membership.organization_id == org_id)
        .first()
    )
    org = db.get(Organization, org_id)
    if not membership or not org:
        set_rls_context(db, role="anonymous", bypass=False)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Organization membership not found.",
        )
    if get_settings().APP_ENV.strip().lower() == "production" and (user.is_demo or org.is_demo):
        set_rls_context(db, role="anonymous", bypass=False)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Demo accounts are disabled.")

    # Bind PostgreSQL RLS to authoritative DB membership role (not trusting client claims blindly)
    role = membership.role
    set_rls_context(db, user_id=user.id, org_id=org.id, role=role, bypass=False)
    request.state.user_id = str(user.id)
    request.state.tenant_id = str(org.id)
    request.state.user_role = role

    return AuthContext(
        user=user,
        org=org,
        membership=membership,
        role=role,
        user_id=user.id,
        org_id=org.id,
        session_id=session_id,
    )


def get_current_auth(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_rls_db),
) -> AuthContext:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required.",
        )
    auth = _resolve_auth_from_token(credentials.credentials, request, db)
    from app.services.workspace_policy import enforce_endpoint
    enforce_endpoint(auth.membership, request.url.path, request.method)
    return auth


def get_optional_auth(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_rls_db),
) -> Optional[AuthContext]:
    if not credentials or not credentials.credentials:
        set_rls_context(db, role="anonymous", bypass=False)
        return None
    auth = _resolve_auth_from_token(credentials.credentials, request, db)
    from app.services.workspace_policy import enforce_endpoint
    enforce_endpoint(auth.membership, request.url.path, request.method)
    return auth


def require_roles(*allowed_roles: str):
    allowed = set(allowed_roles)

    def _dependency(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
        if auth.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{auth.role}' is not authorized for this action.",
            )
        return auth

    return _dependency


def has_trade_capability(db: Session, auth: AuthContext, capability: str) -> bool:
    """Return True if auth has buyer/supplier capability (including org_type/company_type == 'both')."""
    if auth.role == "admin":
        return True
    if auth.role == capability:
        return True
    if auth.role not in {"buyer", "supplier"}:
        return False
    if getattr(auth.org, "org_type", None) == "both":
        return True
    company = db.query(Company).filter(Company.organization_id == auth.org_id).first()
    if company is not None and company.company_type == "both":
        return True
    return False


def require_trade_capability(capability: str):
    """FastAPI dependency allowing buyer/supplier roles plus 'both' dual-role organizations."""

    def _dependency(
        auth: AuthContext = Depends(get_current_auth),
        db: Session = Depends(get_rls_db),
    ) -> AuthContext:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
        if not has_trade_capability(db, auth, capability):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{auth.role}' is not authorized for this action.",
            )
        return auth

    return _dependency
