"""Offline checks for ASK's TinyFish research event adapter."""

from types import SimpleNamespace

from app.models import AgentEvent
from app.services import tinyfish_research as research


class EventQuery:
    def __init__(self, events):
        self.events = events
        self.job_id = None

    def filter(self, expression):
        self.job_id = expression.right.value
        return self

    def order_by(self, *_):
        return self

    def first(self):
        matching = [event for event in self.events if event.job_id == self.job_id]
        return max(matching, key=lambda event: event.seq, default=None)


class EventStore:
    def __init__(self):
        self.events = []

    def query(self, model):
        assert model is AgentEvent
        return EventQuery(self.events)

    def add(self, event):
        self.events.append(event)

    def commit(self):
        pass


def test_event_sequence_resumes_after_gaps_and_is_scoped_to_job():
    db = EventStore()
    job = SimpleNamespace(id="job-a", organization_id="org-a")
    db.events.extend([AgentEvent(job_id="job-a", seq=7), AgentEvent(job_id="job-b", seq=99)])
    research._event(db, job, "tool_result", {"status": "RUNNING"})
    research._event(db, job, "completed", {})
    assert [event.seq for event in db.events if event.job_id == job.id] == [7, 8, 9]


def test_poll_preserves_plan_and_filters_unusable_citations(monkeypatch):
    db = EventStore()
    job = SimpleNamespace(
        id="job-a", organization_id="org-a", conversation_id=None, status="running",
        provider_used="tinyfish_research", result_summary=None,
        query_params={"tinyfish_research": {"research_run_id": "run-a", "last_status": "QUEUED"}},
    )
    monkeypatch.setattr(research, "_transition_job", lambda *_args, **_kwargs: None)
    replies = iter([
        {"status": "RUNNING"},
        {"status": "COMPLETED", "deep_result": {"result": "Synthetic report", "citations": [
            "https://example.org/report", "https://example.org/report", "https://user:pass@example.org/",
            "https://[invalid", None, "javascript:alert(1)",
        ]}},
    ])
    monkeypatch.setattr(research, "TinyFishClient", lambda: SimpleNamespace(
        configured=True, get_research_run=lambda _id: next(replies),
    ))
    monkeypatch.setattr(research, "_task", lambda *_: None)
    monkeypatch.setattr(research, "_transition_job", lambda _db, current, target, **_: setattr(current, "status", target))
    research._event(db, job, "plan", {"plan": ["Retrieve report"]})
    assert research.poll_tinyfish_research_job(db, job=job)
    assert [event.event_type for event in db.events] == ["plan", "tool_result"]
    assert db.events[-1].payload_json["status"] == "RUNNING"
    job.query_params["tinyfish_research"].pop("last_polled_at")
    assert research.poll_tinyfish_research_job(db, job=job)
    assert job.status == "completed"
    assert [item["url"] for item in job.result_summary["citations"]] == ["https://example.org/report"]
    assert [event.seq for event in db.events] == [1, 2, 3]
