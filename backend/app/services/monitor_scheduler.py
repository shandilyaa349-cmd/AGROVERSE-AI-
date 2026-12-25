"""Monitor rule scheduler & deduplicated change-detection runner."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, set_rls_context
from app.core.state_machine import apply_state_transition
from app.models import DatasetDefinition, DatasetRow, MonitorRule, MonitorRun, ResearchJob
from app.security.ask_guards import SSRFBlockedError, validate_public_url
from app.services.audit import record_audit_log
from app.services.billing import reserve_research
from app.services.notifications import notify_organization
from app.trade_ai.ask import DeterministicASKPlanner, MonitorEvaluator

logger = logging.getLogger("agroverse.monitor_scheduler")
_MAX_EVALUATION_ATTEMPTS = 3


def _audit_monitor(db: Session, rule: MonitorRule, action: str, **metadata: object) -> None:
    record_audit_log(db, action=action, resource_type="monitor_rule", resource_id=str(rule.id),
                     actor_user_id=rule.user_id, actor_org_id=rule.organization_id, metadata=metadata)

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
        {"dedupe_key": row.dedupe_key, "row_data": {k: v for k, v in (row.row_data_json or {}).items()
                                                   if k not in {"last_seen_at", "_monitor_job_id"}},
         "sources": {k: v.get("source_url") for k, v in (row.cell_provenance_json or {}).items() if isinstance(v, dict)}}
        for row in rows
    ]
    payload.sort(key=lambda item: item["dedupe_key"])
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest(), len(payload)


def enqueue_research_monitor(db: Session, rule: MonitorRule) -> ResearchJob | None:
    """Called with the rule locked. Reserve quota and enqueue one recoverable job per interval."""
    now = datetime.now(timezone.utc)
    if rule.status != "active":
        return None
    if rule.expires_at and rule.expires_at <= now:
        apply_state_transition(db, rule, "status", "expired", workflow="monitor_rule", actor_role="worker",
                               resource_type="monitor_rule", resource_id=rule.id, actor_user_id=rule.user_id,
                               actor_org_id=rule.organization_id, metadata={"trigger": "monitor_expired"})
        return None
    active = db.query(ResearchJob.id).filter(
        ResearchJob.organization_id == rule.organization_id,
        ResearchJob.query_params["monitor_rule_id"].as_string() == str(rule.id),
        ResearchJob.status.in_(["queued", "running"]),
    ).first()
    if active:
        return None
    job_id = uuid.uuid4()
    try:
        reserve_research(db, rule.organization_id, "research:" + str(job_id))
    except HTTPException as exc:
        if exc.status_code != 429:
            raise
        _record_failed_run(db, rule, "Scheduled research stopped because the organization research allowance is exhausted.")
        return None
    dataset = _monitor_dataset(db, rule)
    if dataset.status != "running":
        apply_state_transition(db, dataset, "status", "running", workflow="dataset", actor_role="worker",
                               resource_type="dataset", resource_id=dataset.id, actor_user_id=rule.user_id,
                               actor_org_id=rule.organization_id, metadata={"trigger": "monitor_queued"})
    goal = rule.target_value + (f". Prioritize: {rule.condition_prompt}" if rule.condition_prompt else "")
    key = f"monitor:{rule.id}:{int((rule.next_run_at or now).timestamp())}"
    job = ResearchJob(id=job_id, organization_id=rule.organization_id, requested_by_user_id=rule.user_id,
        job_type="ask_research", mode="research", depth="standard", status="queued", idempotency_key=key,
        query_params={"goal": goal[:4000], "max_records": dataset.target_count, "dispatch_mode": "worker_cron",
                      "monitor_rule_id": str(rule.id), "monitor_dataset_id": str(dataset.id), "quota_reserved": True,
                      "extra_params": {"policy_mode": "local_only"}},
        budget_json={"max_records": dataset.target_count, "max_fetch_urls": 10, "max_time_seconds": 120})
    db.add(job)
    db.flush()
    rule.last_run_at = now
    rule.next_run_at = now + timedelta(minutes=rule.cadence_minutes)
    _audit_monitor(db, rule, "monitor.research_queued", job_id=str(job.id))
    return job


def finish_research_monitor(db: Session, job: ResearchJob) -> None:
    """Record a completed job's evidence snapshot once, in the completion transaction."""
    params = job.query_params or {}
    if not job.idempotency_key or not job.idempotency_key.startswith("monitor:") or not params.get("monitor_rule_id"):
        return
    rule = db.query(MonitorRule).filter_by(id=uuid.UUID(params["monitor_rule_id"]),
        organization_id=job.organization_id, user_id=job.requested_by_user_id).with_for_update().first()
    if not rule:
        return
    run = db.query(MonitorRun).filter_by(job_id=job.id).first()
    if run and (job.status != "completed" or run.status in {"changed", "unchanged"}):
        return
    dataset_id = uuid.UUID(params["monitor_dataset_id"])
    rows = db.query(DatasetRow).filter_by(organization_id=job.organization_id, dataset_id=dataset_id).all()
    # Retain older rows for review while comparing only evidence found in this run.
    rows = [row for row in rows if (row.row_data_json or {}).get("_monitor_job_id") == str(job.id)]
    if job.status != "completed":
        dataset = db.query(DatasetDefinition).filter_by(id=dataset_id, organization_id=job.organization_id).first()
        if dataset and dataset.status == "running":
            apply_state_transition(db, dataset, "status", "failed", workflow="dataset", actor_role="worker",
                                   resource_type="dataset", resource_id=dataset.id, actor_user_id=job.requested_by_user_id,
                                   actor_org_id=job.organization_id, metadata={"trigger": "monitor_job_failed"})
        db.add(MonitorRun(rule_id=rule.id, organization_id=job.organization_id, job_id=job.id, status="failed",
                          diff_summary="Research did not complete; the previous baseline was retained."))
        _audit_monitor(db, rule, "monitor.research_failed", job_id=str(job.id), status=job.status)
        return
    if not rows:
        # A missing provider or empty result must not erase a previously evidenced baseline.
        if run and run.status == "failed":
            return
        if not run:
            run = MonitorRun(rule_id=rule.id, organization_id=job.organization_id, job_id=job.id)
            db.add(run)
        run.status = "failed"
        run.diff_summary = "No evidence-backed leads were returned; the previous baseline was retained."
        run.snapshot_excerpt = json.dumps({"dataset_id": str(dataset_id), "job_id": str(job.id), "sources": []})
        _audit_monitor(db, rule, "monitor.research_failed", job_id=str(job.id), reason="empty_result")
        return
    digest, count = _dataset_snapshot(rows)
    changed = bool(rule.last_snapshot_hash and rule.last_snapshot_hash != digest)
    sources = sorted({str(v.get("source_url")) for row in rows for v in (row.cell_provenance_json or {}).values()
                      if isinstance(v, dict) and v.get("source_url")})[:20]
    summary = f"Research found {count} saved leads. " + ("Evidence changed." if changed else "Baseline recorded or unchanged.")
    dedupe_key = f"monitor:{rule.id}:{digest}"
    existing_alert = None
    if changed and rule.notify_in_app:
        existing_alert = db.query(MonitorRun).filter_by(
            rule_id=rule.id, organization_id=rule.organization_id, alert_dedupe_key=dedupe_key
        ).first()
    if changed and rule.notify_in_app and existing_alert is None:
        notify_organization(db, organization_id=rule.organization_id, kind="ask_monitor_change",
                            title=f"ASK Research Monitor: {rule.name}", body=summary, link_url=f"/ask?job={job.id}")
    if not run:
        run = MonitorRun(rule_id=rule.id, organization_id=job.organization_id, job_id=job.id)
        db.add(run)
    run.status = "changed" if changed else "unchanged"
    run.diff_summary = summary
    run.snapshot_excerpt = json.dumps({"dataset_id": str(dataset_id), "job_id": str(job.id), "sources": sources})
    run.notification_created = changed and rule.notify_in_app and existing_alert is None
    run.alert_dedupe_key = dedupe_key if run.notification_created else None
    rule.last_snapshot_hash = digest
    _audit_monitor(db, rule, "monitor.research_finished", job_id=str(job.id), status=run.status)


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
    _audit_monitor(db, rule, "monitor.run_failed", reason="research_allowance")
    return run


def _evaluation_failed(db: Session, rule: MonitorRule, message: str, now: datetime, *, retry: bool) -> MonitorRun:
    delay = timedelta(minutes=rule.cadence_minutes)
    if retry:
        recent = (db.query(MonitorRun.status)
                  .filter(MonitorRun.rule_id == rule.id, MonitorRun.ran_at > now - delay)
                  .order_by(MonitorRun.ran_at.desc()).limit(_MAX_EVALUATION_ATTEMPTS - 1).all())
        failures = 0
        for (previous_status,) in recent:
            if previous_status != "failed":
                break
            failures += 1
        if failures < _MAX_EVALUATION_ATTEMPTS - 1:
            delay = min(delay, timedelta(minutes=2 ** failures))
    rule.last_run_at = now
    rule.next_run_at = now + delay
    run = MonitorRun(rule_id=rule.id, organization_id=rule.organization_id, status="failed",
                     diff_summary=message, notification_created=False, ran_at=now)
    db.add(run)
    _audit_monitor(db, rule, "monitor.run_failed", reason="evaluation")
    db.commit()
    return run


def execute_monitor_rule(db: Session, rule: MonitorRule, *, role: str = "buyer") -> MonitorRun:
    if rule.status != "active":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Monitor rule is '{rule.status}'.")

    if rule.target_type == "rfq_watch":
        raise HTTPException(status_code=409, detail="Research monitors must use the durable job queue.")

    now = datetime.now(timezone.utc)
    is_first_baseline = rule.last_snapshot_hash is None
    previous_run = (
        db.query(MonitorRun)
        .filter(MonitorRun.rule_id == rule.id, MonitorRun.status.in_(["changed", "unchanged"]))
        .order_by(MonitorRun.ran_at.desc())
        .first()
    )
    previous_excerpt = previous_run.snapshot_excerpt if previous_run else None

    if rule.target_type == "url":
        try:
            validate_public_url(rule.target_value)
        except SSRFBlockedError as exc:
            return _evaluation_failed(db, rule, str(exc), now, retry=False)

    try:
        evaluator = MonitorEvaluator()
        common: dict[str, Any] = dict(rule_id=str(rule.id), previous_hash=rule.last_snapshot_hash,
                      previous_excerpt=previous_excerpt, condition_prompt=rule.condition_prompt)
        if rule.target_type == "url":
            eval_res = evaluator.evaluate_url_monitor(target_url=rule.target_value, **common)
        else:
            eval_res = evaluator.evaluate_topic_monitor(target_value=rule.target_value, **common)
    except Exception as exc:
        logger.warning("Monitor evaluation failed (%s)", type(exc).__name__, extra={"monitor_rule_id": str(rule.id)})
        return _evaluation_failed(db, rule, "Monitor evaluation failed.", now, retry=role == "monitor_scheduler")

    if eval_res.status == "failed" or not eval_res.snapshot_hash:
        return _evaluation_failed(db, rule, eval_res.error or "Monitor evaluation returned no snapshot.",
                                  now, retry=role == "monitor_scheduler")

    new_hash = eval_res.snapshot_hash
    changed = eval_res.status == "changed" and new_hash != rule.last_snapshot_hash
    diff_summary = eval_res.diff_summary
    excerpt = eval_res.snapshot_excerpt
    dedupe_key = eval_res.alert_dedupe_key or f"mon-{rule.id}-{new_hash[:16]}"

    notif_created = False
    if changed and not is_first_baseline and rule.notify_in_app and eval_res.should_notify:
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
    _audit_monitor(db, rule, "monitor.run_finished", status=run.status, notification_created=notif_created)
    db.commit()
    return run


def run_due_monitor_rules(*, max_rules: int = 5) -> int:
    """Execute due active monitor rules for the local scheduler worker."""
    db = SessionLocal()
    executed = 0
    try:
        set_rls_context(db, role="monitor_scheduler", bypass=True)
        now = datetime.now(timezone.utc)
        seen = set()
        for _ in range(max_rules):
            rule = (db.query(MonitorRule).filter(MonitorRule.status == "active", MonitorRule.next_run_at <= now,
                                                  MonitorRule.id.notin_(seen))
                    .order_by(MonitorRule.next_run_at.asc()).with_for_update(skip_locked=True).first())
            if rule is None:
                break
            rule_id = rule.id
            seen.add(rule_id)
            try:
                if rule.expires_at and rule.expires_at <= now:
                    apply_state_transition(db, rule, "status", "expired", workflow="monitor_rule",
                                           actor_role="worker", resource_type="monitor_rule", resource_id=rule.id,
                                           actor_user_id=rule.user_id, actor_org_id=rule.organization_id,
                                           metadata={"trigger": "monitor_expired"})
                    db.commit()
                elif rule.target_type == "rfq_watch":
                    executed += int(enqueue_research_monitor(db, rule) is not None)
                    db.commit()
                else:
                    execute_monitor_rule(db, rule, role="monitor_scheduler")
                    executed += 1
            except Exception:
                db.rollback()
                logger.exception("Scheduled monitor failed", extra={"monitor_rule_id": str(rule_id)})
        return executed
    finally:
        db.close()


def start_monitor_scheduler(*, stop_event: threading.Event, interval_seconds: int = 60) -> threading.Thread:
    """Start the single-process local scheduler; production may run this as a worker."""
    def _loop() -> None:
        while not stop_event.wait(interval_seconds):
            try:
                run_due_monitor_rules()
            except Exception:
                logger.exception("Monitor rule tick failed")
            try:
                from app.security.rate_limit import prune_rate_limit_windows
                from app.services.agri_data import run_data_tick
                from app.services.ask_dispatch import run_next_job

                run_next_job()
                run_data_tick()
                prune_rate_limit_windows()
                from app.services.sourcing_recommendations import run_sourcing_tick

                run_sourcing_tick()
                from app.services.trade_operations_scheduler import run_trade_overdue_tick
                run_trade_overdue_tick()
            except Exception:
                logger.exception("Monitor scheduler tick failed")

    worker = threading.Thread(target=_loop, name="agroverse-monitor-scheduler", daemon=True)
    worker.start()
    return worker
