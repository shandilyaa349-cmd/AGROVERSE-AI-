"""Measure durable claim and lease recovery on a fresh isolated QA database."""
import json
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))

from app.core.config import get_settings
from app.core.database import AdminSessionLocal, set_rls_context
from app.main import app
from app.models import AskConversation, ResearchJob
from app.services.ask_dispatch import claim_next_job
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

settings = get_settings()
urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)]
if settings.APP_ENV != "test" or any(
    url.host not in {"localhost", "127.0.0.1", "::1"} or not url.database.startswith("agro_qa_")
    for url in urls
):
    raise RuntimeError("A disposable loopback QA database is required")

with TestClient(app) as client:
    response = client.post("/api/v1/auth/register", json={
        "email": f"queue-{uuid.uuid4().hex[:10]}@example.com", "password": uuid.uuid4().hex,
        "full_name": "Queue Tester", "org_name": "Synthetic Queue", "org_type": "buyer", "country_code": "IN",
    })
    response.raise_for_status()
    token = response.json()["access_token"]
    conv_response = client.post("/api/ask/conversations", json={"title": "Queue test"},
                                headers={"Authorization": f"Bearer {token}"})
    conv_response.raise_for_status()
    conversation_id = uuid.UUID(conv_response.json()["id"])
    with AdminSessionLocal() as db:
        set_rls_context(db, role="system", bypass=True)
        conv = db.get(AskConversation, conversation_id)
        for _ in range(12):
            db.add(ResearchJob(organization_id=conv.organization_id, requested_by_user_id=conv.user_id,
                               conversation_id=conv.id, job_type="ask_auto", status="queued",
                               query_params={"dispatch_mode": "worker_cron"}))
        db.commit()

    claims = []
    lock = threading.Lock()
    def claim_worker(_):
        for _attempt in range(100):
            with lock:
                if len(claims) >= 12:
                    return
            start = time.perf_counter()
            claim = claim_next_job()
            elapsed_ms = (time.perf_counter() - start) * 1000
            if claim:
                with lock:
                    claims.append((claim, elapsed_ms))
            else:
                # Other workers may temporarily hold the remaining rows.
                time.sleep(.02)
        raise RuntimeError("Claim retry budget exhausted")

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(claim_worker, range(2)))
    elapsed = time.perf_counter() - start
    ids = [claim[0][0] for claim in claims if claim[0]]
    assert len(ids) == len(set(ids)) == 12
    with AdminSessionLocal() as db:
        set_rls_context(db, role="system", bypass=True)
        job = db.get(ResearchJob, ids[0])
        old_token = job.lease_token
        job.lease_expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    recovered = claim_next_job()
    assert recovered and recovered[0] == ids[0] and recovered[4] != old_token
    times = sorted(ms for _, ms in claims)
    result = {"jobs": 12, "claim_workers": 2, "elapsed_seconds": round(elapsed, 3),
              "claim_p50_ms": round(times[5], 2), "claim_p95_ms": round(times[-1], 2),
              "expired_lease_recovered": True, "provider_execution_measured": False}
    out = root / "artifacts/performance/scheduler.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
