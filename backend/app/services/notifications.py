"""In-app notification persistence helper."""

from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.models import Membership, Notification


def notify_user(
    db: Session,
    *,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    kind: str,
    title: str,
    body: str,
    link_url: Optional[str] = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        organization_id=organization_id,
        kind=kind,
        title=title,
        body=body,
        link_url=link_url,
    )
    db.add(notif)
    return notif


def notify_organization(
    db: Session,
    *,
    organization_id: uuid.UUID,
    kind: str,
    title: str,
    body: str,
    link_url: Optional[str] = None,
) -> list[Notification]:
    prev_ctx = dict(db.info.get("rls_ctx") or {})
    set_rls_context(db, bypass=True)
    members = db.query(Membership).filter(Membership.organization_id == organization_id).all()
    created: list[Notification] = []
    for member in members:
        created.append(
            notify_user(
                db,
                user_id=member.user_id,
                organization_id=organization_id,
                kind=kind,
                title=title,
                body=body,
                link_url=link_url,
            )
        )
    db.flush()
    if prev_ctx:
        set_rls_context(
            db,
            user_id=prev_ctx.get("uid") or None,
            org_id=prev_ctx.get("oid") or None,
            role=prev_ctx.get("role") or "anonymous",
            bypass=(prev_ctx.get("bypass") == "true"),
        )
    else:
        set_rls_context(db, role="anonymous", bypass=False)
    return created
