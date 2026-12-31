"""P0/P1 hardening regression tests covering SEC-01, DATA-01, JOB-01/02, DEM-01, and INT-01."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.core.database import SessionLocal, set_rls_context
from app.models.company_intel import IntelDemandSignal, IntelProviderRun, IntelResearchJob
from app.services.company_intel.agents import (
    _load_authorized_active_signals,
    _match_demand_for_candidate,
    default_trade_period,
    run_autonomous_pipeline,
)
from app.services.company_intel.base import CompanyCandidate, EvidenceRef, ProviderQueryResult
from app.services.company_intel.entity_matching import deduplicate_and_match
from app.services.company_intel.registry import IntelProviderRegistry
from app.services.company_intel.research_queue import DurableResearchJobQueue
from app.services.company_intel.store import record_provider_runs, upsert_candidates
from app.services.company_intel.verification import evaluate_verification_dimensions, validate_email_address


def test_entity_matching_never_merges_when_country_missing() -> None:
    a = CompanyCandidate(name="Global Agro Traders Ltd", country="IN", verification_state="unverified")
    b = CompanyCandidate(name="Global Agro Traders Ltd", country=None, verification_state="unverified")
    c = CompanyCandidate(name="Global Agro Traders Ltd", country="AE", verification_state="unverified")
    merged, log = deduplicate_and_match([a, b, c])
    assert len(merged) == 3
    assert log == []


def test_entity_matching_still_merges_same_country_or_exact_lei() -> None:
    a = CompanyCandidate(name="Apex Produce Ltd", country="GB", verification_state="unverified")
    b = CompanyCandidate(name="Apex Produce Limited", country="GB", verification_state="unverified")
    merged, log = deduplicate_and_match([a, b])
    assert len(merged) == 1
    assert len(log) == 1

    lei = "5493001KJTIIGC8Y1R12"
    x = CompanyCandidate(name="Cross Border Co", country="US", lei=lei, verification_state="verified")
    y = CompanyCandidate(name="Cross Border Holdings", country=None, lei=lei, verification_state="verified")
    merged_id, log_id = deduplicate_and_match([x, y])
    assert len(merged_id) == 1
    assert log_id[0]["reason"].startswith("exact_identifier:lei:")


def test_query_hint_never_verifies_product_relevance() -> None:
    cand = CompanyCandidate(
        name="Generic Holding Corp",
        country="US",
        lei="54930000000000000001",
        verification_state="verified",
        commodities=[],
        evidence=[
            EvidenceRef(
                source_id="gleif",
                source_name="GLEIF",
                url="https://api.gleif.org/example",
                retrieved_at=datetime.now(UTC).isoformat(),
                snippet="Legal entity registered in Delaware.",
            )
        ],
    )
    ver = evaluate_verification_dimensions(cand, target_products=["banana"])
    assert ver["dimensions"]["product_relevance"] == "unverified"
    assert ver["classification"] == "partially_verified"


def test_email_validation_never_confirms_deliverability() -> None:
    res = validate_email_address("buyer@example.com", check_dns=False)
    assert res["syntax_valid"] is True
    assert res["deliverability_confirmed"] is False
    bad = validate_email_address("not-an-email", check_dns=False)
    assert bad["syntax_valid"] is False
    assert bad["deliverability_confirmed"] is False


def test_unknown_provider_id_reported_explicitly() -> None:
    reg = IntelProviderRegistry(providers=[])
    results = reg.search_with_fallback("banana", provider_ids=["nonexistent_provider"])
    assert len(results) == 1
    assert results[0].provider_id == "nonexistent_provider"
    assert results[0].status == "unavailable"
    assert "Unknown provider_id" in results[0].message


def test_default_trade_period_not_hardcoded_2023() -> None:
    period = default_trade_period()
    assert period.isdigit() and len(period) == 4
    assert int(period) >= datetime.now(UTC).year - 1


def test_store_upsert_does_not_pollute_commodities_with_query_hint() -> None:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        unique_name = f"NoHint Agro {uuid.uuid4().hex[:8]} LLC"
        cand = CompanyCandidate(
            name=unique_name,
            country="AE",
            verification_state="unverified",
            commodities=[],
        )
        saved = upsert_candidates(db, [cand], commodities=["banana"], role_hint="buyer")
        assert len(saved) == 1
        assert saved[0].commodities == []
        # Cleanup
        db.delete(saved[0])
        db.commit()
    finally:
        db.close()


def test_sec01_provider_runs_and_demand_signals_tenant_isolation() -> None:
    org_a = f"org-a-{uuid.uuid4().hex[:6]}"
    org_b = f"org-b-{uuid.uuid4().hex[:6]}"
    db = SessionLocal()
    created_run_ids = []
    created_sig_ids = []
    try:
        # Insert provider runs for org A, org B, and quarantined NULL org
        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        record_provider_runs(
            db,
            [ProviderQueryResult("gleif", "verified", message="ok")],
            operation="discover",
            query_text="secret-query-a",
            org_id=org_a,
        )
        quarantined_run = IntelProviderRun(
            org_id=None,
            provider_id="gleif",
            operation="discover",
            query_text="legacy-quarantined",
            status="verified",
        )
        db.add(quarantined_run)
        db.commit()
        created_run_ids = [
            r.id
            for r in db.query(IntelProviderRun)
            .filter(IntelProviderRun.query_text.in_(["secret-query-a", "legacy-quarantined"]))
            .all()
        ]

        # Under org B RLS, org A and quarantined NULL rows must not be visible
        set_rls_context(db, user_id="u-b", org_id=org_b, role="member", bypass=False)
        visible_to_b = db.query(IntelProviderRun).filter(IntelProviderRun.id.in_(created_run_ids)).all()
        assert visible_to_b == []

        # Insert private demand signal for org A + public signal + expired public signal + quarantined signal
        now = datetime.now(UTC)
        sig_a = IntelDemandSignal(
            org_id=org_a,
            visibility="private",
            source_type="internal_rfq",
            source_name="Internal RFQ",
            title="Private Banana RFQ Org A",
            product="banana",
            destination_country="AE",
            source_url=f"/rfqs/{uuid.uuid4()}",
            verification_state="verified",
            retrieved_at=now,
        )
        sig_pub = IntelDemandSignal(
            org_id=None,
            visibility="public",
            source_type="public_procurement",
            source_name="UK Contracts Finder",
            title="Public Banana Tender",
            product="banana",
            destination_country="GB",
            deadline=(now + timedelta(days=10)).isoformat(),
            source_url=f"https://example.invalid/tender/{uuid.uuid4()}",
            verification_state="verified",
            retrieved_at=now,
        )
        sig_expired = IntelDemandSignal(
            org_id=None,
            visibility="public",
            source_type="public_procurement",
            source_name="UK Contracts Finder",
            title="Expired Banana Tender",
            product="banana",
            destination_country="GB",
            deadline=(now - timedelta(days=5)).isoformat(),
            source_url=f"https://example.invalid/expired/{uuid.uuid4()}",
            verification_state="verified",
            retrieved_at=now,
        )
        sig_q = IntelDemandSignal(
            org_id=None,
            visibility="quarantined",
            source_type="internal_rfq",
            source_name="Legacy RFQ",
            title="Quarantined Banana RFQ",
            product="banana",
            destination_country="AE",
            source_url=f"/rfqs/legacy-{uuid.uuid4()}",
            verification_state="verified",
            retrieved_at=now,
        )
        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        db.add_all([sig_a, sig_pub, sig_expired, sig_q])
        db.commit()
        created_sig_ids = [sig_a.id, sig_pub.id, sig_expired.id, sig_q.id]

        # Org B active signal load sees public only (not org A private, not expired, not quarantined)
        set_rls_context(db, user_id="u-b", org_id=org_b, role="member", bypass=False)
        b_sigs, b_status = _load_authorized_active_signals(db, org_id=org_b, product="banana")
        assert b_status == "completed"
        b_ids = {s["id"] for s in b_sigs}
        assert str(sig_pub.id) in b_ids
        assert str(sig_a.id) not in b_ids
        assert str(sig_expired.id) not in b_ids
        assert str(sig_q.id) not in b_ids

        # Org A sees its own private + public
        set_rls_context(db, user_id="u-a", org_id=org_a, role="member", bypass=False)
        a_sigs, _ = _load_authorized_active_signals(db, org_id=org_a, product="banana")
        a_ids = {s["id"] for s in a_sigs}
        assert str(sig_a.id) in a_ids
        assert str(sig_pub.id) in a_ids
        assert str(sig_expired.id) not in a_ids
        assert str(sig_q.id) not in a_ids

        # Demand matching links matching buyer/product+country
        cand = CompanyCandidate(
            name="Dubai Fresh Fruits LLC",
            country="AE",
            verification_state="verified",
            commodities=["banana"],
            evidence=[
                EvidenceRef(
                    source_id="public_website",
                    source_name="Website",
                    url="https://example.invalid",
                    retrieved_at=now.isoformat(),
                    snippet="Imports fresh banana into UAE.",
                )
            ],
        )
        matches = _match_demand_for_candidate(cand, a_sigs, requested_product="banana")
        assert any(m["signal_id"] == str(sig_a.id) for m in matches)
    finally:
        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        if created_run_ids:
            db.query(IntelProviderRun).filter(IntelProviderRun.id.in_(created_run_ids)).delete(synchronize_session=False)
        if created_sig_ids:
            db.query(IntelDemandSignal).filter(IntelDemandSignal.id.in_(created_sig_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_job01_durable_queue_idempotency_cancel_retry_and_lease_recovery(monkeypatch) -> None:
    org_a = f"org-job-a-{uuid.uuid4().hex[:6]}"
    org_b = f"org-job-b-{uuid.uuid4().hex[:6]}"
    queue = DurableResearchJobQueue(lease_seconds=1)
    db = SessionLocal()
    created_ids = []
    try:
        # 1. Enqueue with idempotency key (run_sync=False without thread pickup wait via direct row check)
        idem = f"idem-{uuid.uuid4().hex[:8]}"
        set_rls_context(db, user_id="u-a", org_id=org_a, role="member", bypass=False)
        # Insert directly as queued to avoid async thread race during deterministic assertions
        row = IntelResearchJob(
            org_id=org_a,
            user_id="u-a",
            query="banana importers",
            country="AE",
            product="banana",
            status="queued",
            idempotency_key=idem,
            result_json={"requested_commodities": ["banana"]},
            ai_summary_json={},
            provider_ids_json=["nonexistent_test_provider"],
            use_ollama_summary=False,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        created_ids.append(row.id)

        # Idempotent enqueue returns same job ID
        dup = queue.enqueue(
            org_id=org_a,
            user_id="u-a",
            query="banana importers",
            idempotency_key=idem,
            run_sync=False,
            db=db,
        )
        assert dup.job_id == str(row.id)

        # Cross-tenant isolation
        assert queue.get_for_org(str(row.id), org_b, db=db) is None
        assert queue.cancel_for_org(str(row.id), org_b, db=db) is None

        # Cancel queued job -> cancelled
        cancelled = queue.cancel_for_org(str(row.id), org_a, db=db)
        assert cancelled is not None and cancelled.status == "cancelled"

        # Retry cancelled job -> queued
        retried = queue.retry_for_org(str(row.id), org_a, db=db)
        assert retried is not None and retried.status == "queued"

        # Simulate expired lease recovery
        row.status = "running"
        row.attempts = 1
        row.max_attempts = 3
        row.worker_id = "crashed-worker"
        row.lease_expires_at = datetime.now(UTC) - timedelta(seconds=30)
        db.commit()

        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        reclaimed = queue.reclaim_expired_leases(db)
        assert reclaimed >= 1
        db.refresh(row)
        assert row.status == "queued"
        assert row.worker_id is None

        # Verify shared pipeline call with monkeypatched registry output
        monkeypatch.setattr(
            "app.services.company_intel.research_queue.run_autonomous_pipeline",
            lambda **kwargs: {
                "requested_commodities": ["banana"],
                "records": [],
                "provider_results": [{"provider_id": "gleif", "status": "verified", "candidate_count": 0}],
                "agent_trace": [{"agent": "CompanyDiscoveryAgent", "status": "completed"}],
                "ai_summary": {"status": "skipped", "provider": "disabled"},
            },
        )
        finished = queue.execute_job_by_id(str(row.id), org_id=org_a, worker_id="test-worker", db=db)
        assert finished is not None
        assert finished.status == "completed"
        assert finished.completed_at is not None
    finally:
        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        if created_ids:
            db.query(IntelResearchJob).filter(IntelResearchJob.id.in_(created_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_pipeline_does_not_mutate_candidate_commodities_with_query_hint(monkeypatch) -> None:
    cand = CompanyCandidate(
        name="Unrelated Steel Corp",
        country="US",
        lei="54930000000000000099",
        verification_state="verified",
        commodities=[],
    )

    class _FakeReg:
        def search_with_fallback(self, *args, **kwargs):
            return [ProviderQueryResult("gleif", "verified", candidates=[cand])]

        def get(self, pid):
            return None

    monkeypatch.setattr("app.services.company_intel.agents.get_intel_provider_registry", lambda: _FakeReg())
    out = run_autonomous_pipeline(query="steel", country="US", product="banana", use_ollama=False)
    assert out["requested_commodities"] == ["banana"]
    assert len(out["records"]) == 1
    rec = out["records"][0]
    assert rec["company"]["commodities"] == []
    assert rec["requested_commodities"] == ["banana"]
    assert rec["verification"]["dimensions"]["product_relevance"] == "unverified"


def test_demand_matching_never_uses_requested_product_hint_alone() -> None:
    cand = CompanyCandidate(
        name="Unrelated Steel Corp",
        country="US",
        verification_state="verified",
        commodities=[],
        evidence=[],
    )
    active_signals = [
        {
            "id": str(uuid.uuid4()),
            "source_name": "Public Tender",
            "source_url": "https://example.invalid/us-banana",
            "buyer_name": "Some Grocery Chain",
            "title": "US Fresh Banana Import Tender",
            "product": "banana",
            "destination_country": "US",
            "deadline": (datetime.now(UTC) + timedelta(days=10)).isoformat(),
        }
    ]
    matches = _match_demand_for_candidate(cand, active_signals, requested_product="banana")
    assert matches == []


def test_sec01_rls_blocks_tenant_writing_public_demand_signal() -> None:
    import pytest
    from sqlalchemy.exc import ProgrammingError

    org_b = f"org-b-rls-{uuid.uuid4().hex[:6]}"
    now = datetime.now(UTC)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id="u-b", org_id=org_b, role="member", bypass=False)
        bad_public = IntelDemandSignal(
            org_id=None,
            visibility="public",
            source_type="public_procurement",
            source_name="Spoofed Tender",
            title="Tenant attempted public insert",
            product="banana",
            source_url=f"https://example.invalid/spoof-{uuid.uuid4()}",
            verification_state="verified",
            retrieved_at=now,
        )
        db.add(bad_public)
        with pytest.raises(ProgrammingError):
            db.flush()
        db.rollback()
    finally:
        db.close()

    # Also verify tenant cannot flip an existing private signal to visibility='public'
    db = SessionLocal()
    sig_id = None
    try:
        set_rls_context(db, user_id="u-b", org_id=org_b, role="member", bypass=False)
        priv = IntelDemandSignal(
            org_id=org_b,
            visibility="private",
            source_type="internal_rfq",
            source_name="Internal RFQ",
            title="Org B private RFQ",
            product="mango",
            source_url=f"/rfqs/{uuid.uuid4()}",
            verification_state="verified",
            retrieved_at=now,
        )
        db.add(priv)
        db.commit()
        sig_id = priv.id

        priv.visibility = "public"
        with pytest.raises(ProgrammingError):
            db.flush()
        db.rollback()
    finally:
        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        if sig_id is not None:
            db.query(IntelDemandSignal).filter(IntelDemandSignal.id == sig_id).delete(synchronize_session=False)
            db.commit()
        db.close()


def test_job01_error_provider_status_not_marked_completed(monkeypatch) -> None:
    org_a = f"org-err-{uuid.uuid4().hex[:6]}"
    queue = DurableResearchJobQueue(lease_seconds=30)
    db = SessionLocal()
    created_id = None
    try:
        set_rls_context(db, user_id="u-a", org_id=org_a, role="member", bypass=False)
        row = IntelResearchJob(
            org_id=org_a,
            user_id="u-a",
            query="banana",
            status="queued",
            result_json={},
            ai_summary_json={},
            provider_ids_json=["fake_err"],
            use_ollama_summary=False,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        created_id = row.id

        monkeypatch.setattr(
            "app.services.company_intel.research_queue.run_autonomous_pipeline",
            lambda **kwargs: {
                "requested_commodities": [],
                "records": [],
                "provider_results": [{"provider_id": "fake_err", "status": "error", "candidate_count": 0}],
                "agent_trace": [],
                "ai_summary": {"status": "skipped", "provider": "disabled"},
            },
        )
        finished = queue.execute_job_by_id(str(row.id), org_id=org_a, worker_id="test-worker", db=db)
        assert finished is not None
        assert finished.status == "failed"
        assert finished.error_code == "all_providers_unavailable"
    finally:
        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        if created_id is not None:
            db.query(IntelResearchJob).filter(IntelResearchJob.id == created_id).delete(synchronize_session=False)
            db.commit()
        db.close()


def test_api_save_to_crm_idempotent_and_demand_expiry_isolation() -> None:
    from fastapi.testclient import TestClient

    from app.main import app
    from app.models.company_intel import IntelCompany
    from app.models.outreach import OutreachProspect

    def _register(client: TestClient, prefix: str) -> dict:
        suffix = uuid.uuid4().hex[:8]
        r = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"{prefix}.{suffix}@synthetic.example",
                "password": "StrongPass#2026!",
                "full_name": f"Hardening {prefix} {suffix}",
                "org_name": f"Hardening Org {prefix} {suffix}",
                "org_type": "buyer",
                "country_code": "AE",
            },
        )
        assert r.status_code == 201, r.text
        return r.json()

    db = SessionLocal()
    company_id = None
    run_id = None
    sig_ids: list[uuid.UUID] = []
    prospect_ids: list[uuid.UUID] = []
    try:
        with TestClient(app) as client:
            org_a = _register(client, "p0a")
            org_b = _register(client, "p0b")
            hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
            hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}

            now = datetime.now(UTC)
            set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
            comp = IntelCompany(
                name=f"Idem Test Agro {uuid.uuid4().hex[:6]} LLC",
                normalized_name=f"idem test agro {uuid.uuid4().hex[:6]} llc",
                country="AE",
                role_hint="buyer",
                source_type="external",
                verification_state="verified",
                public_emails=[],
                public_phones=[],
                commodities=["banana"],
                identifiers={},
                raw_summary={},
            )
            db.add(comp)
            run_a = IntelProviderRun(
                org_id=str(org_a["org"]["id"]),
                provider_id="gleif",
                operation="discover",
                query_text="org-a-private-search-token",
                status="verified",
            )
            db.add(run_a)
            sig_exp = IntelDemandSignal(
                org_id=None,
                visibility="public",
                source_type="public_procurement",
                source_name="UK Contracts Finder",
                title="Expired Public Tender",
                product="banana",
                destination_country="GB",
                deadline=(now - timedelta(days=3)).isoformat(),
                source_url=f"https://example.invalid/api-exp-{uuid.uuid4()}",
                verification_state="verified",
                retrieved_at=now,
            )
            sig_priv_a = IntelDemandSignal(
                org_id=str(org_a["org"]["id"]),
                visibility="private",
                source_type="internal_rfq",
                source_name="Internal RFQ",
                title="Org A Private Demand",
                product="banana",
                destination_country="AE",
                source_url=f"/rfqs/priv-{uuid.uuid4()}",
                verification_state="verified",
                retrieved_at=now,
            )
            db.add_all([sig_exp, sig_priv_a])
            db.commit()
            company_id = comp.id
            run_id = run_a.id
            sig_ids = [sig_exp.id, sig_priv_a.id]

            # 1. Idempotent save-to-crm for Org A
            r1 = client.post(f"/api/v1/company-intelligence/companies/{company_id}/save-to-crm", headers=hdr_a)
            assert r1.status_code == 201, r1.text
            d1 = r1.json()
            assert d1["created"] is True

            r2 = client.post(f"/api/v1/company-intelligence/companies/{company_id}/save-to-crm", headers=hdr_a)
            assert r2.status_code == 201, r2.text
            d2 = r2.json()
            assert d2["created"] is False
            assert d2["prospect_id"] == d1["prospect_id"]
            prospect_ids.append(uuid.UUID(d1["prospect_id"]))

            # 2. Org B gets a separate prospect record
            rb = client.post(f"/api/v1/company-intelligence/companies/{company_id}/save-to-crm", headers=hdr_b)
            assert rb.status_code == 201, rb.text
            db_json = rb.json()
            assert db_json["created"] is True
            assert db_json["prospect_id"] != d1["prospect_id"]
            prospect_ids.append(uuid.UUID(db_json["prospect_id"]))

            # 3. GET /provider-runs cross-tenant isolation
            pr_b = client.get("/api/v1/company-intelligence/provider-runs", headers=hdr_b)
            assert pr_b.status_code == 200, pr_b.text
            assert all(r["query_text"] != "org-a-private-search-token" for r in pr_b.json()["runs"])

            # 4. GET /demand?active_only=true excludes expired public & Org A private from Org B
            dem_b = client.get("/api/v1/company-intelligence/demand?active_only=true&product=banana", headers=hdr_b)
            assert dem_b.status_code == 200, dem_b.text
            dem_b_ids = {s["id"] for s in dem_b.json()["signals"]}
            assert str(sig_exp.id) not in dem_b_ids
            assert str(sig_priv_a.id) not in dem_b_ids
    finally:
        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        if prospect_ids:
            db.query(OutreachProspect).filter(OutreachProspect.id.in_(prospect_ids)).delete(synchronize_session=False)
        if company_id is not None:
            db.query(IntelCompany).filter(IntelCompany.id == company_id).delete(synchronize_session=False)
        if run_id is not None:
            db.query(IntelProviderRun).filter(IntelProviderRun.id == run_id).delete(synchronize_session=False)
        if sig_ids:
            db.query(IntelDemandSignal).filter(IntelDemandSignal.id.in_(sig_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_macro_trade_stats_do_not_set_company_trade_evidence(monkeypatch) -> None:
    now_iso = datetime.now(UTC).isoformat()
    registry_only = CompanyCandidate(
        name="Macro Context Corp",
        country="AE",
        lei="54930000000000000101",
        verification_state="verified",
        commodities=[],
        evidence=[
            EvidenceRef(
                source_id="gleif",
                source_name="GLEIF",
                url="https://api.gleif.org/macro-test",
                retrieved_at=now_iso,
                snippet="Legal entity registered in UAE.",
            )
        ],
    )
    with_customs = CompanyCandidate(
        name="Verified Shipment Importer LLC",
        country="AE",
        lei="54930000000000000102",
        verification_state="verified",
        commodities=["banana"],
        evidence=[
            EvidenceRef(
                source_id="customs",
                source_name="Customs Record",
                url="https://example.invalid/customs/102",
                retrieved_at=now_iso,
                snippet="Imported 40 MT fresh banana (HS 0803).",
                state="verified",
            )
        ],
    )

    class _FakeComtrade:
        def get_trade_stats(self, **kwargs):
            return ProviderQueryResult(
                "un_comtrade",
                "preview",
                trade_rows=[{"reporter": "AE", "partner": "IN", "hs_code": "0803", "primary_value_usd": 1200000}],
                message="Macro country+HS preview row",
            )

    class _FakeReg:
        def search_with_fallback(self, *args, **kwargs):
            return [ProviderQueryResult("gleif", "verified", candidates=[registry_only, with_customs])]

        def get(self, pid):
            return _FakeComtrade() if pid == "un_comtrade" else None

    monkeypatch.setattr("app.services.company_intel.agents.get_intel_provider_registry", lambda: _FakeReg())
    out = run_autonomous_pipeline(
        query="agro",
        country="AE",
        product="banana",
        hs_code="0803",
        use_ollama=False,
    )
    assert out["trade_context"]["scope"] == "macro_market_context"
    assert out["trade_context"]["company_specific"] is False
    assert len(out["trade_context"]["rows"]) == 1

    trace_by_agent = {t["agent"]: t for t in out["agent_trace"]}
    assert trace_by_agent["TradeIntelligenceAgent"]["scope"] == "macro_market_context"
    assert trace_by_agent["TradeIntelligenceAgent"]["has_macro_trade_rows"] is True

    by_name = {r["company"]["name"]: r for r in out["records"]}
    assert by_name["Macro Context Corp"]["verification"]["dimensions"]["trade_activity"] == "unavailable"
    assert by_name["Macro Context Corp"]["verification"]["classification"] == "partially_verified"
    assert by_name["Verified Shipment Importer LLC"]["verification"]["dimensions"]["trade_activity"] == "verified"
    assert by_name["Verified Shipment Importer LLC"]["verification"]["classification"] == "verified_business_activity"


def test_api_demand_refresh_filters_rfqs_and_returns_provider_statuses(monkeypatch) -> None:
    from decimal import Decimal

    from fastapi.testclient import TestClient

    from app.main import app
    from app.models.trade import RFQ

    def _register(client: TestClient, prefix: str) -> dict:
        suffix = uuid.uuid4().hex[:8]
        r = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"{prefix}.{suffix}@synthetic.example",
                "password": "StrongPass#2026!",
                "full_name": f"Refresh {prefix} {suffix}",
                "org_name": f"Refresh Org {prefix} {suffix}",
                "org_type": "buyer",
                "country_code": "AE",
            },
        )
        assert r.status_code == 201, r.text
        return r.json()

    db = SessionLocal()
    rfq_ids: list[uuid.UUID] = []
    pub_urls: list[str] = []
    try:
        with TestClient(app) as client:
            org_a = _register(client, "refa")
            org_b = _register(client, "refb")
            hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
            hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}
            org_a_id = uuid.UUID(org_a["org"]["id"])
            org_b_id = uuid.UUID(org_b["org"]["id"])
            user_a_id = uuid.UUID(org_a["user"]["id"])
            user_b_id = uuid.UUID(org_b["user"]["id"])

            open_rfq = RFQ(
                buyer_org_id=org_a_id,
                buyer_user_id=user_a_id,
                title=f"Open Real Banana RFQ {uuid.uuid4().hex[:6]}",
                category_slug="banana",
                hs_code="0803",
                quantity=Decimal("25.000"),
                unit="MT",
                destination_country="AE",
                status="open",
                is_demo=False,
            )
            closed_rfq = RFQ(
                buyer_org_id=org_a_id,
                buyer_user_id=user_a_id,
                title=f"Closed Banana RFQ {uuid.uuid4().hex[:6]}",
                category_slug="banana",
                hs_code="0803",
                quantity=Decimal("10.000"),
                unit="MT",
                destination_country="AE",
                status="closed",
                is_demo=False,
            )
            demo_rfq = RFQ(
                buyer_org_id=org_a_id,
                buyer_user_id=user_a_id,
                title=f"Demo Banana RFQ {uuid.uuid4().hex[:6]}",
                category_slug="banana",
                hs_code="0803",
                quantity=Decimal("5.000"),
                unit="MT",
                destination_country="AE",
                status="open",
                is_demo=True,
            )
            other_tenant_rfq = RFQ(
                buyer_org_id=org_b_id,
                buyer_user_id=user_b_id,
                title=f"Org B Banana RFQ {uuid.uuid4().hex[:6]}",
                category_slug="banana",
                hs_code="0803",
                quantity=Decimal("15.000"),
                unit="MT",
                destination_country="GB",
                status="open",
                is_demo=False,
            )
            set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
            db.add_all([open_rfq, closed_rfq, demo_rfq, other_tenant_rfq])
            db.commit()
            rfq_ids = [open_rfq.id, closed_rfq.id, demo_rfq.id, other_tenant_rfq.id]

            uk_url = f"https://example.invalid/uk-notice-{uuid.uuid4().hex[:8]}"
            pub_urls.append(uk_url)

            monkeypatch.setattr(
                "app.services.company_intel.procurement_providers.fetch_uk_contracts_finder",
                lambda limit_per_keyword=5: (
                    [
                        {
                            "source_name": "UK Contracts Finder",
                            "buyer_name": "UK Test Buyer",
                            "title": "Fresh Produce Tender",
                            "product": "banana",
                            "destination_country": "GB",
                            "deadline": (datetime.now(UTC) + timedelta(days=14)).isoformat(),
                            "source_url": uk_url,
                            "verification_state": "verified",
                        }
                    ],
                    {"http_status": 200, "keywords_checked": 1},
                ),
            )
            monkeypatch.setattr(
                "app.services.company_intel.procurement_providers.fetch_eu_ted_notices",
                lambda limit=10: ([], {"http_status": 200, "reason": "no_matches"}),
            )

            def _failing_ungm():
                raise TimeoutError("ungm timed out")

            monkeypatch.setattr("app.services.public_market_discovery.public_market_preview", _failing_ungm)

            resp = client.post("/api/v1/company-intelligence/demand/refresh", headers=hdr_a)
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["uk_status"]["status"] == "ok"
            assert body["uk_status"]["http_status"] == 200
            assert body["ted_status"]["status"] == "empty"
            assert body["ted_status"]["reason"] == "no_matches"
            assert body["ungm_status"] == "unavailable:TimeoutError"
            assert body["added"] >= 2

            set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
            rfq_urls = [f"/rfqs/{rid}" for rid in rfq_ids]
            synced = db.query(IntelDemandSignal).filter(IntelDemandSignal.source_url.in_(rfq_urls)).all()
            synced_urls = {s.source_url for s in synced}
            assert f"/rfqs/{open_rfq.id}" in synced_urls
            assert f"/rfqs/{closed_rfq.id}" not in synced_urls
            assert f"/rfqs/{demo_rfq.id}" not in synced_urls
            assert f"/rfqs/{other_tenant_rfq.id}" not in synced_urls
            assert all(s.visibility == "private" and s.org_id == str(org_a_id) for s in synced)

            # Verify org_b does not see org_a's synced private RFQ via GET /demand
            dem_b = client.get("/api/v1/company-intelligence/demand?active_only=true", headers=hdr_b)
            assert dem_b.status_code == 200, dem_b.text
            dem_b_urls = {s["source_url"] for s in dem_b.json()["signals"]}
            assert f"/rfqs/{open_rfq.id}" not in dem_b_urls
            assert uk_url in dem_b_urls

            # Verify provider fault isolation: UK failure must not skip or discard EU TED notices.
            ted_url = f"https://example.invalid/ted-notice-{uuid.uuid4().hex[:8]}"
            pub_urls.append(ted_url)

            def _failing_uk(limit_per_keyword=5):
                raise RuntimeError("uk down")

            monkeypatch.setattr(
                "app.services.company_intel.procurement_providers.fetch_uk_contracts_finder",
                _failing_uk,
            )
            monkeypatch.setattr(
                "app.services.company_intel.procurement_providers.fetch_eu_ted_notices",
                lambda limit=10: (
                    [
                        {
                            "source_name": "EU TED v3",
                            "buyer_name": "EU Test Buyer",
                            "title": "EU Fresh Produce Tender",
                            "product": "banana",
                            "destination_country": "DE",
                            "deadline": (datetime.now(UTC) + timedelta(days=14)).isoformat(),
                            "source_url": ted_url,
                            "verification_state": "verified",
                        }
                    ],
                    {"http_status": 200},
                ),
            )
            resp2 = client.post("/api/v1/company-intelligence/demand/refresh", headers=hdr_a)
            assert resp2.status_code == 200, resp2.text
            body2 = resp2.json()
            assert body2["uk_status"] == {"status": "unavailable", "error": "RuntimeError"}
            assert body2["ted_status"]["status"] == "ok"
            assert body2["ted_status"]["http_status"] == 200
            dem_b2 = client.get("/api/v1/company-intelligence/demand?active_only=true", headers=hdr_b)
            assert dem_b2.status_code == 200, dem_b2.text
            assert ted_url in {s["source_url"] for s in dem_b2.json()["signals"]}
    finally:
        set_rls_context(db, user_id="", org_id="", role="system", bypass=True)
        if rfq_ids:
            rfq_urls = [f"/rfqs/{rid}" for rid in rfq_ids]
            db.query(IntelDemandSignal).filter(IntelDemandSignal.source_url.in_(rfq_urls)).delete(synchronize_session=False)
            db.query(RFQ).filter(RFQ.id.in_(rfq_ids)).delete(synchronize_session=False)
        if pub_urls:
            db.query(IntelDemandSignal).filter(IntelDemandSignal.source_url.in_(pub_urls)).delete(synchronize_session=False)
        db.commit()
        db.close()
