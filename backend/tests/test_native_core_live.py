"""Opt-in integration test. Run only against a disposable local PostgreSQL DB."""
import json
import os
import secrets
import sys
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url


@pytest.mark.skipif(os.getenv("AGROVERSE_PHASE3_ISOLATED") != "1", reason="Requires disposable local DB and GGUF")
def test_native_authenticated_ask_and_isolation():
    from app.core.config import get_settings
    from app.main import app
    from app.services.ask_dispatch import run_next_job
    from app.trade_ai.ask.native_runtime import MODEL, runtime

    url = make_url(get_settings().DATABASE_URL)
    assert get_settings().APP_ENV == "test" and url.host in {"127.0.0.1", "localhost"}
    assert url.port != 5439 and os.getenv("AGROVERSE_NATIVE_ENABLED") == "1"
    attempts = []
    audit_active = [True]

    def audit(event, args):
        if audit_active[0] and event == "socket.connect" and isinstance(args[1], tuple) and args[1][1] == 11434:
            attempts.append(True)
            raise OSError("Ollama is disabled for this test")

    sys.addaudithook(audit)

    def register(client):
        tag = secrets.token_hex(6)
        response = client.post("/api/v1/auth/register", json={
            "email": f"phase3_{tag}@agrotest.example", "password": "SyntheticTest#2026",
            "full_name": "Synthetic Tester", "org_name": f"Synthetic {tag}",
            "org_type": "buyer", "country_code": "IN"})
        assert response.status_code == 201
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    try:
        with TestClient(app) as client:
            owner, other = register(client), register(client)
            path = "/api/v1/ai-providers/agroverse_native"
            saved = client.put(path, headers=owner, json={"enabled": True, "model": MODEL})
            assert saved.status_code == 200
            checked = client.post(path + "/test", headers=owner)
            assert checked.status_code == 200 and checked.json()["status"] == "connected"
            assert client.get("/api/v1/ai-providers", headers=other).json()["providers"][-1]["enabled"] is False
            conversation = client.post("/api/ask/conversations", headers=owner, json={"title": "Synthetic RFQ"})
            assert conversation.status_code == 201
            conv = conversation.json()["id"]
            uploaded = client.post("/api/ask/documents", headers=owner, files={
                "file": ("synthetic-rice.txt", b"Synthetic record. The rice origin is India. "
                         b"The rice color is ivory.", "text/plain")})
            assert uploaded.status_code == 201, uploaded.text
            document_id = uploaded.json()["id"]
            response = client.post(f"/api/ask/conversations/{conv}/messages", headers=owner, json={
                "content": "What is the stated origin of the rice?",
                "attachments": [{"document_id": document_id, "name": "synthetic-rice.txt", "kind": "document"}],
                "depth": "quick", "extra_params": {"selected_provider": "agroverse_native",
                    "selected_model": MODEL, "policy_mode": "local_only"}})
            assert response.status_code == 201
            job = response.json()["job"]["id"]
            assert run_next_job(UUID(job))
            result = client.get(f"/api/ask/jobs/{job}/results", headers=owner)
            assert result.status_code == 200
            assert result.json()["job"]["provider_used"] == f"agroverse_native:{MODEL}", result.json()["answer_markdown"]
            assert result.json()["job"]["status"] == "completed"
            assert client.get(f"/api/ask/jobs/{job}/results", headers=other).status_code == 404
            assert client.get(f"/api/ask/conversations/{conv}/messages", headers=other).status_code == 404
            calculation = client.post(f"/api/ask/conversations/{conv}/messages", headers=owner, json={
                "content": "Requested cargo: 30 tonnes. Allocated cargo: 20 tonnes. Remaining cargo?",
                "depth": "quick", "extra_params": {"selected_provider": "agroverse_native",
                    "selected_model": MODEL, "policy_mode": "local_only"}})
            assert calculation.status_code == 201
            calculation_job = calculation.json()["job"]["id"]
            assert run_next_job(UUID(calculation_job))
            calculated = client.get(f"/api/ask/jobs/{calculation_job}/results", headers=owner).json()
            assert calculated["job"]["provider_used"] == "deterministic:trade_math"
            assert calculated["answer_markdown"] == "10 tonnes"
            messages = client.get(f"/api/ask/conversations/{conv}/messages", headers=owner).json()
            assert any(m["content"] == "10 tonnes" and m["provider_used"] == "deterministic:trade_math" for m in messages)
            assert client.get(f"/api/ask/documents/{document_id}/chunks", headers=other).status_code == 404
            document_question = client.post(f"/api/ask/conversations/{conv}/messages", headers=owner, json={
                "content": "What is the stated color of the rice?", "depth": "quick",
                "attachments": [{"document_id": document_id, "name": "synthetic-rice.txt", "kind": "document"}],
                "extra_params": {"selected_provider": "agroverse_native", "selected_model": MODEL,
                                 "policy_mode": "local_only"}})
            assert document_question.status_code == 201, document_question.text
            document_job = document_question.json()["job"]["id"]
            assert run_next_job(UUID(document_job))
            document_result = client.get(f"/api/ask/jobs/{document_job}/results", headers=owner).json()
            assert document_result["job"]["status"] == "completed", document_result["answer_markdown"]
            assert document_result["job"]["provider_used"] == f"agroverse_native:{MODEL}"
            assert any(c.get("document_id") == document_id for c in document_result["document_citations"])
            deltas = []
            structured, _ = runtime.generate(MODEL, [{"role": "user", "content": "Return status ok."}],
                max_tokens=32, on_delta=deltas.append, schema={"type": "object", "properties": {
                    "status": {"type": "string", "enum": ["ok"]}}, "required": ["status"],
                    "additionalProperties": False})
            assert json.loads(structured) == {"status": "ok"} and deltas == [structured]
            assert not attempts
    finally:
        audit_active[0] = False
        runtime.close()
