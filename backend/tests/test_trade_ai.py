"""Unit and integration tests for AGROVERSE AI Trade Intelligence & AI (Role 4)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.trade_ai.adapters import (
    APEDAAdapter,
    DGFTAdapter,
    FAOSTATAdapter,
    OptInDirectoryAdapter,
    SlidingWindowRateLimiter,
    TradeDataAdapterRegistry,
    UNComtradeAdapter,
)
from app.trade_ai.ai_adapter import (
    AIAdapterManager,
    DeterministicFallbackAIAdapter,
    OllamaAIAdapter,
    OpenAICompatibleAIAdapter,
)
from app.trade_ai.matching import MatchingEngine
from app.trade_ai.outreach import (
    ApprovalRequiredError,
    BulkOutreachProhibitedError,
    LocalOutboxTransport,
    OptOutViolationError,
    OutreachDraftService,
    OutreachPermissionError,
)
from app.trade_ai.research_runner import ResearchJobLimitError, ResearchJobRunner
from app.trade_ai.router import TradeAIDependencies, create_trade_ai_router
from app.trade_ai.schemas import (
    AdapterMode,
    AIProviderType,
    AvailabilityStatus,
    DataCategory,
    DataSourceId,
    MatchCandidate,
    MatchRequest,
    OutreachApprovalRequest,
    OutreachChannel,
    OutreachDraftCreate,
    OutreachDraftEdit,
    OutreachDraftStatus,
    RateLimitPolicy,
    ResearchJobCreate,
    ResearchJobStatus,
    ResearchJobType,
    VerificationTier,
)
from app.trade_ai.taxonomy import (
    NonAgriculturalGoodsError,
    is_agricultural_hs_code,
    resolve_hs_suggestions,
    validate_agricultural_item,
)

# ---------------------------------------------------------------------------
# 1. Taxonomy & Strict Agriculture-Only Enforcement
# ---------------------------------------------------------------------------


def test_agriculture_hs_validation_accepts_lawful_agri_and_rejects_non_agri() -> None:
    assert is_agricultural_hs_code("100630") is True  # Basmati rice
    assert is_agricultural_hs_code("0910.30") is True  # Turmeric
    assert is_agricultural_hs_code("071320") is True  # Chickpeas
    assert is_agricultural_hs_code("5201") is True  # Raw cotton
    assert is_agricultural_hs_code("4001") is True  # Natural rubber

    assert is_agricultural_hs_code("851713") is False  # Smartphones
    assert is_agricultural_hs_code("870321") is False  # Motor cars
    assert is_agricultural_hs_code("520811") is False  # Woven cotton fabric (manufactured)
    assert is_agricultural_hs_code("240220") is False  # Cigarettes / tobacco

    assert validate_agricultural_item(hs_code="100630", product_name="Indian Basmati Rice") == "grains_rice"
    with pytest.raises(NonAgriculturalGoodsError):
        validate_agricultural_item(hs_code="851713", product_name="Smartphone")
    with pytest.raises(NonAgriculturalGoodsError):
        validate_agricultural_item(category="electronics", product_name="Laptop")
    with pytest.raises(NonAgriculturalGoodsError):
        validate_agricultural_item(hs_code="100630", product_name="Steel Laptop")


def test_deterministic_hs_suggestions_work_without_ai_keys() -> None:
    suggestions = resolve_hs_suggestions("Organic Indian Basmati Rice")
    assert len(suggestions) >= 1
    assert suggestions[0]["hs_code"].startswith("1006")
    assert suggestions[0]["category"] == "grains_rice"


# ---------------------------------------------------------------------------
# 2. Trade Data Source Adapters (Provenance, Modes, Rate Limits, Zero Fake Leads)
# ---------------------------------------------------------------------------


def test_statistical_adapters_do_not_expose_contacts_and_require_config_for_live(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "APEDA_API_BASE_URL",
        "APEDA_API_KEY",
        "DGFT_API_BASE_URL",
        "DGFT_API_KEY",
        "UN_COMTRADE_SUBSCRIPTION_KEY",
        "FAOSTAT_LIVE_ENABLED",
    ):
        monkeypatch.delenv(var, raising=False)

    registry = TradeDataAdapterRegistry()
    statuses = registry.list_statuses()
    assert len(statuses) == 5

    for adapter in (APEDAAdapter(), DGFTAdapter(), UNComtradeAdapter(), FAOSTATAdapter()):
        assert adapter.provides_contact_data is False
        assert adapter.data_category == DataCategory.AGGREGATE_TRADE_FLOW
        assert adapter.is_live_configured() is False

        res = adapter.fetch_live_flows(hs_code="100630", reporter_country="IN", partner_country="AE")
        assert res.status == "not_configured"
        assert res.flows == []
        assert res.contacts == []


def test_manual_flow_import_records_provenance_and_rejects_non_ag() -> None:
    registry = TradeDataAdapterRegistry()
    result = registry.import_flows(
        DataSourceId.APEDA,
        [
            {
                "commodity_name": "Basmati Rice",
                "hs_code": "100630",
                "reporter_country": "IN",
                "partner_country": "AE",
                "trade_flow": "export",
                "period_year": 2025,
                "quantity": 12500.0,
                "quantity_unit": "MT",
                "value_usd": 14500000.0,
            },
            {
                "commodity_name": "Microchip",
                "hs_code": "854231",
                "reporter_country": "IN",
                "partner_country": "US",
                "trade_flow": "export",
                "period_year": 2025,
                "value_usd": 50000.0,
            },
        ],
        dataset_id="apeda-2025-sample",
        is_demo=True,
    )
    assert result.status == "ok"
    assert len(result.flows) == 1
    assert result.rejected_count == 1
    flow = result.flows[0]
    assert flow.provenance.source_id == DataSourceId.APEDA
    assert flow.provenance.mode == AdapterMode.MANUAL_IMPORT
    assert flow.provenance.dataset_id == "apeda-2025-sample"
    assert flow.provenance.is_demo is True
    assert flow.provenance.data_category == DataCategory.AGGREGATE_TRADE_FLOW


def test_rate_limiter_enforces_minute_and_day_caps() -> None:
    limiter = SlidingWindowRateLimiter(
        RateLimitPolicy(requests_per_minute=2, requests_per_day=5, burst_limit=2)
    )
    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is False
    rem_min, rem_day = limiter.remaining()
    assert rem_min == 0
    assert rem_day == 3


def test_live_adapter_fetch_when_configured_with_mock_http(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UN_COMTRADE_SUBSCRIPTION_KEY", "test-sub-key")

    class FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "data": [
                    {
                        "cmdDesc": "Turmeric (curcuma)",
                        "cmdCode": "091030",
                        "reporterISO": "IND",
                        "partnerISO": "USA",
                        "flowCode": "X",
                        "period": 2025,
                        "qty": 450.0,
                        "qtyUnitAbbr": "MT",
                        "primaryValue": 980000.0,
                    }
                ]
            }

    import httpx

    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: FakeResp())
    adapter = UNComtradeAdapter()
    assert adapter.is_live_configured() is True
    res = adapter.fetch_live_flows(hs_code="091030", reporter_country="IND", partner_country="USA", period_year=2025)
    assert res.status == "ok"
    assert res.mode == AdapterMode.LIVE_WHEN_CONFIGURED
    assert len(res.flows) == 1
    assert res.flows[0].provenance.mode == AdapterMode.LIVE_WHEN_CONFIGURED


def test_opt_in_directory_rejects_unverified_contacts_and_non_agri() -> None:
    adapter = OptInDirectoryAdapter()
    res = adapter.import_opt_in_contacts(
        [
            {
                "company_name": "GreenHarvest Imports LLC",
                "country": "AE",
                "contact_channel": "email",
                "contact_value": "procurement@greenharvest.example",
                "consent_basis": "Explicit web opt-in 2026-11-15",
                "opt_in_verified": True,
                "opt_out_checked": True,
                "hs_codes": ["100630"],
            },
            {
                "company_name": "Scraped Lead Co",
                "country": "US",
                "contact_channel": "email",
                "contact_value": "cold@scraped.example",
                "consent_basis": "Public website",
                "opt_in_verified": False,
                "opt_out_checked": True,
                "hs_codes": ["100630"],
            },
            {
                "company_name": "NonAg Buyer",
                "country": "DE",
                "contact_channel": "email",
                "contact_value": "parts@nonag.example",
                "consent_basis": "Opted in",
                "opt_in_verified": True,
                "opt_out_checked": True,
                "hs_codes": ["851713"],
            },
        ],
        is_demo=True,
    )
    assert res.status == "ok"
    assert len(res.contacts) == 1
    assert res.rejected_count == 2
    assert res.contacts[0].company_name == "GreenHarvest Imports LLC"
    assert res.contacts[0].is_demo is True


# ---------------------------------------------------------------------------
# 3. Buyer-Supplier Matching Engine
# ---------------------------------------------------------------------------


def test_matching_engine_ranks_verified_compatible_suppliers_and_excludes_invalid() -> None:
    engine = MatchingEngine()
    candidates = [
        MatchCandidate(
            candidate_id="sup-1",
            org_id="org-sup-1",
            company_name="Punjab Agri Exports",
            role="supplier",
            product_name="1121 Sella Basmati Rice",
            category="grains_rice",
            hs_code="100630",
            origin_country="IN",
            destination_countries=["AE", "SA", "GB"],
            moq=10.0,
            unit="MT",
            availability=AvailabilityStatus.IN_STOCK,
            verification_tier=VerificationTier.VERIFIED_PREMIUM,
            certifications=["APEDA", "ISO22000"],
            is_demo=False,
        ),
        MatchCandidate(
            candidate_id="sup-2",
            org_id="org-sup-2",
            company_name="Haryana Grains",
            role="supplier",
            product_name="Non-Basmati Parboiled Rice",
            category="grains_rice",
            hs_code="100640",
            origin_country="IN",
            destination_countries=["AE"],
            moq=5000.0,
            unit="kg",
            availability=AvailabilityStatus.SEASONAL,
            verification_tier=VerificationTier.UNVERIFIED,
            is_demo=True,
        ),
        MatchCandidate(
            candidate_id="sup-3-high-moq",
            org_id="org-sup-3",
            company_name="Mega Bulk Co",
            role="supplier",
            product_name="1121 Basmati Rice",
            category="grains_rice",
            hs_code="100630",
            origin_country="IN",
            destination_countries=["AE"],
            moq=100.0,
            unit="MT",
            availability=AvailabilityStatus.IN_STOCK,
            verification_tier=VerificationTier.VERIFIED_REGISTRY,
        ),
        MatchCandidate(
            candidate_id="sup-4-non-ag",
            org_id="org-sup-4",
            company_name="Tech Gadgets",
            role="supplier",
            product_name="Smartphone",
            category="electronics",
            hs_code="851713",
            origin_country="IN",
            destination_countries=["AE"],
            moq=1.0,
            unit="carton",
        ),
    ]

    req = MatchRequest(
        query_text="Basmati Rice",
        hs_code="100630",
        origin_country="IN",
        destination_country="AE",
        target_quantity=20000.0,
        unit="kg",  # 20 MT -> matches sup-1 (10 MT) and disqualifies sup-3 (100 MT)
        require_verified=True,
        include_demo=False,
    )
    results = engine.match(req, candidates)
    assert len(results) == 1
    assert results[0].candidate_id == "sup-1"
    assert results[0].breakdown.hs_score == 1.0
    assert results[0].breakdown.moq_score == 1.0
    assert results[0].breakdown.total_score > 0.85


# ---------------------------------------------------------------------------
# 4. Research Queue Job Runner & AI Adapters
# ---------------------------------------------------------------------------


def test_ai_adapter_zero_key_deterministic_and_ollama_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ASK_ALLOW_PAID_PROVIDERS", True)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AI_ALLOW_DETERMINISTIC_FALLBACK", "true")
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    monkeypatch.delenv("OPENAI_COMPAT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_COMPAT_BASE_URL", raising=False)

    manager = AIAdapterManager(mode=AIProviderType.AUTO)
    status = manager.get_status()
    assert status.active_provider == "deterministic"
    assert status.requires_api_key_for_core_flows is False

    text, provider = manager.generate_safe("Analyze Indian turmeric HS 091030 exports", use_ai=True)
    assert provider == "deterministic"
    assert "091030" in text

    # Test Ollama adapter error safely falls back to deterministic
    class BrokenOllama(OllamaAIAdapter):
        def is_available(self) -> bool:
            return True

        def complete(self, prompt: str, *, system_prompt: str = "", max_tokens: int = 350) -> str:
            raise TimeoutError("Simulated Ollama timeout")

    fallback_mgr = AIAdapterManager(mode=AIProviderType.OLLAMA, ollama=BrokenOllama())
    text2, provider2 = fallback_mgr.generate_safe("Analyze basmati rice demand", use_ai=True)
    assert provider2 == "deterministic"
    assert "1006" in text2

    # Direct deterministic adapter and OpenAI-compatible mock test
    det = DeterministicFallbackAIAdapter()
    assert det.is_available() is True
    assert "Deterministic" in det.complete("Turmeric HS 091030")

    import httpx

    class FakeChatResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"choices": [{"message": {"content": "Turmeric HS 091030 export corridor active."}}]}

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: FakeChatResp())
    oai = OpenAICompatibleAIAdapter(base_url="https://llm.example/v1", api_key="test-secret-key", model="test-model")
    assert oai.is_available() is True
    oai_mgr = AIAdapterManager(mode=AIProviderType.OPENAI_COMPATIBLE, openai_compat=oai)
    oai_text, oai_provider = oai_mgr.generate_safe("Summarize HS 091030", use_ai=True)
    assert oai_provider == "openai_compatible:test-model"
    assert "091030" in oai_text
    assert "test-secret-key" not in oai_text


def test_secure_ai_provider_failure_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AI_ALLOW_DETERMINISTIC_FALLBACK", "false")
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")

    manager = AIAdapterManager(mode=AIProviderType.OLLAMA)
    status = manager.get_status()
    assert status.active_provider.startswith("unavailable:ollama:")
    assert status.requires_api_key_for_core_flows is True

    with pytest.raises(RuntimeError, match="no deterministic fallback"):
        manager.generate_safe("Analyze turmeric exports", use_ai=True)


def test_research_job_runner_executes_isolates_tenants_and_enforces_limits() -> None:
    registry = TradeDataAdapterRegistry()
    registry.import_flows(
        DataSourceId.DGFT,
        [
            {
                "commodity_name": "Turmeric",
                "hs_code": "091030",
                "reporter_country": "IN",
                "partner_country": "US",
                "trade_flow": "export",
                "period_year": 2025,
                "value_usd": 4200000.0,
            }
        ],
        is_demo=True,
    )
    candidates = [
        MatchCandidate(
            candidate_id="c-1",
            org_id="org-sup",
            company_name="Erode Spice Co",
            role="supplier",
            product_name="Salem Turmeric Fingers",
            category="spices_herbs",
            hs_code="091030",
            origin_country="IN",
            destination_countries=["US"],
            moq=5.0,
            unit="MT",
            verification_tier=VerificationTier.VERIFIED_REGISTRY,
        )
    ]
    runner = ResearchJobRunner(
        registry=registry,
        candidate_provider=lambda: candidates,
        ai_manager=AIAdapterManager(mode=AIProviderType.DETERMINISTIC),
        max_active_jobs_per_org=2,
    )

    job = runner.enqueue(
        org_id="org-buyer-1",
        user_id="user-1",
        payload=ResearchJobCreate(
            job_type=ResearchJobType.HS_CORRIDOR_ANALYSIS,
            title="India-US Turmeric Corridor",
            hs_code="091030",
            product_query="Turmeric",
            origin_country="IN",
            destination_country="US",
            target_quantity=10.0,
            unit="MT",
            use_ai_summary=True,
        ),
    )
    completed = runner.run_job(job.job_id, org_id="org-buyer-1")
    assert completed.status == ResearchJobStatus.COMPLETED
    finding_types = {f.finding_type for f in completed.findings}
    assert {"taxonomy_insight", "aggregate_flow", "candidate_match"}.issubset(finding_types)
    assert completed.ai_provider_used == "deterministic"

    # Cross-tenant isolation
    assert runner.get_job(job.job_id, org_id="org-buyer-2") is None

    # Active queue limit enforcement
    runner.enqueue(
        org_id="org-buyer-1",
        user_id="user-1",
        payload=ResearchJobCreate(
            job_type=ResearchJobType.AGGREGATE_TRADE_FLOW,
            title="Queue 1",
            hs_code="100630",
        ),
    )
    runner.enqueue(
        org_id="org-buyer-1",
        user_id="user-1",
        payload=ResearchJobCreate(
            job_type=ResearchJobType.AGGREGATE_TRADE_FLOW,
            title="Queue 2",
            hs_code="100630",
        ),
    )
    with pytest.raises(ResearchJobLimitError):
        runner.enqueue(
            org_id="org-buyer-1",
            user_id="user-1",
            payload=ResearchJobCreate(
                job_type=ResearchJobType.AGGREGATE_TRADE_FLOW,
                title="Queue 3 Over Limit",
                hs_code="100630",
            ),
        )


# ---------------------------------------------------------------------------
# 5. Outreach Draft & Mandatory Manual Approval Gate
# ---------------------------------------------------------------------------


def test_outreach_requires_manual_approval_and_blocks_bulk_or_opt_out() -> None:
    outbox = LocalOutboxTransport()
    svc = OutreachDraftService(
        ai_manager=AIAdapterManager(mode=AIProviderType.DETERMINISTIC),
        transport=outbox,
    )

    # Bulk rejected
    with pytest.raises(BulkOutreachProhibitedError):
        svc.create_draft(
            org_id="org-1",
            user_id="u-1",
            payload=OutreachDraftCreate(
                recipient_company="Multiple Buyers",
                recipient_contact="a@x.com, b@y.com",
                consent_basis="Opt-in",
                opt_in_verified=True,
                product_name="Basmati Rice",
                hs_code="100630",
            ),
        )

    # Unverified opt-in rejected
    with pytest.raises(OptOutViolationError):
        svc.create_draft(
            org_id="org-1",
            user_id="u-1",
            payload=OutreachDraftCreate(
                recipient_company="Unverified Co",
                recipient_contact="info@unverified.example",
                consent_basis="Unknown",
                opt_in_verified=False,
                product_name="Basmati Rice",
                hs_code="100630",
            ),
        )

    # Valid draft created in PENDING_APPROVAL; nothing sent automatically
    draft = svc.create_draft(
        org_id="org-1",
        user_id="u-1",
        payload=OutreachDraftCreate(
            recipient_company="Al Noor Foods",
            recipient_contact="buying@alnoor.example",
            channel=OutreachChannel.EMAIL,
            consent_basis="Registered buyer RFQ opt-in",
            opt_in_verified=True,
            product_name="Basmati Rice",
            hs_code="100630",
            quantity_summary="20 MT",
            destination_country="AE",
        ),
    )
    assert draft.status == OutreachDraftStatus.PENDING_APPROVAL
    assert draft.manual_approval_required is True
    assert len(outbox.sent_messages) == 0

    # Send before approval must fail
    with pytest.raises(ApprovalRequiredError):
        svc.send_approved_draft(draft.draft_id, org_id="org-1", sender_user_id="u-1")
    assert len(outbox.sent_messages) == 0

    # Cross-org access denied
    with pytest.raises(OutreachPermissionError):
        svc.approve_draft(
            draft.draft_id,
            org_id="org-2",
            approver_user_id="u-2",
            request=OutreachApprovalRequest(approval_confirmed=True),
        )

    # Approve, then edit -> editing invalidates approval
    approved = svc.approve_draft(
        draft.draft_id,
        org_id="org-1",
        approver_user_id="u-1",
        request=OutreachApprovalRequest(approval_confirmed=True, approval_note="Checked spec"),
    )
    assert approved.status == OutreachDraftStatus.APPROVED

    edited = svc.edit_draft(
        draft.draft_id,
        org_id="org-1",
        edit=OutreachDraftEdit(body="Updated specification: 1121 Steam Basmati, 20 MT FOB Mundra."),
    )
    assert edited.status == OutreachDraftStatus.PENDING_APPROVAL
    assert edited.approval_confirmed is False
    with pytest.raises(ApprovalRequiredError):
        svc.send_approved_draft(draft.draft_id, org_id="org-1", sender_user_id="u-1")

    # Re-approve and send
    svc.approve_draft(
        draft.draft_id,
        org_id="org-1",
        approver_user_id="u-1",
        request=OutreachApprovalRequest(approval_confirmed=True),
    )
    sent = svc.send_approved_draft(draft.draft_id, org_id="org-1", sender_user_id="u-1")
    assert sent.status == OutreachDraftStatus.SENT
    assert len(outbox.sent_messages) == 1
    assert outbox.sent_messages[0]["recipient_contact"] == "buying@alnoor.example"

    # Opt-out blocks future drafts
    svc.register_opt_out("buying@alnoor.example")
    with pytest.raises(OptOutViolationError):
        svc.create_draft(
            org_id="org-1",
            user_id="u-1",
            payload=OutreachDraftCreate(
                recipient_company="Al Noor Foods",
                recipient_contact="buying@alnoor.example",
                consent_basis="Previous opt-in",
                opt_in_verified=True,
                product_name="Basmati Rice",
                hs_code="100630",
            ),
        )


# ---------------------------------------------------------------------------
# 6. FastAPI Router Integration Tests (No API Keys Required)
# ---------------------------------------------------------------------------


def test_trade_ai_router_end_to_end_with_auth_and_rbac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    monkeypatch.delenv("OPENAI_COMPAT_API_KEY", raising=False)

    outbox = LocalOutboxTransport()
    candidates = [
        MatchCandidate(
            candidate_id="sup-10",
            org_id="org-sup-10",
            company_name="Gujarat Peanut Mill",
            role="supplier",
            product_name="Bold Groundnuts",
            category="oilseeds_seeds",
            hs_code="120242",
            origin_country="IN",
            destination_countries=["NL", "DE", "AE"],
            moq=18.0,
            unit="MT",
            verification_tier=VerificationTier.VERIFIED_REGISTRY,
        )
    ]
    deps = TradeAIDependencies(
        ai_manager=AIAdapterManager(mode=AIProviderType.DETERMINISTIC),
        outreach_service=OutreachDraftService(
            ai_manager=AIAdapterManager(mode=AIProviderType.DETERMINISTIC),
            transport=outbox,
        ),
        candidate_provider=lambda: candidates,
    )
    app = FastAPI()
    app.include_router(create_trade_ai_router(deps))
    client = TestClient(app)

    # Public taxonomy & HS suggest work unauthenticated
    cat_resp = client.get("/api/v1/trade-ai/taxonomy/categories")
    assert cat_resp.status_code == 200
    assert any(c["category"] == "grains_rice" for c in cat_resp.json())

    hs_resp = client.get("/api/v1/trade-ai/taxonomy/suggest-hs", params={"q": "groundnut"})
    assert hs_resp.status_code == 200
    assert hs_resp.json()[0]["hs_code"] == "1202"

    # Protected endpoints fail closed without auth headers
    assert client.get("/api/v1/trade-ai/research-jobs").status_code == 401
    assert client.get("/api/v1/trade-ai/outreach/drafts").status_code == 401

    buyer_headers = {"X-User-Id": "u-buyer", "X-Org-Id": "org-buyer", "X-User-Role": "buyer"}
    admin_headers = {"X-User-Id": "u-admin", "X-Org-Id": "org-admin", "X-User-Role": "admin"}

    # Non-admin denied on manual data import
    import_payload = {
        "source_id": "apeda",
        "dataset_id": "apeda-peanuts-2025",
        "is_demo": True,
        "records": [
            {
                "commodity_name": "Shelled Groundnuts",
                "hs_code": "120242",
                "reporter_country": "IN",
                "partner_country": "NL",
                "trade_flow": "export",
                "period_year": 2025,
                "value_usd": 8500000,
            }
        ],
    }
    assert client.post("/api/v1/trade-ai/adapters/import-flows", json=import_payload, headers=buyer_headers).status_code == 403
    assert client.post("/api/v1/trade-ai/adapters/import-flows", json=import_payload, headers=admin_headers).status_code == 200

    # AI status works with zero keys
    ai_status = client.get("/api/v1/trade-ai/ai/status", headers=buyer_headers)
    assert ai_status.status_code == 200
    assert ai_status.json()["requires_api_key_for_core_flows"] is False

    # Match endpoint rejects non-agricultural query
    bad_match = client.post(
        "/api/v1/trade-ai/match",
        json={"hs_code": "851713", "query_text": "Smartphone"},
        headers=buyer_headers,
    )
    assert bad_match.status_code == 422

    # Valid agricultural match
    good_match = client.post(
        "/api/v1/trade-ai/match",
        json={"hs_code": "120242", "origin_country": "IN", "destination_country": "NL", "target_quantity": 20, "unit": "MT"},
        headers=buyer_headers,
    )
    assert good_match.status_code == 200
    assert len(good_match.json()) == 1
    assert good_match.json()[0]["company_name"] == "Gujarat Peanut Mill"

    # Research job creation & cross-tenant check
    job_resp = client.post(
        "/api/v1/trade-ai/research-jobs",
        json={
            "job_type": "hs_corridor_analysis",
            "title": "IN-NL Groundnut Analysis",
            "hs_code": "120242",
            "product_query": "groundnut",
            "origin_country": "IN",
            "destination_country": "NL",
            "target_quantity": 20,
            "unit": "MT",
        },
        headers=buyer_headers,
    )
    assert job_resp.status_code == 201
    job_id = job_resp.json()["job_id"]
    assert job_resp.json()["status"] == "completed"
    assert client.get(f"/api/v1/trade-ai/research-jobs/{job_id}", headers=admin_headers).status_code == 404

    # Outreach draft -> conflict on send before approval -> approve -> send succeeds
    draft_resp = client.post(
        "/api/v1/trade-ai/outreach/drafts",
        json={
            "recipient_org_id": "org-sup-10",
            "recipient_company": "Gujarat Peanut Mill",
            "recipient_contact": "sales@gujaratpeanut.example",
            "channel": "email",
            "consent_basis": "Marketplace verified supplier profile",
            "opt_in_verified": True,
            "product_name": "Bold Groundnuts",
            "hs_code": "120242",
        },
        headers=buyer_headers,
    )
    assert draft_resp.status_code == 201
    draft_id = draft_resp.json()["draft_id"]

    assert client.post(f"/api/v1/trade-ai/outreach/drafts/{draft_id}/send", headers=buyer_headers).status_code == 409

    approve_resp = client.post(
        f"/api/v1/trade-ai/outreach/drafts/{draft_id}/approve",
        json={"approval_confirmed": True, "approval_note": "Approved by buyer"},
        headers=buyer_headers,
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "approved"

    send_resp = client.post(f"/api/v1/trade-ai/outreach/drafts/{draft_id}/send", headers=buyer_headers)
    assert send_resp.status_code == 200
    assert send_resp.json()["status"] == "sent"
    assert len(outbox.sent_messages) == 1

    # Verify ARCHITECTURE.md alias endpoints (/sources, /observations, /outreach-drafts, match_for_rfq)
    assert client.get("/api/v1/trade-ai/sources", headers=buyer_headers).status_code == 200
    obs_resp = client.get("/api/v1/trade-ai/observations", headers=buyer_headers)
    assert obs_resp.status_code == 200
    assert len(obs_resp.json()) == 1

    draft2_resp = client.post(
        "/api/v1/trade-ai/outreach-drafts",
        json={
            "recipient_org_id": "org-sup-10",
            "recipient_company": "Gujarat Peanut Mill",
            "recipient_contact": "export@gujaratpeanut.example",
            "channel": "email",
            "consent_basis": "Marketplace verified supplier profile",
            "opt_in_verified": True,
            "product_name": "Bold Groundnuts",
            "hs_code": "120242",
        },
        headers=buyer_headers,
    )
    assert draft2_resp.status_code == 201
    draft2_id = draft2_resp.json()["draft_id"]
    approve2 = client.post(
        f"/api/v1/trade-ai/outreach-drafts/{draft2_id}/approve",
        json={"action": "approve", "approval_note": "Approved via action flag"},
        headers=buyer_headers,
    )
    assert approve2.status_code == 200
    assert approve2.json()["status"] == "approved"

    from app.trade_ai import matching_service

    rfq_matches = matching_service.match_for_rfq(
        {
            "id": "rfq-1",
            "title": "Bold Groundnuts",
            "category_slug": "oilseeds",
            "hs_code": "120242",
            "origin_country_preferred": "India",
            "destination_country": "Netherlands",
            "quantity": 20.0,
            "unit": "MT",
        },
        candidates,
    )
    assert len(rfq_matches) == 1
    assert rfq_matches[0].candidate_id == "sup-10"


def test_backend_main_candidate_aliases_and_send_single_transport() -> None:
    """Verify exact compatibility with @backend's main.py and rfqs.py wiring."""
    backend_candidate = MatchCandidate(
        candidate_id="prod-99",
        company_id="comp-99",
        org_id="org-99",
        company_name="Kerala Spice Exports",
        role="supplier",
        country="India",
        category="spices",
        hs_codes=["090411"],
        product_title="Malabar Black Pepper",
        moq=2.0,
        unit="mt",
        destination_markets=["AE", "US"],
        verification_tier="verified_registry",
        availability_status="in_stock",
        is_demo=False,
    )
    assert backend_candidate.product_name == "Malabar Black Pepper"
    assert backend_candidate.hs_code == "090411"
    assert backend_candidate.origin_country == "India"
    assert backend_candidate.destination_countries == ["AE", "US"]

    from app.trade_ai import matching_service

    rfq_matches = matching_service.match_for_rfq(
        {
            "id": "rfq-99",
            "title": "Urgent Export Order",
            "category": "spices",
            "hs_code": "090411",
            "origin_country": "IN",
            "destination_country": "AE",
            "quantity": 5.0,
            "unit": "MT",
        },
        [backend_candidate],
    )
    assert len(rfq_matches) == 1
    assert rfq_matches[0].candidate_id == "prod-99"

    class BackendLikeTransport:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        def send_single(
            self,
            *,
            recipient_email: str,
            subject: str,
            body: str,
            metadata: dict | None = None,
        ) -> str:
            self.calls.append(
                {
                    "recipient_email": recipient_email,
                    "subject": subject,
                    "body": body,
                    "metadata": metadata,
                }
            )
            return "msg-backend-1"

    transport = BackendLikeTransport()
    svc = OutreachDraftService(
        ai_manager=AIAdapterManager(mode=AIProviderType.DETERMINISTIC),
        transport=transport,
    )
    draft = svc.create_draft(
        org_id="org-buyer",
        user_id="user-buyer",
        payload=OutreachDraftCreate(
            recipient_company="Kerala Spice Exports",
            recipient_contact="sales@keralaspice.example",
            consent_basis="Marketplace verified supplier",
            opt_in_verified=True,
            product_name="Malabar Black Pepper",
            hs_code="090411",
        ),
    )
    svc.approve_draft(
        draft.draft_id,
        org_id="org-buyer",
        approver_user_id="user-buyer",
        request=OutreachApprovalRequest(approval_confirmed=True),
    )
    res = svc.send_approved_draft(draft.draft_id, org_id="org-buyer", sender_user_id="user-buyer")
    assert res.transport_receipt_id == "msg-backend-1"
    assert len(transport.calls) == 1
    assert transport.calls[0]["recipient_email"] == "sales@keralaspice.example"
