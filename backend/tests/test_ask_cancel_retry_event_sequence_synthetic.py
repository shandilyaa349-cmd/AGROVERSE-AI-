"""Synthetic, offline checks for ASK cancellation and retry event continuity."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api import ask


class SyntheticQuery:
    def __init__(self, db, entity):
        self.db = db
        self.entity = entity
        self.filters = ()
        self.locked = False

    def filter(self, *filters):
        self.filters = filters
        return self

    def populate_existing(self):
        return self

    def with_for_update(self):
        self.locked = True
        return self

    def first(self):
        if self.entity is ask.ResearchJob:
            assert self.locked
            return self.db.job
        assert self.entity is ask.ResearchTask
        return None

    def scalar(self):
        assert self.entity.name == "max"
        assert self.filters[0].left.key == "job_id"
        job_id = self.filters[0].right.value
        return max((event.seq for event in self.db.events if event.job_id == job_id), default=None)


class SyntheticStore:
    def __init__(self, job):
        self.job = job
        self.events = []

    def get(self, model, job_id):
        assert model is ask.ResearchJob
        return self.job if job_id == self.job.id else None

    def query(self, entity):
        return SyntheticQuery(self, entity)

    def add(self, event):
        self.events.append(event)

    def commit(self):
        pass


@pytest.fixture
def synthetic(monkeypatch):
    auth = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), role="trader")
    job = SimpleNamespace(
        id=uuid4(), organization_id=auth.org_id, requested_by_user_id=auth.user_id,
        status="running", cancel_requested=False, idempotency_key=None,
        provider_used="tinyfish_research",
        query_params={"tinyfish_research": {"research_run_id": "synthetic-run"}},
    )
    db = SyntheticStore(job)
    monkeypatch.setattr(ask, "set_rls_context", lambda *a, **kw: None)
    monkeypatch.setattr(ask, "poll_tinyfish_research_job", lambda *a, **kw: None)
    monkeypatch.setattr(ask, "reserve_research", lambda *a, **kw: None)
    monkeypatch.setattr(ask, "TinyFishClient", lambda: SimpleNamespace(cancel_research_run=lambda _: None))
    monkeypatch.setattr("app.services.monitor_scheduler.finish_research_monitor", lambda *a: None)
    monkeypatch.setattr(ask, "apply_state_transition", lambda _db, obj, _field, target, **kw: setattr(obj, "status", target))
    monkeypatch.setattr(ask, "AskJobOut", SimpleNamespace(model_validate=lambda obj: obj))
    return db, job, auth


@pytest.mark.parametrize("previous,expected", [([], 1), ([1, 7], 8), ([3, 12], 13)])
def test_cancel_uses_highest_sequence_for_this_job(synthetic, previous, expected):
    db, job, auth = synthetic
    db.events = [SimpleNamespace(job_id=job.id, seq=seq) for seq in previous]
    db.events.append(SimpleNamespace(job_id=uuid4(), seq=99))
    ask.cancel_ask_job(job.id, auth, db)
    assert job.status == "cancelled"
    assert db.events[-1].seq == expected
    assert db.events[-1].event_type == "cancelled"


def test_retry_preserves_history_and_next_cancel_advances(synthetic):
    db, job, auth = synthetic
    db.events = [SimpleNamespace(job_id=job.id, seq=7)]
    ask.cancel_ask_job(job.id, auth, db)
    ask.retry_ask_job(job.id, auth, db)
    assert job.status == "queued"
    assert job.cancel_requested is False
    assert "tinyfish_research" not in job.query_params
    assert [event.seq for event in db.events] == [7, 8]
    job.query_params["tinyfish_research"] = {"research_run_id": "synthetic-next-run"}
    ask.cancel_ask_job(job.id, auth, db)
    assert [event.seq for event in db.events] == [7, 8, 9]


def test_retry_rejects_active_job_without_changing_history(synthetic):
    db, job, auth = synthetic
    with pytest.raises(HTTPException) as exc:
        ask.retry_ask_job(job.id, auth, db)
    assert exc.value.status_code == 409
    assert db.events == []
