from types import SimpleNamespace

import pytest

from app.models.billing import BillingSubscription
from app.services import billing


@pytest.mark.parametrize(("environment", "runtime", "admin", "allowance", "expected"), [
    ("development", "postgresql://localhost/db", "postgresql://127.0.0.1/db", 1000, 1000),
    ("development", "postgresql://[::1]/db", "postgresql://localhost/db", 1000, 1000),
    ("development", "postgresql://localhost/db", "postgresql://remote.example/db", 1000, 0),
    ("production", "postgresql://localhost/db", "postgresql://localhost/db", 1000, 0),
    ("test", "postgresql://localhost/db", "postgresql://localhost/db", 1000, 0),
    ("development", "postgresql://localhost/db", "postgresql://localhost/db", 0, 0),
])
def test_preview_allowance_is_loopback_development_only(monkeypatch, environment, runtime, admin, allowance, expected):
    settings = SimpleNamespace(APP_ENV=environment, DATABASE_URL=runtime, DATABASE_ADMIN_URL=admin,
                               LOCAL_RESEARCH_TEST_ALLOWANCE=allowance)
    monkeypatch.setattr(billing, "get_settings", lambda: settings)
    assert billing.local_research_test_allowance() == expected


def test_preview_allowance_does_not_reduce_plan_limits(monkeypatch):
    monkeypatch.setattr(billing, "local_research_test_allowance", lambda: 1000)
    sub = BillingSubscription(plan="free", status="active", overrides={"research": 1200})
    assert billing.limits(sub)["research"] == 1200
