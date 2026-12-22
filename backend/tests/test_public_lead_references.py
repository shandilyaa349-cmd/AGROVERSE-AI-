from app.trade_ai.ask.orchestrator import ASKOrchestrator, supported_business_contact
from app.trade_ai.ask.public_lead_references import (
    public_discovery_seeds,
    published_reference_contact,
    reference_profiles,
)
from app.trade_ai.ask.schemas import ASKRunRequest


def test_public_discovery_seeds_are_scoped_to_requested_market_and_role():
    assert public_discovery_seeds("basmati rice", "AE", "buyer")
    assert not public_discovery_seeds("basmati rice", "IN", "buyer")
    assert not public_discovery_seeds("basmati rice", "AE", "supplier")
    assert not public_discovery_seeds("onion", "AE", "buyer")


def test_reference_search_is_limited_and_contacts_require_matching_proof() -> None:
    assert not reference_profiles("turmeric", ["AE"], "buyer")
    assert not reference_profiles("basmati rice", ["SA"], "buyer")
    companies = reference_profiles("basmati rice", ["AE"], "buyer")
    assert len(companies) == 2
    assert {c.legal_name for c in companies} == {"Pavit General Trading LLC", "GLR International FZCO"}
    assert [c.legal_name for c in reference_profiles("rice", ["AE"], "supplier")] == ["Al Arz Al Dhahbi Foodstuff Trading LLC"]
    for company in companies:
        assert company.buyer_activity_status == "potential"
        assert all(supported_business_contact(c, company.evidences, company.legal_name) for c in company.contacts)
        altered = company.contacts[0].model_copy(update={"normalized_value": "invented@example.com"})
        assert not supported_business_contact(altered, company.evidences, company.legal_name)
        assert not published_reference_contact(company.contacts[0], [
            e for e in company.evidences if e.field_name != "legal_name"])
        invalid = company.contacts[0].model_copy(update={"syntax_valid": False})
        assert not published_reference_contact(invalid, company.evidences)


def test_local_ask_renders_dated_contact_sources_without_live_search(monkeypatch) -> None:
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    result = ASKOrchestrator().run(ASKRunRequest(
        goal="Find UAE basmati rice buyers with public business emails and phone numbers.",
        policy_mode="local_only", web_consent=False,
    ))
    assert len(result.discovered_companies) == 2
    assert "dated public company-page references" in result.answer_markdown
    assert "mailto:pavitdxb@eim.ae" in result.answer_markdown
    assert "Maps search" in result.answer_markdown
    assert "no active purchasing requirement" in result.answer_markdown
