"""Monitor rule scheduler & deduplicated change-detection runner."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, set_rls_context
from app.core.state_machine import apply_state_transition
from app.models import DatasetDefinition, DatasetRow, MonitorRule, MonitorRun, ResearchJob
from app.security.ask_guards import SSRFBlockedError, validate_public_url
from app.services.notifications import notify_organization
from app.trade_ai.ask import DeterministicASKPlanner, MonitorEvaluator

logger = logging.getLogger("agroverse.monitor_scheduler")

_MONITOR_DATASET_SCHEMA = [
    {"name": "legal_name", "type": "string"},
    {"name": "country_code", "type": "string"},
    {"name": "website", "type": "url"},
    {"name": "primary_email", "type": "email"},
    {"name": "primary_phone", "type": "string"},
    {"name": "company_type", "type": "string"},
    {"name": "buyer_activity_status", "type": "string"},
    {"name": "verification_state", "type": "string"},
    {"name": "overall_score", "type": "number"},
    {"name": "last_seen_at", "type": "string"},
]


def _monitor_dataset(db: Session, rule: MonitorRule) -> DatasetDefinition:
    marker = str(rule.id)
    datasets = (
        db.query(DatasetDefinition)
        .filter(DatasetDefinition.organization_id == rule.organization_id)
        .order_by(DatasetDefinition.created_at.desc())
        .all()
    )
    dataset = next(
        (
            item
            for item in datasets
            if str((item.filters_json or {}).get("monitor_rule_id") or "") == marker
        ),
        None,
    )
    if dataset is not None:
        return dataset

    target_count = 10
    try:
        parsed = DeterministicASKPlanner.parse_goal(rule.target_value)
        target_count = max(1, min(50, int(parsed.get("target_count") or target_count)))
    except Exception:
        pass

    dataset = DatasetDefinition(
        organization_id=rule.organization_id,
        user_id=rule.user_id,
        name=f"Monitor customers — {rule.name}"[:200],
        prompt=rule.target_value,
        schema_json=_MONITOR_DATASET_SCHEMA,
        filters_json={"monitor_rule_id": marker, "monitor_type": "scheduled_customer_research"},
        target_count=target_count,
        status="running",
    )
    db.add(dataset)
    db.flush()
    return dataset


def _dataset_snapshot(rows: list[DatasetRow]) -> tuple[str, int]:
    payload = [
        {"dedupe_key": row.dedupe_key, "row_data": row.row_data_json or {}}
        for row in rows
    ]
    payload.sort(key=lambda item: item["dedupe_key"])
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest(), len(payload)


def _execute_research_monitor_rule(db: Session, rule: MonitorRule, *, role: str) -> MonitorRun:
    """Run a full bounded ASK research job and upsert its leads into a dataset."""
    from app.services.ask_store import execute_ask_job

    now = datetime.now(timezone.utc)
    dataset = _monitor_dataset(db, rule)
    if dataset.status != "running":
        apply_state_transition(
            db,
            dataset,
            "status",
            "running",
            workflow="dataset",
            actor_role=role,
            resource_type="dataset",
            resource_id=dataset.id,
            actor_user_id=rule.user_id,
            actor_org_id=rule.organization_id,
            metadata={"trigger": "monitor_refresh"},
        )
    goal = rule.target_value.strip()
    if rule.condition_prompt.strip():
        goal = f"{goal}. Prioritize this monitoring requirement: {rule.condition_prompt.strip()}"

    job = ResearchJob(
        organization_id=rule.organization_id,
        requested_by_user_id=rule.user_id,
        job_type="ask_research",
        mode="research",
        depth="standard",
        query_params={
            "goal": goal,
            "max_records": dataset.target_count,
            "filters": {},
            "extra_params": {"policy_mode": "local_only", "monitor_rule_id": str(rule.id)},
        },
        budget_json={"max_records": dataset.target_count, "max_fetch_urls": 10, "max_time_seconds": 120},
        status="queued",
    )
    db.add(job)
    db.flush()
    execute_ask_job(
        db,
        job=job,
        org_id=rule.organization_id,
        user_id=rule.user_id,
        role=role,
        dataset_id=dataset.id,
    )

    rows = db.query(DatasetRow).filter(DatasetRow.dataset_id == dataset.id).all()
    new_hash, count = _dataset_snapshot(rows)
    first_baseline = rule.last_snapshot_hash is None
    changed = bool(rule.last_snapshot_hash and rule.last_snapshot_hash != new_hash)
    diff_summary = (
        f"Customer dataset baseline created with {count} evidence-backed leads; research job {job.id}."
        if first_baseline
        else f"Scheduled research refreshed the customer dataset with {count} leads; research job {job.id}."
    )

    notification_created = False
    dedupe_key = f"monitor-{rule.id}-{new_hash[:16]}"
    if changed and rule.notify_in_app:
        existing_alert = (
            db.query(MonitorRun)
            .filter(MonitorRun.rule_id == rule.id, MonitorRun.alert_dedupe_key == dedupe_key)
            .first()
        )
        if existing_alert is None:
            notify_organization(
                db,
                organization_id=rule.organization_id,
                kind="ask_monitor_change",
                title=f"ASK Research Monitor: {rule.name}",
                body=diff_summary,
                link_url="/ask",
            )
            notification_created = True

    rule.last_snapshot_hash = new_hash
    rule.last_run_at = now
    rule.next_run_at = now + timedelta(minutes=rule.cadence_minutes)
    if rule.expires_at and rule.next_run_at > rule.expires_at:
        rule.status = "expired"

    run = MonitorRun(
        rule_id=rule.id,
        organization_id=rule.organization_id,
        status="changed" if changed else "unchanged",
        diff_summary=diff_summary,
        snapshot_excerpt=f"dataset_id={dataset.id}; leads={count}; job_id={job.id}",
        alert_dedupe_key=dedupe_key if notification_created else None,
        notification_created=notification_created,
        ran_at=now,
    )
    db.add(run)
    db.commit()
    return run


def _record_failed_run(db: Session, rule: MonitorRule, message: str) -> MonitorRun:
    now = datetime.now(timezone.utc)
    rule.last_run_at = now
    rule.next_run_at = now + timedelta(minutes=rule.cadence_minutes)
    run = MonitorRun(
        rule_id=rule.id,
        organization_id=rule.organization_id,
        status="failed",
        diff_summary=message,
        snapshot_excerpt=None,
        notification_created=False,
        ran_at=now,
    )
    db.add(run)
    db.commit()
    return run


def execute_monitor_rule(db: Session, rule: MonitorRule, *, role: str = "buyer") -> MonitorRun:
    if rule.status != "active":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Monitor rule is '{rule.status}'.")

    if rule.target_type == "rfq_watch":
        try:
            return _execute_research_monitor_rule(db, rule, role=role)
        except Exception as exc:
            db.rollback()
            fresh_rule = db.get(MonitorRule, rule.id)
            if fresh_rule is None:
                raise
            return _record_failed_run(db, fresh_rule, f"Scheduled research failed safely: {type(exc).__name__}")

    now = datetime.now(timezone.utc)
    is_first_baseline = rule.last_snapshot_hash is None
    previous_run = (
        db.query(MonitorRun)
        .filter(MonitorRun.rule_id == rule.id)
        .order_by(MonitorRun.ran_at.desc())
        .first()
    )
    previous_excerpt = previous_run.snapshot_excerpt if previous_run else None

    if rule.target_type == "url":
        try:
            validate_public_url(rule.target_value)
        except SSRFBlockedError as exc:
            run = MonitorRun(
                rule_id=rule.id,
                organization_id=rule.organization_id,
                status="failed",
                diff_summary=str(exc),
                snapshot_excerpt=None,
                notification_created=False,
                ran_at=now,
            )
            rule.last_run_at = now
            rule.next_run_at = now + timedelta(minutes=rule.cadence_minutes)
            db.add(run)
            db.commit()
            return run

        eval_res = MonitorEvaluator().evaluate_url_monitor(
            rule_id=str(rule.id),
            target_url=rule.target_value,
            previous_hash=rule.last_snapshot_hash,
            previous_excerpt=previous_excerpt,
            condition_prompt=rule.condition_prompt,
        )
        if eval_res.status == "failed":
            run = MonitorRun(
                rule_id=rule.id,
                organization_id=rule.organization_id,
                status="failed",
                diff_summary=eval_res.error or eval_res.diff_summary,
                snapshot_excerpt=None,
                notification_created=False,
                ran_at=now,
            )
            rule.last_run_at = now
            rule.next_run_at = now + timedelta(minutes=rule.cadence_minutes)
            db.add(run)
            db.commit()
            return run
        new_hash = eval_res.snapshot_hash or ""
        changed = eval_res.status == "changed"
        diff_summary = eval_res.diff_summary
        excerpt = eval_res.snapshot_excerpt
        dedupe_key = eval_res.alert_dedupe_key or f"mon-{rule.id}-{new_hash[:16]}"
    else:
        eval_res = MonitorEvaluator().evaluate_topic_monitor(
            rule_id=str(rule.id),
            target_value=rule.target_value,
            previous_hash=rule.last_snapshot_hash,
            previous_excerpt=previous_excerpt,
            condition_prompt=rule.condition_prompt,
        )
        if eval_res.status == "failed":
            run = MonitorRun(
                rule_id=rule.id,
                organization_id=rule.organization_id,
                status="failed",
                diff_summary=eval_res.error or "Topic search failed.",
                snapshot_excerpt=None,
                notification_created=False,
                ran_at=now,
            )
            rule.last_run_at = now
            rule.next_run_at = now + timedelta(minutes=rule.cadence_minutes)
            db.add(run)
            db.commit()
            return run
        new_hash = eval_res.snapshot_hash or ""
        changed = eval_res.status == "changed"
        diff_summary = eval_res.diff_summary
        excerpt = eval_res.snapshot_excerpt
        dedupe_key = eval_res.alert_dedupe_key or f"mon-{rule.id}-{new_hash[:16]}"

    notif_created = False
    if changed and not is_first_baseline and rule.notify_in_app:
        existing_alert = (
            db.query(MonitorRun)
            .filter(MonitorRun.rule_id == rule.id, MonitorRun.alert_dedupe_key == dedupe_key)
            .first()
        )
        if existing_alert is None:
            notify_organization(
                db,
                organization_id=rule.organization_id,
                kind="ask_monitor_change",
                title=f"ASK Monitor Alert: {rule.name}",
                body=diff_summary or "Detected source change matching monitor rule.",
                link_url="/ask",
            )
            notif_created = True

    rule.last_snapshot_hash = new_hash
    rule.last_run_at = now
    rule.next_run_at = now + timedelta(minutes=rule.cadence_minutes)

    run = MonitorRun(
        rule_id=rule.id,
        organization_id=rule.organization_id,
        status="changed" if (changed and not is_first_baseline) else "unchanged",
        diff_summary="Initial baseline snapshot recorded." if is_first_baseline else diff_summary,
        snapshot_excerpt=excerpt,
        alert_dedupe_key=dedupe_key if notif_created else None,
        notification_created=notif_created,
        ran_at=now,
    )
    db.add(run)
    db.commit()
    return run


def run_due_monitor_rules(*, max_rules: int = 5) -> int:
    """Execute due active monitor rules for the local scheduler worker."""
    db = SessionLocal()
    executed = 0
    try:
        set_rls_context(db, role="monitor_scheduler", bypass=True)
        now = datetime.now(timezone.utc)
        rules = (
            db.query(MonitorRule)
            .filter(
                MonitorRule.status == "active",
                MonitorRule.next_run_at.isnot(None),
                MonitorRule.next_run_at <= now,
            )
            .order_by(MonitorRule.next_run_at.asc())
            .limit(max_rules)
            .all()
        )
        for rule in rules:
            try:
                execute_monitor_rule(db, rule, role="monitor_scheduler")
                executed += 1
            except Exception:
                db.rollback()
                logger.exception("Scheduled monitor failed", extra={"monitor_rule_id": str(rule.id)})
        return executed
    finally:
        db.close()


def start_monitor_scheduler(*, stop_event: threading.Event, interval_seconds: int = 60) -> threading.Thread:
    """Start the single-process local scheduler; production may run this as a worker."""
    def _loop() -> None:
        while not stop_event.wait(interval_seconds):
            try:
                from app.security.rate_limit import prune_rate_limit_windows
                from app.services.ask_dispatch import run_next_job

                run_next_job()
                prune_rate_limit_windows()
                run_due_monitor_rules()
            except Exception:
                logger.exception("Monitor scheduler tick failed")

    worker = threading.Thread(target=_loop, name="agroverse-monitor-scheduler", daemon=True)
    worker.start()
    return worker
