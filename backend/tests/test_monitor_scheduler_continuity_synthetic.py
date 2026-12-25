"""Synthetic scheduler continuity checks. No database or provider connections."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services import monitor_scheduler as scheduler


@pytest.fixture
def rule():
    return SimpleNamespace(
        id=uuid4(), organization_id=uuid4(), user_id=uuid4(), name="Synthetic monitor",
        status="active", target_type="topic", target_value="Synthetic topic",
        condition_prompt="synthetic", cadence_minutes=60, notify_in_app=True,
        last_snapshot_hash="old", last_run_at=None, next_run_at=None, expires_at=None,
    )


@pytest.fixture
def isolated(monkeypatch):
    audit = MagicMock()
    notify = MagicMock()
    monkeypatch.setattr(scheduler, "record_audit_log", audit)
    monkeypatch.setattr(scheduler, "notify_organization", notify)
    return audit, notify


def test_evaluation_failure_retries_then_returns_to_cadence(rule, isolated, monkeypatch):
    db = MagicMock()
    query = db.query.return_value
    query.filter.return_value.order_by.return_value.first.return_value = None
    recent = query.filter.return_value.order_by.return_value.limit.return_value
    evaluator = MagicMock()
    evaluator.evaluate_topic_monitor.side_effect = RuntimeError("synthetic failure")
    monkeypatch.setattr(scheduler, "MonitorEvaluator", lambda: evaluator)
    for history, expected_minutes in [([], 1), ([("failed",)], 2), ([("failed",), ("failed",)], 60)]:
        recent.all.return_value = history
        run = scheduler.execute_monitor_rule(db, rule, role="monitor_scheduler")
        assert run.status == "failed"
        assert rule.last_snapshot_hash == "old"
        assert rule.next_run_at - rule.last_run_at == timedelta(minutes=expected_minutes)
    assert isolated[0].call_count == 3
    isolated[1].assert_not_called()


@pytest.mark.parametrize("should_notify,duplicate,expected", [(False, False, False), (True, True, False), (True, False, True)])
def test_notification_respects_evaluator_and_deduplication(rule, isolated, monkeypatch, should_notify, duplicate, expected):
    db = MagicMock()
    query = db.query.return_value
    query.filter.return_value.order_by.return_value.first.return_value = None
    query.filter.return_value.first.return_value = object() if duplicate else None
    evaluator = MagicMock()
    evaluator.evaluate_topic_monitor.return_value = SimpleNamespace(
        status="changed", snapshot_hash="new", diff_summary="Synthetic change",
        snapshot_excerpt="Synthetic excerpt", alert_dedupe_key="synthetic-key", should_notify=should_notify,
    )
    monkeypatch.setattr(scheduler, "MonitorEvaluator", lambda: evaluator)
    run = scheduler.execute_monitor_rule(db, rule)
    assert run.status == "changed"
    assert run.notification_created is expected
    assert isolated[1].call_count == int(expected)
    assert rule.last_snapshot_hash == "new"


def test_research_completion_deduplicates_and_retains_baseline(rule, isolated):
    job = SimpleNamespace(id=uuid4(), organization_id=rule.organization_id,
                          requested_by_user_id=rule.user_id, status="completed",
                          idempotency_key="monitor:synthetic",
                          query_params={"monitor_rule_id": str(rule.id), "monitor_dataset_id": str(uuid4())})
    row = SimpleNamespace(dedupe_key="synthetic", row_data_json={"_monitor_job_id": str(job.id), "name": "Synthetic"},
                          cell_provenance_json={})
    db = MagicMock()
    run_query = MagicMock()
    run_query.filter_by.return_value.first.side_effect = [None, object()]
    def query(model):
        result = MagicMock()
        if model is scheduler.MonitorRule:
            result.filter_by.return_value.with_for_update.return_value.first.return_value = rule
        elif model is scheduler.MonitorRun:
            return run_query
        elif model is scheduler.DatasetRow:
            result.filter_by.return_value.all.return_value = [row]
        return result
    db.query.side_effect = query
    scheduler.finish_research_monitor(db, job)
    run = db.add.call_args.args[0]
    assert run.status == "changed"
    assert not run.notification_created
    assert rule.last_snapshot_hash != "old"
    isolated[1].assert_not_called()


def test_expired_research_rule_is_not_queued(rule, isolated, monkeypatch):
    rule.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    reserve = MagicMock()
    monkeypatch.setattr(scheduler, "reserve_research", reserve)
    db = MagicMock()
    assert scheduler.enqueue_research_monitor(db, rule) is None
    assert rule.status == "expired"
    reserve.assert_not_called()


def test_research_restarts_failed_dataset_with_allowed_actor(rule, isolated, monkeypatch):
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    dataset = SimpleNamespace(id=uuid4(), status="failed", target_count=4)
    reserve = MagicMock()
    transition = MagicMock()
    monkeypatch.setattr(scheduler, "reserve_research", reserve)
    monkeypatch.setattr(scheduler, "_monitor_dataset", lambda *_: dataset)
    monkeypatch.setattr(scheduler, "apply_state_transition", transition)
    job = scheduler.enqueue_research_monitor(db, rule)
    assert job.status == "queued"
    assert job.query_params["monitor_dataset_id"] == str(dataset.id)
    assert transition.call_args.kwargs["actor_role"] == "worker"
    reserve.assert_called_once()
    isolated[0].assert_called_once()


def test_active_research_does_not_reserve_quota(rule, isolated, monkeypatch):
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = object()
    reserve = MagicMock()
    monkeypatch.setattr(scheduler, "reserve_research", reserve)
    assert scheduler.enqueue_research_monitor(db, rule) is None
    reserve.assert_not_called()
    isolated[0].assert_not_called()


def test_empty_research_preserves_baseline_and_is_idempotent(rule, isolated):
    job = SimpleNamespace(id=uuid4(), organization_id=rule.organization_id,
                          requested_by_user_id=rule.user_id, status="completed",
                          idempotency_key="monitor:synthetic",
                          query_params={"monitor_rule_id": str(rule.id), "monitor_dataset_id": str(uuid4())})
    run = scheduler.MonitorRun(status="failed")
    db = MagicMock()
    def query(model):
        result = MagicMock()
        if model is scheduler.MonitorRule:
            result.filter_by.return_value.with_for_update.return_value.first.return_value = rule
        elif model is scheduler.MonitorRun:
            result.filter_by.return_value.first.return_value = run
        elif model is scheduler.DatasetRow:
            result.filter_by.return_value.all.return_value = []
        return result
    db.query.side_effect = query
    scheduler.finish_research_monitor(db, job)
    assert rule.last_snapshot_hash == "old"
    isolated[0].assert_not_called()
    isolated[1].assert_not_called()
