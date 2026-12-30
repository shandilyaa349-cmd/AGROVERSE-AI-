"""Unit, adapter, security, and API tests for the Autonomous Company Intelligence Engine."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.security import AuthContext, get_current_auth
from app.main import app
from app.services.company_intel.adapters import (
    CompaniesHouseProvider,
    GleifProvider,
    McaIndiaProvider,
    OpenCorporatesProvider,
    PublicWebsiteMetaProvider,
    SecEdgarProvider,
    UnComtradeProvider,
)
from app.services.company_intel.base import (
    CompanyCandidate,
    EvidenceRef,
    ProviderQueryResult,
    clear_intel_cache,
)
from app.services.company_intel.entity_matching import (
    deduplicate_and_match,
    normalize_company_name,
    token_jaccard_similarity,
)
from app.services.company_intel.registry import IntelProviderRegistry
from app.services.company_intel.research_queue import ResearchJobQueue
from app.services.company_intel.scoring import (
    build_export_compliance_checklist,
    score_lead,
)


@pytest.fixture(autouse=True)
def _clean_cache() -> None:
    clear_intel_cache()


def _mock_response(status_code: int, payload: dict | str, is_json: bool = True) -> httpx.Response:
    req = httpx.Request("GET", "https://example.org/test")
    if is_json:
        return httpx.Response(status_code, json=payload, request=req)
    return httpx.Response(status_code, text=str(payload), request=req)


def test_normalize_and_similarity() -> None:
    assert normalize_company_name("Agro Exports Pvt. Ltd.") == "agro exports"
    assert normalize_company_name("AGRO EXPORTS LLC") == "agro exports"
    assert token_jaccard_similarity("Agro Exports Pvt Ltd", "Agro Exports Inc") == 1.0
    assert token_jaccard_similarity("Rice Mills", "Wheat Traders") == 0.0


def test_entity_matching_merges_by_lei_and_name() -> None:
    now = datetime.now(UTC).isoformat()
    c1 = CompanyCandidate(
        name="Green Harvest Exports Pvt Ltd",
        country="IN",
        lei="529900T8BM49AURSDO55",
        verification_state="verified",
        evidence=[EvidenceRef("gleif", "GLEIF", "https://search.gleif.org/#/record/529900T8BM49AURSDO55", now)],
    )
    c2 = CompanyCandidate(
        name="Green Harvest Exports Limited",
        country="IN",
        public_emails=["trade@greenharvest.in"],
        verification_state="unverified",
        evidence=[EvidenceRef("public_website", "Website", "https://greenharvest.in", now)],
    )
    c3 = CompanyCandidate(
        name="Sunrise Grains LLC",
        country="US",
        verification_state="unverified",
    )
    merged, log = deduplicate_and_match([c1, c2, c3])
    assert len(merged) == 2
    assert len(log) == 1
    assert merged[0].lei == "529900T8BM49AURSDO55"
    assert merged[0].verification_state == "verified"
    assert merged[0].public_emails == ["trade@greenharvest.in"]
    assert merged[0].confidence_score > merged[1].confidence_score


def test_lead_scoring_and_compliance_checklist() -> None:
    now = datetime.now(UTC).isoformat()
    cand = CompanyCandidate(
        name="Shree Exports",
        country="IN",
        iec="0123456789",
        verification_state="verified",
        public_emails=["sales@shree.in"],
        commodities=["rice"],
        evidence=[EvidenceRef("gleif", "GLEIF", "https://search.gleif.org", now)],
    )
    scored = score_lead(cand, target_commodities=["rice"], target_countries=["IN"])
    assert scored["tier"] == "high"
    assert scored["score"] >= 70.0

    checklist = build_export_compliance_checklist(origin_country="IN", destination_country="US", hs_code="100630")
    ids = {item["id"] for item in checklist["items"]}
    assert "in_iec_dgft" in ids
    assert "in_apeda_rcmc" in ids
    assert "us_fda_prior_notice" in ids


def test_credential_gated_providers_report_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "COMPANIES_HOUSE_API_KEY",
        "OPENCORPORATES_API_KEY",
        "DATA_GOV_IN_API_KEY",
        "MCA_API_RESOURCE_ID",
        "UN_COMTRADE_SUBSCRIPTION_KEY",
        "UN_COMTRADE_API_KEY",
        "UN_COMTRADE_PUBLIC_PREVIEW_ENABLED",
    ):
        monkeypatch.setenv(var, "")

    assert CompaniesHouseProvider().search_companies("agro").status == "unavailable"
    assert OpenCorporatesProvider().search_companies("agro").status == "unavailable"
    assert McaIndiaProvider().search_companies("agro").status == "unavailable"
    assert UnComtradeProvider().get_trade_stats(hs_code="100630", reporter="IN", partner="US", period="2023").status == "unavailable"


def test_gleif_adapter_parses_live_shape_and_caches() -> None:
    provider = GleifProvider()
    mock_client = MagicMock(spec=httpx.Client)
    mock_client.get.return_value = _mock_response(
        200,
        {
            "data": [
                {
                    "id": "529900T8BM49AURSDO55",
                    "attributes": {
                        "lei": "529900T8BM49AURSDO55",
                        "entity": {
                            "legalName": {"name": "Cargill India Pvt Ltd"},
                            "jurisdiction": "IN",
                            "status": "ACTIVE",
                            "registeredAs": "U12345",
                            "legalAddress": {"country": "IN", "city": "Gurugram"},
                            "headquartersAddress": {"addressLines": ["Sector 44"], "city": "Gurugram", "country": "IN"},
                        },
                    },
                }
            ]
        },
    )
    with patch("app.services.company_intel.base.validate_public_url"):
        r1 = provider.search_companies("Cargill", country="IN", client=mock_client)
        r2 = provider.search_companies("Cargill", country="IN", client=mock_client)

    assert r1.status == "verified"
    assert r1.candidates[0].lei == "529900T8BM49AURSDO55"
    assert r1.from_cache is False
    assert r2.from_cache is True
    assert mock_client.get.call_count == 1


def test_sec_edgar_adapter_parses_search_hits() -> None:
    provider = SecEdgarProvider()
    mock_client = MagicMock(spec=httpx.Client)
    mock_client.get.return_value = _mock_response(
        200,
        {
            "hits": {
                "hits": [
                    {
                        "_source": {
                            "display_names": ["Archer-Daniels-Midland Co"],
                            "ciks": ["0000007084"],
                            "form": "10-K",
                            "file_date": "2025-02-20",
                        }
                    }
                ]
            }
        },
    )
    with patch("app.services.company_intel.base.validate_public_url"):
        res = provider.search_companies("Archer-Daniels", client=mock_client)
    assert res.status == "verified"
    assert res.candidates[0].cik == "0000007084"


def test_public_website_blocks_ssrf_loopback() -> None:
    provider = PublicWebsiteMetaProvider()
    res = provider.discover_public_contacts(website_url="http://127.0.0.1:8000/admin")
    assert res.status == "unavailable"
    assert "Blocked" in res.message


def test_public_website_extracts_jsonld_contacts() -> None:
    provider = PublicWebsiteMetaProvider()
    html = """
    <html><head>
      <title>Acme Agro</title>
      <script type="application/ld+json">
        {"@type": "Organization", "name": "Acme Agro Exports", "email": "mailto:info@acmeagro.org", "telephone": "+91-11-22334455"}
      </script>
    </head><body>Contact info@acmeagro.org</body></html>
    """
    mock_client = MagicMock(spec=httpx.Client)
    mock_client.get.return_value = _mock_response(200, html, is_json=False)
    with (
        patch("app.services.company_intel.adapters._robots_allowed", return_value=True),
        patch("app.services.company_intel.base.validate_public_url") as mock_val,
    ):
        mock_val.return_value = MagicMock(url="https://acmeagro.org", host="acmeagro.org")
        res = provider.discover_public_contacts(website_url="https://acmeagro.org", client=mock_client)
    assert res.status == "unverified"
    assert res.candidates[0].name == "Acme Agro Exports"
    assert "info@acmeagro.org" in res.candidates[0].public_emails
    assert "+91-11-22334455" in res.candidates[0].public_phones


def test_provider_fallback_and_circuit_breaker() -> None:
    failing = MagicMock()
    failing.provider_id = "p_fail"
    failing.capabilities.company_search = True
    failing.is_configured.return_value = True
    failing.search_companies.return_value = ProviderQueryResult("p_fail", "unavailable", message="down")

    ok = MagicMock()
    ok.provider_id = "p_ok"
    ok.capabilities.company_search = True
    ok.is_configured.return_value = True
    ok.search_companies.return_value = ProviderQueryResult(
        "p_ok", "verified", candidates=[CompanyCandidate(name="Fallback Agro", verification_state="verified")]
    )

    reg = IntelProviderRegistry(providers=[failing, ok])
    for _ in range(3):
        reg.search_with_fallback("agro")
    assert reg._is_circuit_open("p_fail") is True
    results = reg.search_with_fallback("agro")
    assert results[0].message == "Skipped (circuit breaker open)."
    assert results[1].status == "verified"


def test_research_queue_tenant_isolation() -> None:
    q = ResearchJobQueue()
    fake_reg = MagicMock()
    fake_reg.search_with_fallback.return_value = [
        ProviderQueryResult("gleif", "verified", candidates=[CompanyCandidate(name="Tenant A Co", verification_state="verified")])
    ]
    with patch("app.services.company_intel.research_queue.get_intel_provider_registry", return_value=fake_reg):
        job = q.enqueue(
            org_id="org-a",
            user_id="user-a",
            query="Tenant A Co",
            use_ollama_summary=False,
            run_sync=True,
        )
    assert job.status == "completed"
    assert q.get_for_org(job.job_id, "org-a") is not None
    assert q.get_for_org(job.job_id, "org-b") is None
    assert len(q.list_for_org("org-b")) == 0


def test_api_endpoints_auth_and_flows() -> None:
    client = TestClient(app)

    # Unauthenticated requests must be rejected.
    unauth = client.get("/api/v1/company-intelligence/providers/status")
    assert unauth.status_code in {401, 403}

    import uuid

    fake_auth = AuthContext(
        user=MagicMock(),
        org=MagicMock(),
        membership=MagicMock(),
        role="buyer",
        user_id=uuid.uuid4(),
        org_id=uuid.uuid4(),
        session_id="sess-1",
    )
    app.dependency_overrides[get_current_auth] = lambda: fake_auth
    try:
        st = client.get("/api/v1/company-intelligence/providers/status")
        assert st.status_code == 200
        body = st.json()
        assert any(p["provider_id"] == "gleif" for p in body["providers"])
        assert len(body["discovered_public_apis"]) >= 6

        match_res = client.post(
            "/api/v1/company-intelligence/entities/match",
            json={
                "candidates": [
                    {"name": "Alpha Rice Pvt Ltd", "country": "IN", "lei": "11112222333344445555", "verification_state": "verified"},
                    {"name": "Alpha Rice Limited", "country": "IN", "verification_state": "unverified"},
                ]
            },
        )
        assert match_res.status_code == 200
        assert match_res.json()["deduplicated_count"] == 1

        comp_res = client.get("/api/v1/company-intelligence/compliance/checklist?origin=IN&destination=US&hs_code=100630")
        assert comp_res.status_code == 200
        assert len(comp_res.json()["items"]) >= 6

        # SSRF attempt through API must return unavailable/blocked, not leak internal data
        ssrf_res = client.post(
            "/api/v1/company-intelligence/contacts/discover",
            json={"website_url": "http://169.254.169.254/latest/meta-data/"},
        )
        assert ssrf_res.status_code == 200
        assert ssrf_res.json()["status"] == "unavailable"
    finally:
        app.dependency_overrides.pop(get_current_auth, None)


def test_phase3_verification_dimensions_never_overpromote() -> None:
    from app.services.company_intel.verification import evaluate_verification_dimensions

    now = datetime.now(UTC).isoformat()
    # Registry-only company with product keyword in name MUST stay partially_verified, never verified_business_activity
    cand = CompanyCandidate(
        name="London Rice Holdings Ltd",
        country="GB",
        lei="529900T8BM49AURSDO55",
        verification_state="verified",
        commodities=["rice"],
        evidence=[EvidenceRef("gleif", "GLEIF", "https://search.gleif.org", now, snippet="rice")],
    )
    res = evaluate_verification_dimensions(cand, target_products=["rice"])
    assert res["dimensions"]["legal_identity"] == "verified"
    assert res["dimensions"]["trade_activity"] in {"unverified", "unavailable"}
    assert res["classification"] == "partially_verified"

    # With explicit trade evidence -> verified_business_activity
    res2 = evaluate_verification_dimensions(cand, target_products=["rice"], has_trade_evidence=True)
    assert res2["classification"] == "verified_business_activity"

    # With active RFQ demand + legal identity -> verified_current_demand
    res3 = evaluate_verification_dimensions(cand, target_products=["rice"], has_active_rfq_match=True)
    assert res3["classification"] == "verified_current_demand"


def test_phase3_email_validation_syntax_and_mx() -> None:
    from app.services.company_intel.verification import validate_email_address

    bad = validate_email_address("not-an-email", check_dns=False)
    assert bad["status"] == "syntax_invalid"
    assert bad["deliverability_confirmed"] is False

    syn = validate_email_address("trade@example.org", check_dns=False)
    assert syn["status"] == "syntax_only"
    assert syn["deliverability_confirmed"] is False


def test_phase3_agents_filter_noise() -> None:
    from app.services.company_intel.agents import is_likely_company

    assert is_likely_company(CompanyCandidate(name="Banana")) is False
    assert is_likely_company(CompanyCandidate(name="Drosophila melanogaster")) is False
    assert is_likely_company(CompanyCandidate(name="Onion B.V.", lei="724500YC01LS0GFJLE24")) is True
    assert is_likely_company(CompanyCandidate(name="Arkan Fruit Trading Company")) is True


def test_phase4_farmer_to_buyer_matching_explainable() -> None:
    from app.models.company_intel import IntelCompany
    from app.services.company_intel.matching import ACQUISITION_CHANNELS, match_supply_to_buyers

    assert len(ACQUISITION_CHANNELS) == 10
    c1 = IntelCompany(
        name="London Rice Imports Ltd",
        country="GB",
        role_hint="importer",
        industry="grains & rice",
        lei="529900T8BM49AURSDO55",
        verification_state="verified",
        commodities=["rice"],
        public_emails=["buy@londonrice.example"],
    )
    c2 = IntelCompany(
        name="Berlin Machinery GmbH",
        country="DE",
        role_hint="company",
        verification_state="unverified",
        commodities=[],
    )
    matches = match_supply_to_buyers(
        [c2, c1],
        product="rice",
        destination_country="GB",
        hs_code="100630",
        quantity_mt=50.0,
    )
    assert matches[0]["company_name"] == "London Rice Imports Ltd"
    assert matches[0]["match_score"] > matches[1]["match_score"]
    assert "quantity_mt" in matches[0]["unverified_offer_fields"]


def test_phase6_email_hygiene_blocks_subdomains_and_placeholders() -> None:
    from app.services.company_intel.adapters import is_valid_public_email

    assert is_valid_public_email("2062d0a4929b45348643784b5cb39c36@sentry.wixpress.com") is False
    assert is_valid_public_email("error@sub.sentry.io") is False
    assert is_valid_public_email("example@host.com") is False
    assert is_valid_public_email("noreply@company.com") is False
    assert is_valid_public_email("logo@2x.png") is False
    assert is_valid_public_email("exports@shyamaagro.in") is True
    assert is_valid_public_email("info@arkanfruit.sa") is True


def test_phase6_website_discovery_rejects_directories() -> None:
    from app.services.company_intel.website_discovery import (
        _decode_ddg_href,
        _score_domain_match,
        is_directory_host,
    )

    assert is_directory_host("www.zaubacorp.com") is True
    assert is_directory_host("in.linkedin.com") is True
    assert is_directory_host("www.indiamart.com") is True
    assert is_directory_host("www.shyamaagro.com") is False
    decoded = _decode_ddg_href("//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.shyamaagro.com%2Fcontact")
    assert decoded == "https://www.shyamaagro.com/contact"
    score, hits = _score_domain_match("SHYAMA AGRO FOODS AND EXPORTS PRIVATE LIMITED", decoded, "Shyama Agro Foods")
    assert score >= 0.5
    assert "shyama" in hits


def test_phase7_overture_helpers_and_procurement_expiry() -> None:
    from app.services.company_intel.overture_provider import (
        _clean_emails,
        _clean_phones,
        _format_address,
    )
    from app.services.company_intel.procurement_providers import _is_expired

    assert _clean_emails(["sales@realagro.com", "x@sentry.wixpress.com", "example@host.com"]) == ["sales@realagro.com"]
    assert _clean_phones(["+971 50 123 4567", "123"]) == ["+971 50 123 4567"]
    assert _format_address([{"freeform": "12 Market St", "locality": "Rotterdam", "country": "NL"}]) == "12 Market St, Rotterdam, NL"
    assert _is_expired("2020-01-01T00:00:00Z") is True
    assert _is_expired("2099-01-01T00:00:00Z") is False


def test_phase8_buyer_tier_separates_retail_from_wholesale() -> None:
    from app.services.company_intel.verification import classify_buyer_tier

    assert classify_buyer_tier("Rotterdam Produce Wholesale BV", ["wholesale_food"]) == "bulk_candidate"
    assert classify_buyer_tier("Riyadh Food Distribution Co", ["food_distribution"]) == "distributor_candidate"
    assert classify_buyer_tier("Shyama Agro Exports Pvt Ltd", [], "exporter") == "exporter_candidate"
    assert classify_buyer_tier("Corner Mini Mart", ["convenience_store"]) == "retail_only"
    assert classify_buyer_tier("Fresh Bakery", ["bakery"]) == "retail_only"
