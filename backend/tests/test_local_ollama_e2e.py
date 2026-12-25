"""Opt-in local inference test. Run only against a disposable local database."""
import os
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import db_session_with_rls
from app.core.security import decode_jwt_token
from app.main import app
from app.models import ResearchJob
from app.services.ai_providers import catalog
from app.services.ask_store import execute_ask_job


@pytest.mark.skipif(os.getenv("AGROVERSE_RUN_LIVE_OLLAMA") != "1", reason="Local inference is opt-in")
def test_local_ollama_ask_round_trip(monkeypatch):
    monkeypatch.delenv("AGROVERSE_DISABLE_OLLAMA", raising=False)
    monkeypatch.setattr(get_settings(), "OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(get_settings(), "ASK_PUBLIC_WEB_ENABLED", False)
    models = catalog(None, uuid.uuid4(), "ollama", None)
    assert models, "No locally installed Ollama models"
    model = models[0]["id"]
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        tag = uuid.uuid4().hex
        response = client.post("/api/v1/auth/register", json={"email": tag + "@local-test.example",
            "password": "SyntheticLocal#2026", "full_name": "Synthetic Tester", "org_name": "Synthetic " + tag,
            "org_type": "buyer", "country_code": "IN"})
        assert response.status_code == 201, response.text
        login = client.post("/api/v1/auth/login", json={"email": tag + "@local-test.example",
                            "password": "SyntheticLocal#2026"})
        assert login.status_code == 200, login.text
        token = login.json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        claims = decode_jwt_token(token, expected_type="access")
        org, user = uuid.UUID(claims["org_id"]), uuid.UUID(claims["sub"])
        url = "/api/v1/ai-providers/ollama"
        assert client.put(url, headers=headers, json={"enabled": True, "model": model}).status_code == 200
        assert client.post(url + "/test", headers=headers).json()["status"] == "connected"
        upload = client.post("/api/ask/documents", headers=headers, files={
            "file": ("synthetic-trade-note.txt",
                     b"Synthetic private record: the rice order is 100 tonnes. "
                     b"One synthetic India-to-UAE basmati rice shipment is described; "
                     b"this record does not establish market-wide volumes or prices.", "text/plain"),
        })
        assert upload.status_code == 201, upload.text
        attachment = {"document_id": upload.json()["id"], "name": "synthetic-trade-note.txt", "kind": "document"}
        conv = client.post("/api/ask/conversations", headers=headers, json={"title": "Synthetic rice"}).json()["id"]
        selection = {"selected_provider": "ollama", "selected_model": model, "policy_mode": "local_only"}

        def run_message(conversation, payload):
            payload["attachments"] = [attachment]
            payload["budget"] = {"max_llm_tokens": 128, "max_time_seconds": 240, "max_records": 1}
            message = client.post("/api/ask/conversations/" + conversation + "/messages", headers=headers, json=payload)
            assert message.status_code == 201, message.text
            jid = uuid.UUID(message.json()["job"]["id"])
            with db_session_with_rls(user_id=user, org_id=org, role=claims["role"]) as db:
                execute_ask_job(db, job=db.get(ResearchJob, jid), org_id=org, user_id=user, role=claims["role"])
            job = client.get("/api/ask/jobs/" + str(jid), headers=headers).json()
            assert job["provider_used"] == "ollama:" + model, job.get("result_summary")
            assert job["status"] in {"completed", "partial"}, job

        run_message(conv, {"content": "According to the attached synthetic record, what is the order quantity?",
                           "extra_params": selection})
        run_message(conv, {"content": "What order quantity does the attached record state?", "extra_params": selection})
        market_conv = client.post("/api/ask/conversations", headers=headers,
                                  json={"title": "Synthetic India–UAE trade", "default_mode": "research"}).json()["id"]
        run_message(market_conv, {"content": "Summarize the attached synthetic India–UAE rice trade note and its limitations.",
                                 "mode": "research", "depth": "quick", "max_records": 1,
                                 "extra_params": {**selection, "market_workspace": True}})
