"""TinyResearch contract and ASK persistence tests."""

from __future__ import annotations

import os
import time
from types import SimpleNamespace

import httpx
import pytest

from app.models import AgentEvent, AskMessage, ResearchTask
from app.services.tinyfish_research import poll_tinyfish_research_job, start_tinyfish_research_job
from app.trade_ai.ask.tinyfish_client import TinyFishClient


def test_tinyfish_async_research_contract_start_poll_cancel(monkeypatch) -> None:
    monkeypatch.setenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "true")
    replies = [
        {"research_run_id": "run-123", "error": None},
        {
            "research_run_id": "run-123",
            "status": "COMPLETED",
            "deep_result": {"result": "Report", "citations": ["https://fao.org/report"]},
        },
        {"research_run_id": "run-123", "status": "CANCELLED", "cancelled": True},
    ]
    calls = []

    def fake_request(method: str, url: str, **kwargs):
        calls.append((method, url, kwargs))
        payload = replies.pop(0)

        class Response:
            status_code = 200
            content = b"{}"

            def json(self):
                return payload

        return Response()

    monkeypatch.setattr(httpx, "request", fake_request)
    client = TinyFishClient(
        api_key="test-key",
        enabled=True,
        research_url="https://agent.test",
    )

    assert client.start_research_async(query="Research rice trade", mode="deep")["research_run_id"] == "run-123"
    assert client.get_research_run("run-123")["status"] == "COMPLETED"
    assert client.cancel_research_run("run-123")["cancelled"] is True

    assert [(method, url) for method, url, _ in calls] == [
        ("POST", "https://agent.test/v1/automation/run-research-async"),
        ("GET", "https://agent.test/v1/research-run/run-123"),
        ("POST", "https://agent.test/v1/research-run/run-123/cancel"),
    ]
    assert calls[0][2]["json"] == {"query": "Research rice trade", "mode": "deep"}
    assert all(call[2]["headers"]["X-API-Key"] == "test-key" for call in calls)


class _Query:
    def __init__(self, db, model):
        self.db = db
        self.model = model

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def count(self):
        return sum(isinstance(item, self.model) for item in self.db.items)

    def first(self):
        return next((item for item in self.db.items if isinstance(item, self.model)), None)


class _DB:
    def __init__(self):
        self.items = []
        self.commits = 0

    def query(self, model):
        return _Query(self, model)

    def add(self, item):
        self.items.append(item)

    def commit(self):
        self.commits += 1

    def get(self, model, _key):
        return None


def test_tinyfish_research_run_is_persisted_into_ask_job(monkeypatch) -> None:
    monkeypatch.setattr("app.services.tinyfish_research.get_settings",
                        lambda: SimpleNamespace(ASK_ALLOW_PAID_PROVIDERS=True))
    monkeypatch.setattr(
        "app.services.tinyfish_research.TinyFishClient",
        lambda: SimpleNamespace(
            configured=True,
            mode="primary",
            start_research_async=lambda **kwargs: {"research_run_id": "run-456", "error": None},
        ),
    )
    db = _DB()
    job = SimpleNamespace(
        id="job-1",
        organization_id="org-1",
        conversation_id="conversation-1",
        mode="research",
        status="queued",
        provider_used=None,
        started_at=None,
        completed_at=None,
        error_message=None,
        query_params={"goal": "Research Indian basmati market", "extra_params": {
            "policy_mode": "auto_local_first", "web_consent": True,
            "tinyfish_research_consent": True, "tinyfish_research_mode": "deep"}},
        result_summary=None,
    )

    assert start_tinyfish_research_job(db, job=job, user_id="user-1", role="member") is True
    assert job.status == "running"
    assert job.provider_used == "tinyfish_research"
    assert job.query_params["tinyfish_research"]["research_run_id"] == "run-456"
    assert any(isinstance(item, ResearchTask) and item.status == "running" for item in db.items)
    assert any(isinstance(item, AgentEvent) and item.event_type == "tool_start" for item in db.items)


    monkeypatch.setattr(
        "app.services.tinyfish_research.TinyFishClient",
        lambda: SimpleNamespace(
            configured=True,
            get_research_run=lambda _run_id: {
                "research_run_id": "run-456",
                "status": "COMPLETED",
                "deep_result": {
                    "result": "Verified report text",
                    "citations": ["https://fao.org/market-report", "javascript:alert(1)"],
                    "termination_reason": "planner_done",
                },
            },
        ),
    )
    assert poll_tinyfish_research_job(db, job=job) is True
    assert job.status == "completed"
    assert job.result_summary["answer_markdown"] == "Verified report text"
    assert job.result_summary["citations"] == [
        {
            "title": "fao.org",
            "url": "https://fao.org/market-report",
            "source_type": "tinyfish_research",
            "retrieved_at": job.result_summary["citations"][0]["retrieved_at"],
        }
    ]
    assert sum(isinstance(item, AskMessage) for item in db.items) == 1
    assert any(isinstance(item, AgentEvent) and item.event_type == "completed" for item in db.items)


def test_tinyfish_start_requires_paid_opt_in_and_nonlocal_policy(monkeypatch) -> None:
    monkeypatch.setattr("app.services.tinyfish_research.get_settings",
                        lambda: SimpleNamespace(ASK_ALLOW_PAID_PROVIDERS=False))
    monkeypatch.setattr("app.services.tinyfish_research.TinyFishClient",
                        lambda: pytest.fail("Paid provider must not be initialized"))
    job = SimpleNamespace(mode="research", query_params={"extra_params": {"policy_mode": "auto_local_first"}})
    assert start_tinyfish_research_job(_DB(), job=job, user_id="user", role="buyer") is False
    monkeypatch.setattr("app.services.tinyfish_research.get_settings",
                        lambda: SimpleNamespace(ASK_ALLOW_PAID_PROVIDERS=True))
    job.query_params = {"extra_params": {"policy_mode": "local_only"}}
    assert start_tinyfish_research_job(_DB(), job=job, user_id="user", role="buyer") is False


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("TINYFISH_STAGING_INTEGRATION") != "1"
    or not os.getenv("TINYFISH_API_KEY")
    or os.getenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "").lower() not in {"1", "true", "yes", "on"},
    reason=(
        "Set TINYFISH_STAGING_INTEGRATION=1, ASK_OPTIONAL_INTEGRATIONS_ENABLED=true, "
        "and TINYFISH_API_KEY to run the billable TinyResearch staging test."
    ),
)
def test_tinyfish_staging_research_lifecycle() -> None:
    """Opt-in live contract check. Each successful deep run is billed by TinyFish."""
    client = TinyFishClient(enabled=True)
    response = client.start_research_async(
        query="Find one official FAO source describing the FAO Food Price Index and summarize it in two sentences.",
        mode="deep",
    )
    run_id = response.get("research_run_id")
    assert isinstance(run_id, str) and run_id
    deadline = time.monotonic() + 46 * 60
    while time.monotonic() < deadline:
        run = client.get_research_run(run_id)
        state = str(run.get("status") or "").upper()
        if state in {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"}:
            if state == "COMPLETED":
                result = run.get("deep_result") or {}
                assert isinstance(result.get("result"), str) and result["result"].strip()
                assert isinstance(result.get("citations"), list)
            else:
                pytest.fail(f"TinyResearch staging run ended with {state}: {run.get('error')}")
            return
        time.sleep(15)
    client.cancel_research_run(run_id)
    pytest.fail("TinyResearch staging run exceeded the documented 45-minute run budget.")
