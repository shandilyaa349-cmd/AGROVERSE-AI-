"""Tests for the backend-only evidence-backed outreach research slice."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.security import get_current_auth, get_rls_db
from app.main import app as production_app
from app.outreach_crm.research_router import get_outreach_research_service, router
from app.outreach_crm.research_schemas import (
    ContactResearchRequest,
    ContactResearchState,
    ProspectResearchRequest,
    ProspectResearchResponse,
    ResearchRole,
)
from app.outreach_crm.research_service import OutreachResearchService
from app.trade_ai.ask.schemas import (
    FetchResponse,
    FetchUrlResult,
    RegistryCheckResult,
    SearchResponse,
    SearchResultItem,
)


class FakeSearchProvider:
    def __init__(self, response: SearchResponse) -> None:
        self.response = response
        self.requests = []

    def search(self, request):
        self.requests.append(request)
        return self.response


class FakeFetchProvider:
    def __init__(self, response: FetchResponse) -> None:
        self.response = response
        self.requests = []

    def fetch_batch(self, request):
        self.requests.append(request)
        return self.response


class FakeRegistryProvider:
    def __init__(self) -> None:
        self.calls = []

    def check_registry(self, **kwargs):
        self.calls.append(kwargs)
        return RegistryCheckResult(
            registry_type=kwargs["registry_type"],
            jurisdiction=kwargs["country_code"],
            status="restricted_manual",
            source_url="https://registry.example/",
            limitations="Manual review required.",
        )


def _request(**overrides):
    values = {
        "query": "importers for mango",
        "commodity": "mango",
        "country": "AE",
        "role": ResearchRole.BUYER,
    }
    values.update(overrides)
    return ProspectResearchRequest(**values)


def test_research_is_agriculture_gated_and_normalizes_scope() -> None:
    with pytest.raises(ValueError):
        ProspectResearchRequest(query="buyers", commodity="smartphones")

    request = ProspectResearchRequest(query="buyers", hs_code="100630", role=ResearchRole.BUYER)
    assert request.resolved_category() == "grains_rice"
    assert request.search_query().endswith("buyer agriculture")


def test_discovery_returns_only_fetched_company_pages_and_explicit_unknowns() -> None:
    search = FakeSearchProvider(
        SearchResponse(
            query="mango",
            provider_used="fake-search",
            results=[
                SearchResultItem(
                    title="Mango Imports LLC | Contact",
                    url="https://mango-imports.example/contact",
                    snippet="We source fresh mangoes.",
                    source_provider="fake-search",
                ),
                SearchResultItem(
                    title="FAOSTAT",
                    url="https://www.fao.org/faostat/",
                    snippet="Aggregate data",
                    source_provider="fake-search",
                ),
            ],
        )
    )
    fetch = FakeFetchProvider(
        FetchResponse(
            results=[
                FetchUrlResult(
                    url="https://mango-imports.example/contact",
                    final_url="https://mango-imports.example/contact",
                    ok=True,
                    content="Mango Imports LLC is currently sourcing mangoes. Contact buying@mango-imports.example.",
                    metadata={"title": "Mango Imports LLC | Contact"},
                )
            ]
        )
    )
    registry = FakeRegistryProvider()
    service = OutreachResearchService(
        search_provider=search,
        fetch_provider=fetch,
        registry_provider=registry,
    )

    response = service.discover(_request())

    assert len(response.prospects) == 1
    prospect = response.prospects[0]
    assert prospect.name == "Mango Imports LLC"
    assert prospect.category == "fruits_nuts"
    assert prospect.contact_state == ContactResearchState.OBSERVED_UNVERIFIED
    assert prospect.contacts[0].normalized_value == "buying@mango-imports.example"
    assert prospect.contacts[0].mx_checked is False
    assert prospect.contacts[0].is_published_official is True
    assert "primary_phone" in prospect.null_reasons
    assert prospect.null_reasons["registry_id"].value == "not_yet_checked"
    assert registry.calls == []
    assert any("ownership" in limitation.lower() for limitation in prospect.limitations)


def test_discovery_does_not_assert_a_prospect_when_fetch_fails() -> None:
    service = OutreachResearchService(
        search_provider=FakeSearchProvider(
            SearchResponse(
                query="rice",
                provider_used="fake-search",
                results=[
                    SearchResultItem(
                        title="Rice Buyer",
                        url="https://buyer.example/",
                        source_provider="fake-search",
                    )
                ],
            )
        ),
        fetch_provider=FakeFetchProvider(
            FetchResponse(
                results=[
                    FetchUrlResult(
                        url="https://buyer.example/",
                        ok=False,
                        error="upstream unavailable",
                    )
                ]
            )
        ),
    )

    response = service.discover(_request(commodity="rice"))

    assert response.prospects == []
    assert any("fetch failed" in limitation.lower() for limitation in response.limitations)


def test_contact_research_keeps_unknowns_and_never_promotes_ownership() -> None:
    service = OutreachResearchService(
        fetch_provider=FakeFetchProvider(
            FetchResponse(
                results=[
                    FetchUrlResult(
                        url="https://buyer.example/contact",
                        final_url="https://buyer.example/contact",
                        ok=True,
                        content="For procurement, email procurement@buyer.example.",
                        metadata={"title": "Buyer contact"},
                    )
                ]
            )
        )
    )

    response = service.verify_contacts(
        ContactResearchRequest(website_url="https://buyer.example/contact")
    )

    assert response.contact_state == ContactResearchState.OBSERVED_UNVERIFIED
    assert response.contacts[0].normalized_value == "procurement@buyer.example"
    assert response.contacts[0].mx_checked is False
    assert response.contacts[0].notes.endswith("Ownership and deliverability are not proven.")
    assert "phone" in response.unknown_fields
    assert response.evidences[0].verification_status == "observed_unverified"


def test_contact_research_returns_unknown_when_page_has_no_contact() -> None:
    service = OutreachResearchService(
        fetch_provider=FakeFetchProvider(
            FetchResponse(
                results=[
                    FetchUrlResult(
                        url="https://buyer.example/about",
                        ok=True,
                        content="A public agriculture company page with no contact value.",
                    )
                ]
            )
        )
    )

    response = service.verify_contacts(
        ContactResearchRequest(website_url="https://buyer.example/about")
    )

    assert response.contact_state == ContactResearchState.UNKNOWN
    assert response.contacts == []
    assert response.unknown_fields == {"email": "not_found", "phone": "not_found"}
    assert any("fabricated" in limitation.lower() for limitation in response.limitations)


def test_research_routes_are_mounted_without_migration_or_frontend_changes() -> None:
    paths = production_app.openapi()["paths"]
    assert "/api/v1/outreach-research/prospects/discover" in paths
    assert "/api/v1/outreach-research/contacts/verify" in paths


def test_research_router_rejects_unauthenticated_requests() -> None:
    isolated = FastAPI()
    isolated.include_router(router, prefix="/api/v1")
    client = TestClient(isolated)
    response = client.post(
        "/api/v1/outreach-research/prospects/discover",
        json={"query": "rice buyers", "commodity": "rice"},
    )
    assert response.status_code == 401


def test_authenticated_discovery_route_delegates_to_research_service() -> None:
    isolated = FastAPI()
    isolated.include_router(router, prefix="/api/v1")

    class FakeDb:
        info = {}

        def in_transaction(self) -> bool:
            return False

        def commit(self) -> None:
            return None

    class FakeService:
        def discover(self, _payload):
            return ProspectResearchResponse(provider_used="fake-search")

        def persist_discovery(self, _db, *, organization_id, response):
            assert organization_id == org_id
            return response

    org_id = uuid4()
    isolated.dependency_overrides[get_current_auth] = lambda: SimpleNamespace(
        user_id=uuid4(), org_id=org_id, role="buyer"
    )
    isolated.dependency_overrides[get_rls_db] = FakeDb
    isolated.dependency_overrides[get_outreach_research_service] = FakeService

    response = TestClient(isolated).post(
        "/api/v1/outreach-research/prospects/discover",
        json={"query": "rice buyers", "commodity": "rice"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["provider_used"] == "fake-search"
