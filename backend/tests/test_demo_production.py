import os
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api.v1 import auth as auth_api
from app.core import security as core_security
from app.main import app
from app.services import seed


def test_demo_seed_is_noop_in_production(monkeypatch) -> None:
    monkeypatch.setattr(seed, "get_settings", lambda: SimpleNamespace(APP_ENV="production"))

    result = seed.seed_demo_data(object())

    assert result == {"status": 0, "seeded_orgs": 0}


def test_production_rejects_demo_login_and_reserved_registration(monkeypatch) -> None:
    prod_settings = SimpleNamespace(APP_ENV="production", TURNSTILE_ENFORCE=False)
    monkeypatch.setattr(auth_api, "get_settings", lambda: prod_settings)
    monkeypatch.setattr(core_security, "get_settings", lambda: prod_settings)
    monkeypatch.setattr(auth_api, "check_turnstile_if_applicable", lambda request, token: None)
    app.state.security_runtime.rate_limiter.reset()

    with TestClient(app) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "admin.demo@agroverse.example",
                "password": os.environ["DEMO_SEED_PASSWORD"],
            },
        )
        register = client.post(
            "/api/v1/auth/register",
            json={
                "email": "new.user@agroverse.example",
                "password": "StrongPassword#2026",
                "full_name": "Reserved Demo User",
                "org_name": "Reserved Demo Org",
                "org_type": "buyer",
                "country_code": "IN",
            },
        )

    assert login.status_code == 401
    assert register.status_code == 400
