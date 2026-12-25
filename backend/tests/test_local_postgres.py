from types import SimpleNamespace

import pytest

import local_postgres


def local_settings(**overrides):
    values = {
        "APP_ENV": "test",
        "DATABASE_URL": "postgresql+pg8000://app@127.0.0.1:5439/test",
        "DATABASE_ADMIN_URL": "postgresql+pg8000://admin@127.0.0.1:5439/test",
    }
    return SimpleNamespace(**(values | overrides))


def test_rejects_nonlocal_startup(monkeypatch):
    monkeypatch.setattr(local_postgres.subprocess, "run", lambda *a, **k: pytest.fail("Unexpected process"))
    with pytest.raises(RuntimeError, match="loopback"):
        local_postgres.ensure_local_postgres(local_settings(DATABASE_URL="postgresql://example.com:5439/test"))


@pytest.mark.parametrize("status, expected_start", [(1, True), (0, False)])
def test_starts_or_waits_for_existing_cluster(tmp_path, monkeypatch, status, expected_start):
    pg_bin = tmp_path / "bin"
    data = tmp_path / "data"
    pg_bin.mkdir()
    data.mkdir()
    for path in (pg_bin / "pg_ctl.exe", pg_bin / "pg_isready.exe", data / "PG_VERSION"):
        path.touch()
    monkeypatch.setenv("AGROVERSE_PG_BIN", str(pg_bin))
    monkeypatch.setenv("AGROVERSE_PG_DATA", str(data))
    calls = []
    readiness = iter([1, 0])

    def run(args, **kwargs):
        calls.append(args)
        if args[0].endswith("pg_isready.exe"):
            return SimpleNamespace(returncode=next(readiness))
        return SimpleNamespace(returncode=status if "status" in args else 0)

    monkeypatch.setattr(local_postgres.subprocess, "run", run)
    local_postgres.ensure_local_postgres(local_settings())
    assert any("start" in args for args in calls) is expected_start
