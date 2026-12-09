"""Monitor rule scheduler & deduplicated change-detection runner."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models import MonitorRule, MonitorRun
from app.security.ask_guards import SSRFBlockedError, validate_public_url
from app.services.notifications import notify_organization
from app.trade_ai.ask import MonitorEvaluator


def execute_monitor_rule(db: Session, rule: MonitorRule) -> MonitorRun:
    if rule.status != "active":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Monitor rule is '{rule.status}'.")

    now = datetime.now(timezone.utc)
    is_first_baseline = rule.last_snapshot_hash is None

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
        content = f"{rule.target_type}:{rule.target_value}|condition:{rule.condition_prompt}"
        new_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        changed = (not is_first_baseline) and (new_hash != rule.last_snapshot_hash)
        diff_summary = "Topic/RFQ watch snapshot checked."
        excerpt = content[:400]
        dedupe_key = f"mon-{rule.id}-{new_hash[:16]}"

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
