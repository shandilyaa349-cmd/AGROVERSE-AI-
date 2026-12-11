from app.api.v1 import health


class _QueryResult:
    def mappings(self):
        return self

    def one_or_none(self):
        return {"is_superuser": False, "bypasses_rls": False}

    def scalar_one(self):
        return True


class _Session:
    def execute(self, _query):
        return _QueryResult()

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
