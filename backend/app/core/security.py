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
from app.models import Membership, Organization, User

_ph = PasswordHasher()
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


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: uuid.UUID,
    org_id: uuid.UUID,
    role: str,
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
            detail=f"Invalid or expired token: {exc}",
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
    return _resolve_auth_from_token(credentials.credentials, request, db)


def get_optional_auth(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_rls_db),
) -> Optional[AuthContext]:
    if not credentials or not credentials.credentials:
        set_rls_context(db, role="anonymous", bypass=False)
        return None
    return _resolve_auth_from_token(credentials.credentials, request, db)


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
