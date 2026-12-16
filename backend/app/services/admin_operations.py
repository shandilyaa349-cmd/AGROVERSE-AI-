"""Bounded operational health checks and grouped alert lifecycle."""
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.models import IntegrationCatalog, IntegrationInstance, OperationalAlert, ResearchJob
from app.trade_ai.ask.ollama_client import OllamaChatClient


def now_utc():
    return datetime.now(timezone.utc)


def count(db, model, *conditions):
    return db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


def grouped(db, model, field, *conditions):
    return [{"name": str(k), "count": n} for k, n in db.execute(
        select(field, func.count()).select_from(model).where(*conditions).group_by(field).order_by(func.count().desc(), field).limit(100)
    ) if k is not None]


def health_snapshot(db):
    checked = now_utc()
    db.execute(text("SELECT 1"))
    settings = get_settings()
    storage = settings.STORAGE_BACKEND.lower()
    if storage == "local":
        path = Path(settings.LOCAL_STORAGE_PATH).resolve()
        storage_status = "available" if path.is_dir() and os.access(path, os.R_OK | os.W_OK) else "unavailable"
    else:
        storage_status = "unverified"  # No remote writes or paid probes.
    client = OllamaChatClient()
    provider = "disabled" if client.is_disabled() else "unverified"
    if provider != "disabled" and urlsplit(client.base_url).hostname in {"localhost", "127.0.0.1", "::1"}:
        reachable, _, _ = client.list_installed_models()
        provider = "available" if reachable else "unavailable"
    queued = count(db, ResearchJob, ResearchJob.status == "queued")
    running = count(db, ResearchJob, ResearchJob.status == "running")
    old = count(db, ResearchJob, ResearchJob.status == "queued", ResearchJob.created_at < checked - timedelta(minutes=15))
    failed = count(db, ResearchJob, ResearchJob.status == "failed", ResearchJob.updated_at >= checked - timedelta(hours=24))
    bad_integrations = count(db, IntegrationInstance, IntegrationInstance.is_enabled.is_(True),
                             IntegrationInstance.status.in_(["failed", "degraded"]))
    integrations = [{"slug": slug, "status": status, "count": total, "checked_at": last}
                    for slug, status, total, last in db.execute(
                        select(IntegrationCatalog.slug, IntegrationInstance.status, func.count(),
                               func.max(IntegrationInstance.last_health_at))
                        .join(IntegrationInstance, IntegrationInstance.catalog_id == IntegrationCatalog.id)
                        .group_by(IntegrationCatalog.slug, IntegrationInstance.status)
                        .order_by(IntegrationCatalog.slug, IntegrationInstance.status).limit(100))]
    return {"checked_at": checked, "api": "available", "database": "available", "storage": storage_status,
            "local_model": provider, "queue": {"queued": queued, "running": running, "delayed": old, "failed_24h": failed},
            "integrations": integrations, "unhealthy_integrations": bad_integrations}


def alert_rows(db):
    return [{"id": a.id, "key": a.key, "component": a.component, "severity": a.severity, "summary": a.summary,
             "occurrences": a.occurrences, "active": a.active, "first_seen_at": a.first_seen_at,
             "last_seen_at": a.last_seen_at, "acknowledged_at": a.acknowledged_at, "acknowledged_by": a.acknowledged_by}
            for a in db.scalars(select(OperationalAlert).where(OperationalAlert.active.is_(True)).order_by(OperationalAlert.severity, OperationalAlert.key))]


def sync_alerts(db):
    db.execute(text("SELECT pg_advisory_xact_lock(734812906)"))
    health = health_snapshot(db)
    observed = {}
    for key, component, severity, number, summary in (
        ("queue_delayed", "queue", "warning", health["queue"]["delayed"], "Research jobs waiting over 15 minutes"),
        ("jobs_failed", "research", "warning", health["queue"]["failed_24h"], "Research jobs failed in the last 24 hours"),
        ("integration_failed", "integrations", "warning", health["unhealthy_integrations"], "Enabled integrations report failure or degradation"),
        ("storage_unavailable", "storage", "critical", int(health["storage"] == "unavailable"), "Local storage is unavailable"),
        ("model_unavailable", "local_model", "warning", int(health["local_model"] == "unavailable"), "Local model is unavailable"),
    ):
        if number:
            observed[key] = (component, severity, number, summary)
    stamp = now_utc()
    existing = {a.key: a for a in db.scalars(select(OperationalAlert).with_for_update())}
    for key, (component, severity, number, summary) in observed.items():
        alert = existing.get(key)
        if not alert:
            db.add(OperationalAlert(key=key, component=component, severity=severity, summary=summary,
                                    occurrences=number, first_seen_at=stamp, last_seen_at=stamp))
        else:
            if not alert.active:
                alert.first_seen_at, alert.acknowledged_at, alert.acknowledged_by = stamp, None, None
            alert.active, alert.occurrences, alert.last_seen_at = True, number, stamp
    for key, alert in existing.items():
        if key not in observed:
            alert.active = False
    db.flush()
    return {"checked_at": stamp, "alerts": alert_rows(db)}


