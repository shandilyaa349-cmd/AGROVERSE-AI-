from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import HTTPException

from app.api.v1 import health


class _QueryResult:
    def mappings(self):
        return self

    def one_or_none(self):
        return {"is_superuser": False, "bypasses_rls": False}

    def scalar_one(self):
        return True


class _RevisionResult(_QueryResult):
    def scalar_one(self):
        return health.EXPECTED_SCHEMA_REVISION


class _Session:
    def execute(self, query):
        return _RevisionResult() if "alembic_version" in str(query) else _QueryResult()

    def close(self):
        pass


def test_ready_checks_runtime_and_internal_admin_database_sessions(monkeypatch):
    monkeypatch.setattr(health, "SessionLocal", _Session)
    monkeypatch.setattr(health, "get_admin_session", _Session)

    assert health.ready() == {
        "status": "ready",
        "database": "connected",
        "admin_database": "connected",
    }


def test_readiness_rejects_outdated_schema(monkeypatch):
    class _OldRevision(_RevisionResult):
        def scalar_one(self):
            return "older_revision"

    class _OldSession(_Session):
        def execute(self, query):
            return _OldRevision() if "alembic_version" in str(query) else _QueryResult()

    monkeypatch.setattr(health, "SessionLocal", _Session)
    monkeypatch.setattr(health, "get_admin_session", _OldSession)
    with pytest.raises(HTTPException) as error:
        health.ready()
    assert error.value.status_code == 503


def test_readiness_revision_matches_alembic_head():
    backend = Path(__file__).resolve().parents[1]
    config = Config()
    config.set_main_option("script_location", str(backend / "alembic"))
    assert ScriptDirectory.from_config(config).get_current_head() == health.EXPECTED_SCHEMA_REVISION
