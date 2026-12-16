from app.services import scheduler_tick


def test_scheduler_tick_is_bounded_and_runs_maintenance(monkeypatch):
    monkeypatch.setattr("app.services.trade_operations_scheduler.run_trade_overdue_tick", lambda **_: 0)
    monkeypatch.setattr("app.services.sourcing_recommendations.run_sourcing_tick", lambda **_: 0)
    calls = {"jobs": 0, "pruned": 0, "monitors": 0}

    def fake_job():
        calls["jobs"] += 1
        return calls["jobs"] < 3

    monkeypatch.setattr("app.services.ask_dispatch.run_next_job", fake_job)
    monkeypatch.setattr(
        "app.security.rate_limit.prune_rate_limit_windows",
        lambda: calls.__setitem__("pruned", calls["pruned"] + 1),
    )
    monkeypatch.setattr(
        "app.services.monitor_scheduler.run_due_monitor_rules",
        lambda *, max_rules: calls.__setitem__("monitors", max_rules) or max_rules,
    )

    result = scheduler_tick.run_scheduler_tick(max_jobs=5, max_monitor_rules=2)

    assert calls == {"jobs": 3, "pruned": 1, "monitors": 2}
    assert result == {"jobs_processed": 2, "monitor_rules_processed": 2}
