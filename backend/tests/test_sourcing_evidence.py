"""Synthetic evidence and access-policy checks. No external requests."""

from app.trade_ai.ask.orchestrator import (
    ASKOrchestrator,
    _extract_contacts_from_text,
    _is_non_company_source,
)
from app.trade_ai.ask.providers import FetchProvider
from app.trade_ai.ask.schemas import (
    ASKMode,
    ASKRunRequest,
    ContactObservation,
    FetchRequest,
    FetchResponse,
    FetchUrlResult,
    FieldEvidence,
    SearchResponse,
    SearchResultItem,
)
from app.trade_ai.ask.sourcing_sources import (
    DIRECTORY_SOURCES,
    country_evidence,
    directory_name_matches,
    directory_source,
    product_evidence,
    trade_lane_evidence,
)
from app.trade_ai.ask.tinyfish_client import TinyFishClient


def test_direct_public_contact_requires_same_site_identity_product_country_and_fresh_proof() -> None:
    from datetime import datetime, timedelta, timezone

    from app.trade_ai.ask.orchestrator import direct_public_contacts

    now = datetime.now(timezone.utc)
    site = "https://rice.example"
    contact = ContactObservation(contact_type="email", normalized_value="sales@rice.example",
                                 source_url=site + "/contact", retrieved_at=now)
    def evidence(field: str, value: str, excerpt: str, url: str = site) -> FieldEvidence:
        return FieldEvidence(field_name=field, field_value=value, excerpt=excerpt,
                             source_url=url, source_type="public_web", provider_name="fixture", retrieved_at=now)
    proof = [evidence("legal_name", "Rice Trading", "Rice Trading"),
             evidence("product", "basmati rice", "UAE basmati rice importer"),
             evidence("country_code", "AE", "UAE basmati rice importer"),
             evidence("business_email", "sales@rice.example", "Sales: sales@rice.example", contact.source_url)]
    assert direct_public_contacts(site, "Rice Trading", "AE", [contact], proof, now) == [contact]
    assert not direct_public_contacts(site, "Another Company", "AE", [contact], proof, now)
    assert not direct_public_contacts(site, "Rice Trading", "IN", [contact], proof, now)
    assert not direct_public_contacts(site, "Rice Trading", "AE", [contact], proof[:-1], now)
    assert not direct_public_contacts(site, "Rice Trading", "AE", [contact], proof, now + timedelta(days=31))
    proof[-1].is_conflicting = True
    assert not direct_public_contacts(site, "Rice Trading", "AE", [contact], proof, now)


def test_compliance_answer_uses_only_fetched_official_statements(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False)
    official = "https://apeda.gov.in/synthetic-rice-guidance"
    unofficial = "https://trade-blog.example/rice"
    queries = []

    class Search:
        def search(self, request):
            queries.append(request)
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Synthetic APEDA guidance", url=official, source_provider="fixture"),
                SearchResultItem(title="Unverified blog", url=unofficial, source_provider="fixture"),
            ])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                content=("Synthetic test statement: Rice export documents require Test Certificate A."
                         if url == official else "Rice export duty is 99 percent."),
                metadata={"published_at": "2024-01-01"}) for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="What documents are required to export Indian basmati rice to the UAE? Show official sources and dates.",
        mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True,
    ))
    assert queries and "apeda.gov.in" in queries[0].allowed_domains
    assert "export import documents requirements official guidance" in queries[0].public_query
    assert "Test Certificate A" in result.answer_markdown
    assert official in result.answer_markdown
    assert "2024-01-01" in result.answer_markdown
    assert "checked" in result.answer_markdown
    assert "99 percent" not in result.answer_markdown
    assert "manual confirmation" in result.answer_markdown
    auto = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="What documents are required to export Indian basmati rice to the UAE? Show official sources and dates.",
        mode=ASKMode.AUTO, policy_mode="auto_local_first", web_consent=True,
    ))
    assert official in auto.answer_markdown
    assert "99 percent" not in auto.answer_markdown


def test_compliance_answer_without_official_pages_does_not_invent_requirements(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="fixture", results=[])

    result = ASKOrchestrator(search_provider=Search()).run(ASKRunRequest(
        goal="What documents are required to export Indian basmati rice to UAE?",
        mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True,
    ))
    assert "No relevant statement was verified" in result.answer_markdown
    assert "No duty rate or unconditional document list was verified" in result.answer_markdown


def test_licensed_directory_discovery_checks_company_pages_and_deduplicates(monkeypatch) -> None:
    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import ASKBudgeConfig

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    for name in ("REGISTRY_API_BASE_URL", "REGISTRY_API_KEY", "REGISTRY_API_PATH"):
        monkeypatch.delenv(name, raising=False)
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", True)
    monkeypatch.setattr(settings, "ASK_DIRECTORY_SEARCH_ALLOWED_DOMAINS", "indiamart.com,tradeindia.com")
    home, contact = "https://rice.example/about", "https://rice.example/contact"
    calls, fetched = [], []

    class Search:
        def search(self, request):
            calls.append(request)
            if not request.tinyfish_only:
                rows = []
            elif request.allowed_domains:
                rows = [SearchResultItem(title=f"Synthetic Rice Trading LLC | {site}",
                    url=f"https://www.{site}/company/123", source_provider="tinyfish_search")
                    for site in ("indiamart.com", "tradeindia.com")]
            else:
                rows = [SearchResultItem(title="Synthetic Rice Trading LLC", url=home, source_provider="tinyfish_search")]
            return SearchResponse(query=request.query, provider_used="fixture", results=rows)

    class Fetch:
        def fetch_batch(self, request):
            fetched.extend(request.urls)
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                metadata={"title": "Synthetic Rice Trading LLC"},
                content=("Synthetic Rice Trading LLC\nUAE basmati rice importer from India\n"
                         "Sales: sales@rice.example" if url == home else
                         "Sales: sales.trade@rice.example\nPhone: +971 50 123 4567"),
                links=[contact] if url == home else []) for url in request.urls])

    engine = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch())
    common = dict(goal="Find 10 UAE buyers of Indian basmati rice with publicly published business emails and phone numbers.",
        policy_mode="auto_local_first", web_consent=True, budget=ASKBudgeConfig(max_records=10, max_fetch_urls=10))
    denied = engine.run(ASKRunRequest(**common))
    assert not denied.discovered_companies and not any(c.tinyfish_only for c in calls)
    calls.clear()
    result = engine.run(ASKRunRequest(**common, directory_search_consent=True))
    assert len(result.discovered_companies) == 1
    assert "| Company | Country | Commodity | Business Email | Business Phone | Website | Source |" in result.answer_markdown
    company = result.discovered_companies[0]
    assert company.buyer_activity_status.value != "active"
    assert len([e for e in company.evidences if e.field_name == "directory_reference"]) == 2
    assert any(e.is_conflicting and e.field_name == "business_email" for e in company.evidences)
    assert "Conflicting information" in result.answer_markdown
    assert set(fetched) == {home, contact}
    assert len([c for c in calls if c.tinyfish_only]) == 2
    assert "mailto:sales.trade@rice.example" not in result.answer_markdown
    assert "mailto:sales@rice.example" not in result.answer_markdown


def test_public_page_fetches_are_bounded_parallel_and_keep_input_order(monkeypatch) -> None:
    from threading import Barrier

    barrier = Barrier(2, timeout=2)
    provider = FetchProvider()
    monkeypatch.setattr("app.trade_ai.ask.providers.validate_fetch_batch", lambda urls, **kwargs: None)

    def fetched(url, _request):
        barrier.wait()
        return FetchUrlResult(url=url, ok=True, content="Synthetic public page")

    monkeypatch.setattr(provider, "_fetch_single", fetched)
    urls = ["https://first.example/about", "https://second.example/contact"]
    result = provider.fetch_batch(FetchRequest(urls=urls, discovery_only=True))
    assert [item.url for item in result.results] == urls


def test_authorized_directory_lookups_parallel_progress_and_timing(monkeypatch) -> None:
    import time
    from threading import Lock

    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import ASKBudgeConfig

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    for name in ("REGISTRY_API_BASE_URL", "REGISTRY_API_KEY", "REGISTRY_API_PATH"):
        monkeypatch.delenv(name, raising=False)
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", True)
    monkeypatch.setattr(settings, "ASK_DIRECTORY_SEARCH_ALLOWED_DOMAINS", "indiamart.com")
    names = ["Synthetic Alpha Foods", "Synthetic Beta Foods", "Synthetic Gamma Foods"]
    lock = Lock()
    active = {"count": 0, "peak": 0}

    class Search:
        def search(self, request):
            if not request.tinyfish_only:
                rows = []
            elif request.allowed_domains:
                rows = [SearchResultItem(title=f"{name} | IndiaMART",
                    url=f"https://indiamart.com/company/{i}", source_provider="tinyfish_search")
                    for i, name in enumerate(names)]
            else:
                with lock:
                    active["count"] += 1
                    active["peak"] = max(active["peak"], active["count"])
                time.sleep(0.2)
                with lock:
                    active["count"] -= 1
                name = next(name for name in names if name in request.query)
                if name == "Synthetic Gamma Foods":
                    return SearchResponse(query=request.query, provider_used="fixture", results=[],
                        degraded=True, upstream_errors=["Synthetic provider timeout"])
                rows = [SearchResultItem(title=name,
                    url=f"https://{name.split()[1].lower()}.example/about", source_provider="tinyfish_search")]
            return SearchResponse(query=request.query, provider_used="fixture", results=rows)

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                content=f"{name}\nUAE basmati rice importer from India",
                metadata={"title": name}) for url in request.urls
                for name in names if name.split()[1].lower() in url])

    request = ASKRunRequest(goal="Find 10 UAE basmati rice buyers with published business emails, phone numbers and official websites.",
        policy_mode="auto_local_first", web_consent=True, directory_search_consent=True,
        budget=ASKBudgeConfig(max_records=10, max_fetch_urls=5))
    engine = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch())
    measurements = []
    for workers in (1, 2):
        active["peak"] = 0
        monkeypatch.setattr(settings, "TINYFISH_MAX_PARALLEL_SEARCHES", workers)
        start = time.perf_counter()
        result = engine.run(request.model_copy(deep=True))
        measurements.append(time.perf_counter() - start)
        assert len(result.discovered_companies) == 2, (
            result.limitations,
            [(r.url, r.title) for r in result.search_results],
            [(r.url, r.content) for r in result.fetch_results],
        )
        assert result.usage_summary["search_attempts"] == 5
        assert result.usage_summary["successful_searches"] == 3
        assert result.usage_summary["provider_errors"] == 1
        assert result.usage_summary["first_result_seconds"] is not None
        assert any(e.payload.get("phase") == "evidence_supported_lead" for e in result.events)
        assert "Not publicly available" in result.answer_markdown
        assert active["peak"] == workers
    print(f"Synthetic directory lookups, one worker {measurements[0]:.3f}s, two workers {measurements[1]:.3f}s")


def test_directory_title_match_is_only_a_name_match() -> None:
    assert directory_name_matches("Example Rice", "Example Rice | IndiaMART")
    assert not directory_name_matches("Example Rice", "Other Example Ricehouse")
    assert not directory_name_matches("Rice", "Rice exporters")


def test_natural_language_constraints_and_clarification() -> None:
    from datetime import date

    from app.trade_ai.ask.ollama_client import DeterministicASKPlanner, parse_search_requirements

    parsed = parse_search_requirements(
        "Find Indian turmeric suppliers with MOQ below 10 tonnes and price below USD 1,200/tonne",
        today=date(2026, 12, 23),
    )
    assert parsed["commodity"] == "turmeric"
    assert parsed["role"] == "supplier"
    assert parsed["moq"] == {"value": 10, "unit": "tonnes", "operator": "below"}
    assert parsed["price"]["value"] == 1200
    assert parsed["price"]["currency"] == "USD"
    minimum = parse_search_requirements("Find rice suppliers with minimum order quantity above 10 tonnes")
    assert minimum["moq"]["operator"] == "above" and "quantity" not in minimum
    assert parse_search_requirements("Show recent Saudi Arabian rice buying requirements",
        today=date(2026, 12, 23))["published_from"] == "2026-11-24"
    plan = DeterministicASKPlanner.parse_goal("Find UAE rice importers with public business emails")
    assert plan["role_target"] == "buyer" and plan["target_country"] == "AE"
    assert not plan["wants_email_draft"]

    result = ASKOrchestrator().run(ASKRunRequest(
        goal="Find suppliers with price below 800", policy_mode="local_only"))
    assert "currency and price basis" in result.answer_markdown
    result = ASKOrchestrator().run(ASKRunRequest(
        goal="Find rice suppliers with price below $800/tonne", policy_mode="local_only"))
    assert "dollar currency" in result.answer_markdown


def test_shortlist_comparison_keeps_currency_and_unit_basis() -> None:
    import json

    from app.services.ask_listings import listing_summary

    rows = [
        {"listing": "A", "origin": "IN", "moq": "5", "unit": "tonnes",
         "price_display": "USD 800/tonne", "demo": True, "company_verification": "pending", "updated_at": "2026-01-01"},
        {"listing": "B", "origin": "IN", "moq": "1000", "unit": "kg",
         "price_display": "USD 0.7/kg", "demo": True, "company_verification": "pending", "updated_at": "2026-01-01"},
        {"listing": "C", "origin": "IN", "moq": None, "unit": None,
         "price_display": "INR 500/tonne", "demo": True, "company_verification": "pending", "updated_at": "2026-01-01"},
    ]
    table = listing_summary(json.dumps(rows), "Compare my shortlisted suppliers by price and MOQ")
    assert table.index("| B ") < table.index("| A ")
    assert "INR 500/tonne" in table and "USD 0.7/kg" in table
    assert "Not provided" in table


def test_recent_saudi_notices_and_followup_use_original_evidence(monkeypatch) -> None:
    from datetime import UTC, datetime, timedelta

    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import ASKBudgeConfig

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    now = datetime.now(UTC)
    pages = []
    for index, age in enumerate((1, 60)):
        url = f"https://saudi.example/rfq/{index + 1}"
        pages.append(FetchUrlResult(url=url, final_url=url, ok=True, retrieved_at=now,
            metadata={"title": "Request for Quotation", "canonical_url": url},
            content=f"Buyer: Synthetic Saudi Buyer {index + 1}\nBuyer country: Saudi Arabia\n"
                    "Buyer website: https://saudi.example\nCommodity: Rice\n"
                    f"Published date: {(now.date() - timedelta(days=age)).isoformat()}\n"
                    f"Closing date: {(now.date() + timedelta(days=7)).isoformat()}\n"
                    f"RFQ number: TEST-{index + 1}\nStatus: Open"))

    class Search:
        def search(self, request):
            assert "Saudi" in request.public_query
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Request for Quotation", url=p.url, source_provider="fixture") for p in pages])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[p for p in pages if p.url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Show recent Saudi Arabian rice buying requirements", policy_mode="auto_local_first",
        web_consent=True, budget=ASKBudgeConfig(max_records=10, max_fetch_urls=10)))
    assert len(result.buying_requirements) == 1
    assert result.buying_requirements[0]["status"] == "active"

    all_result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Show Saudi Arabian rice buying requirements", policy_mode="auto_local_first",
        web_consent=True, budget=ASKBudgeConfig(max_records=10, max_fetch_urls=10)))
    assert len(all_result.buying_requirements) == 2

    class NoNetwork:
        def search(self, request):
            raise AssertionError("Follow-up must reuse saved notices")

        def fetch_batch(self, request):
            raise AssertionError("Follow-up must reuse saved notices")

    followup = ASKOrchestrator(search_provider=NoNetwork(), fetch_provider=NoNetwork()).run(ASKRunRequest(
        goal="Compare the first three", previous_question="Show recent Saudi Arabian rice buying requirements",
        prior_buying_requirements=result.buying_requirements,
        prior_search_requirements=result.search_requirements, policy_mode="local_only"))
    assert followup.buying_requirements[0]["source_url"] == pages[0].url
    recent = ASKOrchestrator(search_provider=NoNetwork(), fetch_provider=NoNetwork()).run(ASKRunRequest(
        goal="Show only recent requirements", previous_question="Show Saudi Arabian rice buying requirements",
        prior_buying_requirements=all_result.buying_requirements,
        prior_search_requirements=all_result.search_requirements, policy_mode="local_only"))
    assert len(recent.buying_requirements) == 1
    assert recent.buying_requirements[0]["source_url"] == pages[0].url


def test_commercial_filters_require_published_terms_and_convert_mass(monkeypatch) -> None:
    from datetime import UTC, datetime

    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import ASKBudgeConfig

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    rows = [("Alpha", "MOQ: 9 tonnes\nPrice: USD 700/tonne"),
            ("Beta", "MOQ: 10 tonnes\nPrice: USD 700/tonne"),
            ("Gamma", "MOQ: 3000 kg\nPrice: USD 0.75/kg"),
            ("Delta", "MOQ: 2 tonnes\nPrice: INR 500/tonne"),
            ("Zeta", "MOQ: 2 tonnes\nPrice: USD 900/tonne"),
            ("Epsilon", "MOQ: 1 tonne")]
    now = datetime.now(UTC)
    pages = [FetchUrlResult(url=f"https://{name.lower()}.example/about", ok=True, retrieved_at=now,
        metadata={"title": f"Synthetic {name}"},
        content=f"Synthetic {name}\nIndia turmeric supplier\n{terms}") for name, terms in rows]

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title=p.metadata["title"], url=p.url, source_provider="fixture") for p in pages])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[p for p in pages if p.url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find Indian turmeric suppliers with MOQ below 10 tonnes and price below USD 800/tonne",
        mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True,
        budget=ASKBudgeConfig(max_records=10, max_fetch_urls=10)))
    assert {c.legal_name for c in result.discovered_companies} == {"Synthetic Alpha", "Synthetic Gamma"}
    assert all(any(e.field_name == "price" for e in c.evidences) for c in result.discovered_companies)
    assert "Search filters" in result.answer_markdown
    attempts = []
    def failing_model(*args):
        attempts.append(True)
        raise TimeoutError("synthetic timeout")

    failed = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch(),
                             selected_completion=failing_model).run(ASKRunRequest(
        goal="Find Indian turmeric suppliers with MOQ below 10 tonnes and price below USD 800/tonne",
        mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True,
        selected_provider="ollama", selected_model="synthetic",
        budget=ASKBudgeConfig(max_records=10, max_fetch_urls=10)))
    assert attempts
    assert {c.legal_name for c in failed.discovered_companies} == {"Synthetic Alpha", "Synthetic Gamma"}
    assert any("Model ordering unavailable" in warning for warning in failed.limitations)


def test_refinements_use_saved_order_and_never_fetch() -> None:
    from app.trade_ai.ask.schemas import DiscoveredCompanyProfile

    class NoNetwork:
        def search(self, request):
            raise AssertionError("Refinement must use saved evidence")

        def fetch_batch(self, request):
            raise AssertionError("Refinement must use saved evidence")

    companies = [DiscoveredCompanyProfile(legal_name=name, country_code=country, company_type="buyer")
                 for name, country in [("First", "AE"), ("Second", "SA"), ("Third", "AE"), ("Fourth", "AE")]]
    engine = ASKOrchestrator(search_provider=NoNetwork(), fetch_provider=NoNetwork())
    common = dict(previous_question="Find rice buyers", prior_companies=companies,
                  prior_search_requirements={"commodity": "rice", "role": "buyer"}, policy_mode="auto_local_first")
    refined = engine.run(ASKRunRequest(goal="Only UAE companies", **common))
    assert [c.legal_name for c in refined.discovered_companies] == ["First", "Third", "Fourth"]
    compared = engine.run(ASKRunRequest(goal="Compare the first three", **common))
    assert [c.legal_name for c in compared.discovered_companies] == ["First", "Second", "Third"]


def test_five_turn_basmati_followup_preserves_evidence_and_excludes_previous_leads(monkeypatch) -> None:
    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import ASKBudgeConfig

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False)
    names = ["Synthetic Alpha", "Synthetic Beta", "Synthetic Gamma", "Synthetic Unverified",
             "Synthetic Delta", "Synthetic Epsilon", "Synthetic Zeta"]
    urls = {name: f"https://{name.split()[1].lower()}.example/about" for name in names}

    class Search:
        def search(self, request):
            selected = names[:4] if "more" not in request.query.lower() else [names[0], *names[4:]]
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title=name, url=urls[name], source_provider="fixture") for name in selected])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                content=f"{name}\nUAE basmati rice importer from India\nSales: sales@{name.split()[1].lower()}.example\nPhone: +971 50 123 4567",
                metadata={"title": name}) for url in request.urls for name in names if urls[name] == url])

    engine = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch(),
        official_company_website=lambda name, url: name != "Synthetic Unverified" and urls.get(name) == url)
    budget = ASKBudgeConfig(max_records=10, max_fetch_urls=10)
    first = engine.run(ASKRunRequest(goal="Find UAE basmati rice buyers.", mode=ASKMode.RESEARCH,
        policy_mode="auto_local_first", web_consent=True, budget=budget))
    assert len(first.discovered_companies) == 4
    common = {"policy_mode": "auto_local_first", "budget": budget}
    contacts = engine.run(ASKRunRequest(goal="Show their business emails and phone numbers.",
        previous_question="Find UAE basmati rice buyers.", prior_companies=first.discovered_companies,
        prior_search_requirements=first.search_requirements, **common))
    assert len(contacts.discovered_companies) == 4
    assert "[sales@alpha.example](mailto:sales@alpha.example)" in contacts.answer_markdown
    assert urls["Synthetic Alpha"] in contacts.answer_markdown
    official = engine.run(ASKRunRequest(goal="Only show companies with official websites.",
        previous_question="Show their business emails and phone numbers.\nFind UAE basmati rice buyers.",
        prior_companies=contacts.discovered_companies, prior_search_requirements=contacts.search_requirements,
        **common))
    assert len(official.discovered_companies) == 3
    assert all(c.website_verified for c in official.discovered_companies)
    more = engine.run(ASKRunRequest(goal="Find 5 more without duplicates.",
        previous_question="Only show companies with official websites.\nFind UAE basmati rice buyers.",
        prior_companies=first.discovered_companies, prior_search_requirements=official.search_requirements,
        web_consent=True, **common))
    assert {c.legal_name for c in more.discovered_companies} == set(names[4:])
    assert "Previous search context applied" in more.answer_markdown
    compared = engine.run(ASKRunRequest(goal="Compare the first three companies.",
        previous_question="Find 5 more without duplicates.",
        prior_companies=more.discovered_companies, prior_search_requirements=more.search_requirements, **common))
    assert len(compared.discovered_companies) == 3
    assert compared.search_requirements["commodity"] == "basmati rice"
    assert compared.search_requirements["country"] == "AE"
    assert all(any(e.source_url == urls[c.legal_name] for e in c.evidences)
               for c in compared.discovered_companies)


def test_saved_sourcing_preferences_fill_missing_search_details_without_inventing_contacts(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    urls = ["https://withcontact.example/about", "https://withoutcontact.example/about"]
    queries = []

    class Search:
        def search(self, request):
            queries.append(request.public_query)
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Synthetic Rice Company", url=url, source_provider="fixture") for url in urls])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                content="Synthetic Rice Company\nUAE basmati rice importer from India" +
                        ("\nSales: sales@withcontact.example" if "withcontact" in url else ""),
                metadata={"title": "Synthetic Rice Company"}) for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find buyers", mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True,
        sourcing_preferences={"preferred_commodity": "basmati rice", "target_country": "AE",
                             "minimum_quantity": "10 mt", "preferred_currency": "USD",
                             "required_business_contacts": "email"}))
    assert len(result.discovered_companies) == 1
    assert result.discovered_companies[0].website == urls[0]
    assert result.search_requirements["quantity"]["value"] == 10
    assert "Saved sourcing preferences applied" in result.answer_markdown
    assert queries and "basmati rice" in queries[0]
    assert "United Arab Emirates" in queries[0]


def test_supplier_followups_keep_india_uae_lane_and_filter_sourced_moq(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False)
    names = ["Synthetic A Rice", "Synthetic B Rice", "Synthetic C Rice"]
    urls = {name: f"https://supplier-{i}.example/about" for i, name in enumerate(names)}

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title=name, url=urls[name], source_provider="fixture") for name in names])

    class Fetch:
        def fetch_batch(self, request):
            pages = []
            for url in request.urls:
                name = next(n for n in names if urls[n] == url)
                index = names.index(name)
                pages.append(FetchUrlResult(url=url, ok=True, metadata={"title": name},
                    content=(f"{name}\nIndia-based basmati rice exporter supplying to UAE\nMOQ: {5 + 7 * index} mt\n"
                             "Price: USD 1100 per mt\n" +
                             (f"Sales: sales@supplier-{index}.example\nPhone: +91 98765 43210" if index < 2 else ""))))
            return FetchResponse(results=pages)

    engine = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch(),
        official_company_website=lambda name, url: urls.get(name) == url)
    common = {"policy_mode": "auto_local_first", "web_consent": True}
    first = engine.run(ASKRunRequest(goal=("Find 10 Indian basmati rice exporters supplying UAE, "
        "with published business emails, phones and websites."), mode=ASKMode.RESEARCH, **common))
    assert len(first.discovered_companies) == 2, (first.answer_markdown, first.search_requirements)
    assert "| MOQ | Price |" in first.answer_markdown
    assert "USD 1100 per mt" in first.answer_markdown
    assert all(c.legal_name != names[2] for c in first.discovered_companies)
    only_india = engine.run(ASKRunRequest(goal="Show only Indian exporters.",
        previous_question="Find Indian basmati rice exporters supplying UAE.",
        prior_companies=first.discovered_companies, prior_search_requirements=first.search_requirements,
        policy_mode="local_only"))
    assert only_india.search_requirements["country"] == "IN"
    assert only_india.search_requirements["destination"] == "AE"
    moq = engine.run(ASKRunRequest(goal="Find suppliers below 10 tonnes MOQ.",
        previous_question="Show only Indian exporters.", prior_companies=only_india.discovered_companies,
        prior_search_requirements=only_india.search_requirements, policy_mode="local_only"))
    assert moq.search_requirements["moq"]["operator"] == "below"
    assert [c.legal_name for c in moq.discovered_companies] == [names[0]]
    compared = engine.run(ASKRunRequest(goal="Compare the first three suppliers.",
        previous_question="Find suppliers below 10 tonnes MOQ.", prior_companies=first.discovered_companies,
        prior_search_requirements=first.search_requirements, policy_mode="local_only"))
    assert len(compared.discovered_companies) == 2
    assert all(c.evidences for c in compared.discovered_companies)


def test_query_aware_lead_ranking_uses_evidence_and_deduplicates() -> None:
    from datetime import UTC, datetime, timedelta

    from app.trade_ai.ask.orchestrator import _deduplicate_company_profiles, _rank_company_profiles
    from app.trade_ai.ask.schemas import DiscoveredCompanyProfile, FieldEvidence

    now = datetime.now(UTC)

    def company(name, host, country, product, lane=False, age=0):
        url = f"https://{host}.example/about"
        def evidence(field, value, excerpt):
            return FieldEvidence(field_name=field, field_value=value, source_url=url,
                source_type="public_web", provider_name="fixture", excerpt=excerpt,
                record_period=(now - timedelta(days=age)).date().isoformat(), retrieved_at=now)
        items = [evidence("country_code", country, country), evidence("product", product, product)]
        if lane:
            items.append(evidence("trade_lane", "IN", product + " from India"))
        return DiscoveredCompanyProfile(legal_name=name, website=url, country_code=country,
            company_type="buyer", evidences=items)

    exact = company("Synthetic Alpha Rice", "alpha", "AE", "UAE basmati rice importer", True)
    duplicate = company("Synthetic Alpha Rice", "alpha-alt", "AE", "UAE basmati rice importer", True)
    stale = company("Synthetic Beta Rice", "beta", "AE", "UAE basmati rice importer", age=400)
    wrong = company("Synthetic Gamma Rice", "gamma", "GB", "UK rice importer")
    same_name_elsewhere = company("Synthetic Alpha Rice", "alpha-gb", "GB", "UK rice importer")
    merged = _deduplicate_company_profiles([wrong, stale, exact, duplicate, same_name_elsewhere])
    assert len(merged) == 4
    ranked = _rank_company_profiles(merged, commodity="basmati rice", countries=["AE"], origin="IN")
    assert ranked[0].legal_name == "Synthetic Alpha Rice"
    assert ranked[0].country_code == "AE"
    assert ranked[0].lead_score.trade_lane_score == 1
    assert ranked[1].legal_name == "Synthetic Beta Rice"
    assert any("180 days" in warning for warning in ranked[1].lead_score.match_warnings)
    assert ranked[-1].lead_score.product_relevance_score == 0


def test_requested_rice_search_ranks_open_notice_without_inventing_contacts(monkeypatch) -> None:
    from datetime import UTC, datetime, timedelta

    from app.core.config import get_settings
    from app.trade_ai.ask.schemas import ASKBudgeConfig

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    now = datetime.now(UTC)
    alpha = "https://alpha.example/about"
    beta = "https://beta.example/about"
    notice = "https://alpha.example/rfq/1"
    pages = [
        FetchUrlResult(url=beta, ok=True, retrieved_at=now,
            metadata={"title": "Synthetic Beta Foods", "published_at": "2020-01-01"},
            content="Synthetic Beta Foods\nUAE basmati rice importer\nSales: sales@beta.example"),
        FetchUrlResult(url=alpha, ok=True, retrieved_at=now,
            metadata={"title": "Synthetic Alpha Foods"},
            content="Synthetic Alpha Foods\nUAE basmati rice importer from India\n"
                    "Sales: sales@alpha.example\nPhone: +971 50 123 4567"),
        FetchUrlResult(url=notice, ok=True, retrieved_at=now,
            metadata={"title": "Request for Quotation", "canonical_url": notice},
            content="Buyer: Synthetic Alpha Foods\nBuyer country: UAE\n"
                    "Buyer website: https://alpha.example\nCommodity: Basmati rice\n"
                    f"Published date: {(now.date() - timedelta(days=1)).isoformat()}\n"
                    f"Closing date: {(now.date() + timedelta(days=7)).isoformat()}\n"
                    "RFQ number: TEST-001\nStatus: Open"),
    ]

    class Search:
        def search(self, request):
            assert "basmati rice" in request.public_query
            assert "United Arab Emirates" in request.public_query
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Synthetic Beta Foods", url=beta, source_provider="fixture"),
                SearchResultItem(title="Synthetic Alpha Foods", url=alpha, source_provider="fixture"),
                SearchResultItem(title="Request for Quotation", url=notice, source_provider="fixture"),
            ])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[p for p in pages if p.url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch(),
        official_company_website=lambda name, url: url == alpha).run(ASKRunRequest(
        goal="Find the 10 most relevant UAE buyers for Indian basmati rice with published business contacts.",
        mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True,
        budget=ASKBudgeConfig(max_records=10, max_fetch_urls=10)))
    assert len(result.discovered_companies) == 2
    first, second = result.discovered_companies
    assert first.legal_name == "Synthetic Alpha Foods"
    assert first.buyer_activity_status.value == "active"
    assert first.documented_rfq["source_url"] == notice
    assert second.buyer_activity_status.value != "active"
    assert first.lead_score.overall_score > second.lead_score.overall_score
    assert "sales@alpha.example" in result.answer_markdown
    assert "Why it matches" in result.answer_markdown
    assert "Current purchasing demand is unconfirmed" in second.lead_score.explanation


def test_buyer_answer_cites_each_published_contact_and_reuses_authorized_pages(monkeypatch) -> None:
    from datetime import UTC, datetime

    from app.core.config import get_settings

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    checked = datetime.now(UTC)
    home = "https://rice.example/about"
    contact = "https://rice.example/contact"
    pages = [
        FetchUrlResult(url=home, final_url=home, ok=True, retrieved_at=checked,
            content="Synthetic Rice Buyer\nUAE basmati rice importer from India",
            metadata={"title": "Synthetic Rice Buyer", "published_at": "2026-12-01"}, links=[contact]),
        FetchUrlResult(url=contact, final_url=contact, ok=True, retrieved_at=checked,
            content="Sales: sales@rice.example\nPhone: +971 50 123 4567\nOther: info@unrelated.example",
            metadata={"title": "Contact", "published_at": "2026-11-01"}),
    ]

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Synthetic Rice Buyer", url=home, source_provider="fixture")])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[p for p in pages if p.url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find UAE buyers for Indian basmati rice with published business emails and phone numbers.",
        commodity="basmati rice", country="AE", origin_country="IN", mode=ASKMode.RESEARCH,
        policy_mode="auto_local_first", web_consent=True))
    company = result.discovered_companies[0]
    proof = {e.field_name: e for e in company.evidences if e.field_name.startswith("business_")}
    assert proof["business_email"].source_url == contact
    assert proof["business_phone"].source_url == contact
    assert proof["business_email"].record_period == "2026-11-01"
    assert "sales@rice.example" in proof["business_email"].excerpt
    assert "info@unrelated.example" not in result.answer_markdown
    assert f"[sales@rice.example](mailto:sales@rice.example) [source]({contact})" in result.answer_markdown

    class NoNetwork:
        def search(self, request):
            raise AssertionError("Follow-up must not search")
        def fetch_batch(self, request):
            raise AssertionError("Follow-up must not fetch")

    followup = ASKOrchestrator(search_provider=NoNetwork(), fetch_provider=NoNetwork()).run(ASKRunRequest(
        goal="What are their phone numbers?", previous_question="Find UAE buyers for Indian basmati rice",
        prior_public_pages=pages, policy_mode="local_only"))
    assert f"[+971501234567](tel:+971501234567) [source]({contact})" in followup.answer_markdown
    assert followup.discovered_companies[0].contacts[0].retrieved_at == checked


def test_tinyfish_respects_domain_restrictions(monkeypatch) -> None:
    from app.trade_ai.ask.schemas import SearchRequest

    client = TinyFishClient(api_key="synthetic", enabled=True)
    monkeypatch.setattr(client, "_request", lambda *args, **kwargs: {"results": [
        {"url": "https://allowed.example/company", "title": "Allowed"},
        {"url": "https://blocked.allowed.example/company", "title": "Blocked"},
        {"url": "https://allowed.example.evil.test/company", "title": "Impostor"},
        {"url": "file:///etc/passwd", "title": "Invalid"},
    ]})
    result = client.search(SearchRequest(query="rice", allowed_domains=["allowed.example"],
                                         blocked_domains=["blocked.allowed.example"]))
    assert [r.title for r in result.results] == ["Allowed"]


def test_public_sourcing_statement_does_not_confirm_demand(monkeypatch) -> None:
    from datetime import UTC, datetime

    from app.core.config import get_settings

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    checked = datetime(2025, 1, 1, tzinfo=UTC)

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Example Rice | IndiaMART", url="https://www.indiamart.com/example",
                                 source_provider="directory_reference:IndiaMART"),
                SearchResultItem(title="Example Rice", url="https://rice.example/about", source_provider="fixture"),
            ])

    class Fetch:
        def fetch_batch(self, request):
            assert all("indiamart.com" not in url for url in request.urls)
            return FetchResponse(results=[FetchUrlResult(
                url=url, ok=True, content="Example Rice\nUAE basmati rice importer\nWe are currently buying basmati rice",
                metadata={"title": "Example Rice", "published_date": "2020-02-03"}, retrieved_at=checked,
            ) for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(
        ASKRunRequest(goal="Find UAE buyers for Indian basmati rice", mode=ASKMode.RESEARCH,
                      policy_mode="auto_local_first", web_consent=True)
    )
    lead = result.discovered_companies[0]
    assert lead.buyer_activity_status.value == "potential"
    assert lead.documented_rfq is None
    assert any(e.field_name == "buyer_intent" for e in lead.evidences)
    assert any(e.field_name == "directory_reference" and e.verification_status == "unverified"
               for e in lead.evidences)
    assert any(e.field_name == "product" and e.retrieved_at == checked and e.record_period == "2020-02-03"
               for e in lead.evidences)


def test_supplier_search_uses_origin_and_preserves_lane_evidence(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)

    class Search:
        def search(self, request):
            assert request.country == "IN"
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Example Rice", url="https://rice.example/about", source_provider="fixture")
            ])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(
                url=url, ok=True, content="Example Rice\nIndia basmati rice exporter to UAE",
                metadata={"title": "Example Rice"},
            ) for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Find basmati rice suppliers in India for UAE", mode=ASKMode.RESEARCH,
        commodity="basmati rice", country="AE", origin_country="IN",
        policy_mode="auto_local_first", web_consent=True,
    ))
    lead = result.discovered_companies[0]
    assert lead.country_code == "IN"
    assert lead.origin_countries == ["IN"]
    assert lead.destination_countries == ["AE"]
    assert any(e.field_name == "trade_lane" for e in lead.evidences)


def test_directory_references_are_not_company_pages() -> None:
    assert len(DIRECTORY_SOURCES) == 10
    for source in DIRECTORY_SOURCES:
        assert directory_source("https://www." + source.domain) == source
        assert _is_non_company_source(source.directory_url)
        assert not directory_source("https://" + source.domain + ".example")


def test_contacts_require_public_business_labels_and_matching_domain() -> None:
    text = (
        "Sales: sales@rice.example\nPersonal: person@rice.example\n"
        "Other: info@elsewhere.example\nOrder number 1234567890\n"
        "Phone: +971 50 123 4567\nWhatsApp: +971 55 123 4567"
    )
    contacts = _extract_contacts_from_text(text, "https://rice.example/contact")
    assert {(c.contact_type, c.normalized_value) for c in contacts} == {
        ("email", "sales@rice.example"), ("phone", "+971501234567"), ("whatsapp", "+971551234567"),
    }
    assert not any(c.is_published_official for c in contacts)


def test_product_and_country_require_observed_text() -> None:
    assert product_evidence("UAE wheat importer", "wheat", "buyer") == "UAE wheat importer"
    assert product_evidence("We sell rice in India", "wheat", "buyer") is None
    assert country_evidence("UAE wheat importer", "AE") == "AE"
    assert country_evidence("Wheat importer", "AE") is None
    assert country_evidence("Germany wheat importer", "DE") == "DE"
    assert trade_lane_evidence("UAE importer of Indian basmati rice", "basmati rice", "buyer", "IN")
    assert not trade_lane_evidence("UAE importer of basmati rice", "basmati rice", "buyer", "IN")
    assert trade_lane_evidence("Rice exporter to UAE", "rice", "supplier", "AE")
    assert product_evidence("We no longer import basmati rice", "basmati rice", "buyer") is None
    assert country_evidence("We are not based in UAE", "AE") is None


def test_discovery_never_fetches_directory(monkeypatch) -> None:
    provider = FetchProvider()
    monkeypatch.setattr(provider, "_fetch_single", lambda *args: (_ for _ in ()).throw(AssertionError()))
    result = provider.fetch_batch(FetchRequest(urls=["https://www.indiamart.com/example"], discovery_only=True))
    assert result.rejected_urls and not result.results[0].ok


def test_tinyfish_configuration_does_not_claim_connection() -> None:
    client = TinyFishClient(api_key="synthetic", enabled=True)
    client.optional_integrations_enabled = True
    assert client.status()["status"] == "configured_unverified"


def test_synthetic_discovery_links_same_site_contact_and_excludes_directory(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)

    class Search:
        def search(self, request):
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Directory", url="https://www.indiamart.com/rice", source_provider="fixture"),
                SearchResultItem(title="Example Rice", url="https://rice.example/about", source_provider="fixture"),
            ])

    class Fetch:
        def __init__(self):
            self.urls = []

        def fetch_batch(self, request):
            self.urls.extend(request.urls)
            pages = []
            for url in request.urls:
                if url.endswith("/about"):
                    pages.append(FetchUrlResult(url=url, ok=True, content="Example Rice\nUAE basmati rice importer",
                        metadata={"title": "Example Rice"}, links=["https://rice.example/contact"]))
                else:
                    pages.append(FetchUrlResult(url=url, ok=True, content="Sales: sales@rice.example\nPhone: +971 50 123 4567"))
            return FetchResponse(results=pages)

    fetch = Fetch()
    result = ASKOrchestrator(search_provider=Search(), fetch_provider=fetch).run(
        ASKRunRequest(goal="Find UAE buyers of Indian basmati rice with public business emails, phone numbers and source links.", mode=ASKMode.RESEARCH,
                      policy_mode="auto_local_first", web_consent=True)
    )
    assert fetch.urls == ["https://rice.example/about", "https://rice.example/contact"]
    assert len(result.discovered_companies) == 1
    lead = result.discovered_companies[0]
    assert lead.country_code == "AE"
    assert any(c.normalized_value == "sales@rice.example" for c in lead.contacts)
    assert lead.buyer_activity_status.value == "unknown"


def test_local_only_never_fetches_web() -> None:
    class Search:
        def search(self, request):
            assert not request.allow_web_search
            assert not request.allow_paid_integrations
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Example", url="https://rice.example/about", source_provider="fixture")
            ])

    class Fetch:
        def fetch_batch(self, request):
            raise AssertionError("Local Only must not fetch public pages")

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(
        ASKRunRequest(goal="Find UAE buyers for basmati rice", mode=ASKMode.RESEARCH,
                      policy_mode="local_only", web_consent=True)
    )
    assert not result.discovered_companies


def test_public_trade_research_uses_only_taxonomy_in_web_query(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    monkeypatch.setattr(settings, "ASK_ALLOW_PAID_PROVIDERS", False)
    queries = []

    class Search:
        def search(self, request):
            queries.append(request)
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Synthetic statistics", url="https://apeda.gov.in/example", source_provider="fixture")
            ])

    class Fetch:
        def fetch_batch(self, request):
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True,
                content="Synthetic basmati rice trade statistics are unavailable.") for url in request.urls])

    ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch()).run(ASKRunRequest(
        goal="Summarize basmati rice trade statistics for confidential ProjectSecret.",
        mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True))
    assert queries and queries[0].public_query
    assert "basmati" in queries[0].public_query.lower()
    assert "ProjectSecret" not in queries[0].public_query
    assert not queries[0].allow_paid_integrations


def test_official_contact_requires_profile_match_and_source_excerpt(monkeypatch) -> None:
    from app.core.config import get_settings
    from app.trade_ai.ask.orchestrator import supported_business_contact

    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "ASK_PUBLIC_WEB_ENABLED", True)
    monkeypatch.setattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
    home, contact = "https://rice.example/about", "https://rice.example/contact"
    sales, exports = "https://rice.example/sales", "https://rice.example/export"

    class Search:
        def search(self, request):
            assert "official company website" in request.public_query
            return SearchResponse(query=request.query, provider_used="fixture", results=[
                SearchResultItem(title="Synthetic Rice Buyer", url=home, source_provider="fixture")])

    class Fetch:
        def fetch_batch(self, request):
            pages = {
                home: "Synthetic Rice Buyer\nUAE basmati rice importer",
                contact: "Phone: +971 50 123 4567\nPrivate phone: +971 55 999 9999\nPersonal: info@rice.example",
                sales: "Sales: sales@rice.example",
                exports: "Exports: export@rice.example\nWhatsApp: +971 52 123 4567",
            }
            return FetchResponse(results=[FetchUrlResult(url=url, ok=True, content=pages[url],
                metadata={"title": "Synthetic Rice Buyer"},
                links=[contact, sales, exports] if url == home else []) for url in request.urls])

    result = ASKOrchestrator(search_provider=Search(), fetch_provider=Fetch(),
        official_company_website=lambda name, url: name == "Synthetic Rice Buyer" and url == home).run(
        ASKRunRequest(goal="Find UAE basmati rice importers with public business emails, phone numbers and official websites.",
                      mode=ASKMode.RESEARCH, policy_mode="auto_local_first", web_consent=True))
    company = result.discovered_companies[0]
    assert {c.normalized_value for c in company.contacts} == {
        "sales@rice.example", "export@rice.example", "+971501234567", "+971521234567"}
    assert {c.label for c in company.contacts if c.contact_type == "email"} == {"sales", "trade"}
    assert any(c.contact_type == "whatsapp" and c.source_url == exports for c in company.contacts)
    assert all(c.is_published_official for c in company.contacts)
    assert all(supported_business_contact(c, company.evidences, company.legal_name) for c in company.contacts)
    assert not supported_business_contact(company.contacts[0], [], company.legal_name)
    assert all("+971 55 999 9999" not in p.content and "info@rice.example" not in p.content for p in result.fetch_results)
    assert not _extract_contacts_from_text("Sales: sales@indiamart.com", "https://www.indiamart.com/contact")
