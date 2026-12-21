"""Exercise real public search through ASK on a disposable local database only."""
import json
import time
import uuid
from urllib.parse import urlparse

from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import db_session_with_rls
from app.core.security import decode_jwt_token
from app.main import app
from app.models import ResearchJob
from app.models.ask import ResearchTask
from app.services.ask_store import execute_ask_job


def main():
    settings = get_settings()
    urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)]
    if (settings.APP_ENV != "test" or settings.ASK_ALLOW_PAID_PROVIDERS
            or any(u.host not in {"localhost", "127.0.0.1", "::1"}
                   or not (u.database or "").startswith("agro_qa_") for u in urls)):
        raise RuntimeError("Run only with run_isolated_qa.py and paid providers disabled.")
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        def account():
            tag = uuid.uuid4().hex
            email, password = tag + "@local-test.example", "SyntheticLocal#2026"
            response = client.post("/api/v1/auth/register", json={"email": email, "password": password,
                "full_name": "Synthetic Tester", "org_name": "Synthetic " + tag,
                "org_type": "buyer", "country_code": "IN"})
            response.raise_for_status()
            response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
            response.raise_for_status()
            token = response.json()["access_token"]
            return {"Authorization": "Bearer " + token}, decode_jwt_token(token, expected_type="access")

        headers, claims = account()
        other, _ = account()
        for question in ("Find 3 UAE buyers for Indian basmati rice.",
                         "Find 3 turmeric suppliers in India.",
                         "Summarize available India–UAE rice trade evidence."):
            start = time.monotonic()
            response = client.post("/api/ask/conversations", headers=headers, json={"title": "Synthetic search audit"})
            response.raise_for_status()
            conversation = response.json()["id"]
            response = client.post(f"/api/ask/conversations/{conversation}/messages", headers=headers,
                json={"content": question, "mode": "research", "depth": "quick", "max_records": 3,
                      "budget": {"max_records": 3, "max_time_seconds": 90, "max_fetch_urls": 2, "max_llm_tokens": 128},
                      "extra_params": {"policy_mode": "local_only"}})
            response.raise_for_status()
            job_id = uuid.UUID(response.json()["job"]["id"])
            assert client.get(f"/api/ask/jobs/{job_id}", headers=other).status_code in {403, 404}
            with db_session_with_rls(user_id=uuid.UUID(claims["sub"]), org_id=uuid.UUID(claims["org_id"]),
                                     role=claims["role"]) as db:
                execute_ask_job(db, job=db.get(ResearchJob, job_id), org_id=uuid.UUID(claims["org_id"]),
                                user_id=uuid.UUID(claims["sub"]), role=claims["role"])
                task = db.query(ResearchTask).filter_by(job_id=job_id, role_name="orchestrator").first()
                company_count = (task.output_json or {}).get("company_count", 0) if task else 0
            response = client.get(f"/api/ask/jobs/{job_id}", headers=headers)
            response.raise_for_status()
            job = response.json()
            summary = job.get("result_summary") or {}
            results = summary.get("search_results") or []
            print(json.dumps({"question": question, "status": job["status"], "provider": job.get("provider_used"),
                "seconds": round(time.monotonic() - start, 2), "search_results": len(results),
                "domains": sorted({urlparse(r.get("url", "")).hostname for r in results if r.get("url")}),
                "discovered_companies": company_count,
                "fetches": [{"ok": f.get("ok"), "error": f.get("error")} for f in summary.get("fetch_results") or []],
                "error": job.get("error_message"), "cross_org_denied": True}, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
