"""Opt-in native ASK → private report → RFQ draft acceptance on a disposable DB."""
import os
import secrets
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

pytestmark = pytest.mark.skipif(
    os.getenv("AGROVERSE_PHASE3_ISOLATED") != "1", reason="Requires disposable PostgreSQL and local GGUF"
)


def test_native_research_report_and_rfq_draft(monkeypatch):
    monkeypatch.setenv("AGROVERSE_SKIP_DEMO_SEED", "1")
    from app.core.config import get_settings
    from app.main import app
    from app.services.ask_dispatch import run_next_job
    from app.trade_ai.ask.native_runtime import MODEL, runtime

    settings = get_settings()
    url = make_url(settings.DATABASE_URL)
    assert settings.APP_ENV == "test" and url.host in {"127.0.0.1", "localhost"} and url.port != 5439
    assert os.getenv("AGROVERSE_DISABLE_OLLAMA") == "1"
    assert os.getenv("AGROVERSE_NATIVE_ENABLED") == "1"
    assert not settings.ASK_ALLOW_PAID_PROVIDERS

    def register(client):
        tag = secrets.token_hex(8)
        response = client.post("/api/v1/auth/register", json={
            "email": f"phase4_{tag}@agrotest.example", "password": "SyntheticTest#2026",
            "full_name": "Synthetic Tester", "org_name": "Synthetic " + tag,
            "org_type": "buyer", "country_code": "IN",
        })
        assert response.status_code == 201, response.text
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    selection = {"selected_provider": "agroverse_native", "selected_model": MODEL,
                 "policy_mode": "local_only", "routing": {"profile": "local_only"}}
    try:
        with TestClient(app) as client:
            print("Phase 4 native workflow: register synthetic organizations", flush=True)
            owner, other = register(client), register(client)
            print("Phase 4 native workflow: enable and test native provider", flush=True)
            assert client.put("/api/v1/ai-providers/agroverse_native", headers=owner,
                              json={"enabled": True, "model": MODEL}).status_code == 200
            checked = client.post("/api/v1/ai-providers/agroverse_native/test", headers=owner)
            assert checked.status_code == 200 and checked.json()["status"] == "connected", checked.text
            upload = client.post("/api/ask/documents", headers=owner, files={
                "file": ("synthetic-rice.txt", b"Synthetic record. The rice origin is India.", "text/plain")})
            assert upload.status_code == 201, upload.text
            document = upload.json()["id"]
            print("Phase 4 native workflow: submit and dispatch document question", flush=True)
            conv = client.post("/api/ask/conversations", headers=owner, json={"title": "Synthetic rice research"})
            assert conv.status_code == 201, conv.text
            question = client.post(f"/api/ask/conversations/{conv.json()['id']}/messages", headers=owner, json={
                "content": "What is the stated origin of the rice?", "depth": "quick", "extra_params": selection,
                "attachments": [{"document_id": document, "name": "synthetic-rice.txt", "kind": "document"}],
            })
            assert question.status_code == 201, question.text
            job = question.json()["job"]["id"]
            assert run_next_job(UUID(job))
            print("Phase 4 native workflow: verify citations and export report", flush=True)
            result = client.get(f"/api/ask/jobs/{job}/results", headers=owner).json()
            assert result["job"]["status"] == "completed", result["answer_markdown"]
            assert result["job"]["provider_used"] == f"agroverse_native:{MODEL}"
            assert any(c.get("document_id") == document for c in result["document_citations"])
            events = client.get(f"/api/ask/jobs/{job}/events", headers=owner)
            assert events.status_code == 200
            assert events.headers["content-type"].startswith("text/event-stream")
            assert '"tool": "ai_synthesis"' in events.text
            assert client.get(f"/api/ask/jobs/{job}/events", headers=other).status_code == 404
            report = client.post("/api/v1/research-reports", headers=owner, json={
                "title": "Synthetic rice report", "template": "market", "commodity": "rice", "country": "India",
                "source": {"kind": "ask", "ids": [job]},
            })
            assert report.status_code == 201, report.text
            report_id = report.json()["id"]
            assert report.json()["sources"]
            assert client.get(f"/api/v1/research-reports/{report_id}", headers=other).status_code == 404
            assert client.get(f"/api/v1/research-reports/{report_id}/export?format=pdf", headers=owner).status_code == 200
            print("Phase 4 native workflow: generate and save private RFQ draft", flush=True)
            draft = client.post("/api/v1/ai-providers/rfq-draft", headers=owner, json={
                "fields": {"title": "Basmati rice", "quantity": 30, "unit": "tonnes", "destination_country": "UAE"},
                "selection": selection,
            })
            assert draft.status_code == 200, draft.text
            assert draft.json()["provider"] == f"agroverse_native:{MODEL}"
            saved = client.post("/api/v1/rfq-drafts", headers=owner, json={
                "title": "Basmati rice", "quantity": 30, "unit": "tonnes", "destination_country": "UAE",
                "description": draft.json()["description"],
            })
            assert saved.status_code == 201, saved.text
            assert client.get("/api/v1/rfq-drafts", headers=other).json() == []
            assert client.get(f"/api/ask/jobs/{job}/results", headers=other).status_code == 404
    finally:
        runtime.close()
