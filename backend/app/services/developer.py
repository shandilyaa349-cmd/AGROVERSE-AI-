"""Scoped partner credentials and atomic organization/key rate limits."""
import hashlib
import hmac
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.models.developer import DeveloperKey, DeveloperPolicy, DeveloperRequest, DeveloperWindow
from app.models.organization import Membership, Organization, User
from app.services.workspace_policy import role_for

SCOPES = {
    "marketplace:read": "marketplace.read",
    "suppliers:read": "marketplace.read",
    "buyers:read": "marketplace.read",
    "rfqs:read": "rfq.read",
    "rfqs:write": "rfq.write",
    "research:read": "research.read",
    "research:run": "research.run",
    "shipments:read": "order.read",
}
LIVE_SCOPES = frozenset({"marketplace:read", "suppliers:read", "buyers:read", "rfqs:read", "shipments:read"})
key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def now():
    return datetime.now(timezone.utc)


def make_secret(org_id, environment):
    prefix = secrets.token_hex(8)
    mode = "sbx" if environment == "sandbox" else "live"
    raw = f"agv_{mode}_{org_id.hex}_{prefix}_{secrets.token_urlsafe(32)}"
    return prefix, raw, hashlib.sha256(raw.encode()).hexdigest()


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def bind(db, org_id):
    set_rls_context(db, org_id=org_id, role="developer", bypass=False)


def take_window(db, org_id, subject, limit, minute):
    stmt = insert(DeveloperWindow).values(organization_id=org_id, subject=subject, minute=minute, count=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=["organization_id", "subject", "minute"],
        set_={"count": DeveloperWindow.count + 1}, where=DeveloperWindow.count < limit,
    ).returning(DeveloperWindow.count)
    if db.execute(stmt).scalar_one_or_none() is None:
        raise HTTPException(429, "Developer request limit exceeded.", headers={"Retry-After": str(60 - int(time.time()) % 60)})


@dataclass(frozen=True)
class PartnerContext:
    org_id: uuid.UUID
    key_id: uuid.UUID
    app_id: uuid.UUID
    environment: str
    scopes: frozenset[str]


def authenticate(request: Request, raw: str | None = Security(key_header)):
    invalid = HTTPException(401, "Invalid or expired API key.")
    if not raw or len(raw) > 180:
        raise invalid
    parts = raw.split("_", 4)
    if len(parts) != 5 or parts[0] != "agv" or parts[1] not in {"sbx", "live"}:
        raise invalid
    try:
        org_id = uuid.UUID(hex=parts[2])
    except ValueError:
        raise invalid
    db = SessionLocal()
    try:
        bind(db, org_id)
        key = db.query(DeveloperKey).filter_by(organization_id=org_id, prefix=parts[3]).with_for_update().first()
        if (not key or not hmac.compare_digest(key.secret_hash, digest(raw)) or key.revoked_at
                or key.expires_at <= now() or (key.environment == "sandbox") != (parts[1] == "sbx")):
            raise invalid
        settings = get_settings()
        if key.environment == "live" and not settings.DEVELOPER_LIVE_KEYS_ENABLED:
            raise invalid
        member = db.query(Membership).filter_by(organization_id=org_id, user_id=key.created_by).first()
        user = db.get(User, key.created_by)
        org = db.get(Organization, org_id)
        if (not member or not user or not user.is_active or user.deleted_at or not org
                or role_for(member) not in {"owner", "admin"}
                or (key.environment == "live" and (user.is_demo or org.is_demo))):
            raise invalid
        ctx = PartnerContext(org_id, key.id, key.app_id, key.environment, frozenset(key.scopes))
        request.state.partner = ctx
        minute = int(time.time()) // 60
        policy = db.get(DeveloperPolicy, org_id)
        org_limit = min(policy.requests_per_minute, settings.DEVELOPER_ORG_REQUESTS_PER_MINUTE) if policy else settings.DEVELOPER_ORG_REQUESTS_PER_MINUTE
        key_limit = min(key.requests_per_minute or settings.DEVELOPER_KEY_REQUESTS_PER_MINUTE,
                        settings.DEVELOPER_KEY_REQUESTS_PER_MINUTE)
        take_window(db, org_id, "org", org_limit, minute)
        take_window(db, org_id, "key:" + str(key.id), key_limit, minute)
        key.last_used_at = now()
        db.commit()
        return ctx
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def record_request(ctx, endpoint, status, elapsed):
    db = SessionLocal()
    try:
        bind(db, ctx.org_id)
        db.add(DeveloperRequest(organization_id=ctx.org_id, key_id=ctx.key_id, endpoint=endpoint[:160],
                                status=status, elapsed_ms=elapsed))
        db.commit()
    finally:
        db.close()

