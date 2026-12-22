"""ASK budget accounting must not accept invalid charges."""
import math

import pytest

from app.security.ask_guards import AskBudgetTracker


@pytest.mark.parametrize("method", ["charge_step", "charge_urls", "charge_records", "charge_tokens"])
@pytest.mark.parametrize("count", [-1, 1.5, True])
def test_invalid_counts_leave_budget_unchanged(method, count):
    tracker = AskBudgetTracker()
    before = tracker.summary()
    with pytest.raises(ValueError):
        getattr(tracker, method)(count)
    after = tracker.summary()
    for key in ("steps_used", "urls_fetched", "records_collected", "llm_tokens_used", "estimated_cost_usd"):
        assert after[key] == before[key]


@pytest.mark.parametrize("cost", [-0.1, math.nan, math.inf, -math.inf])
def test_invalid_cost_cannot_poison_budget(cost):
    tracker = AskBudgetTracker()
    with pytest.raises(ValueError):
        tracker.charge_tokens(1, estimated_cost_usd=cost)
    assert tracker.llm_tokens_used == 0
    assert tracker.estimated_cost_usd == 0
