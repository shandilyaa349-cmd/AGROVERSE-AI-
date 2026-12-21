"""Evidence-first agricultural prospect discovery and contact research."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import (
    ContactObservation as ContactObservationRow,
)
from app.models import (
    DiscoveredCompany,
    EvidenceObservation,
    LeadScore,
    RegistryCheck,
)
from app.trade_ai.ask import FetchProvider, RegistryProvider, SearchProvider
from app.trade_ai.ask.orchestrator import (
    _extract_active_buyer_intent,
    _extract_contacts_from_text,
    _is_non_company_source,
    compute_lead_score,
)
from app.trade_ai.ask.schemas import (
    BuyerActivityStatus,
    CompanyVerificationState,
    ContactObservation,
    DiscoveredCompanyProfile,
    FetchRequest,
    FieldEvidence,
    NullFieldReason,
    RegistryCheckResult,
    SearchRequest,
)
from app.trade_ai.ask.sourcing_sources import country_evidence, product_evidence
from app.trade_ai.taxonomy import normalize_hs_digits

from .research_schemas import (
    ContactResearchRequest,
    ContactResearchResponse,
    ContactResearchState,
    ProspectResearchRequest,
    ProspectResearchResponse,
    ResearchProspect,
)

_GENERIC_TITLE_RE = re.compile(
    r"^(?:home|homepage|contact(?: us)?|about(?: us)?|login|sign in|search results?)$",
    re.IGNORECASE,
)


def _title_from_metadata(metadata: dict[str, Any], fallback: str) -> str:
    raw = str(
        metadata.get("company_name")
        or metadata.get("og:title")
        or metadata.get("title")
        or fallback
        or ""
    ).strip()
    title = re.split(r"\s+(?:\||·|•|—)\s+", raw, maxsplit=1)[0].strip()
    return title[:240]


def _usable_identity(name: str) -> bool:
    return len(name) >= 2 and not _GENERIC_TITLE_RE.fullmatch(name.strip())


def _dedupe_contacts(contacts: Iterable[ContactObservation]) -> list[ContactObservation]:
    seen: set[tuple[str, str]] = set()
    result: list[ContactObservation] = []
    for contact in contacts:
        key = (contact.contact_type, contact.normalized_value.lower())
        if key not in seen:
            seen.add(key)
            result.append(contact)
    return result


class OutreachResearchService:
    """Coordinates ASK search/fetch/registry contracts without sending email."""

    def __init__(
        self,
        *,
        search_provider: SearchProvider | None = None,
        fetch_provider: FetchProvider | None = None,
        registry_provider: RegistryProvider | None = None,
    ) -> None:
        self.search_provider = search_provider or SearchProvider()
        self.fetch_provider = fetch_provider or FetchProvider()
        self.registry_provider = registry_provider or RegistryProvider()

    def discover(self, request: ProspectResearchRequest) -> ProspectResearchResponse:
        """Return only page-backed agricultural prospects.

        Official trade/statistics portals remain source links, not company
        leads. A prospect requires a fetched page with an attributable name.
        Contacts are emitted only when text was observed on that page.
        """

        search = self.search_provider.search(
            SearchRequest(
                query=request.search_query(),
                allowed_domains=request.allowed_domains,
                blocked_domains=request.blocked_domains,
                country=request.country,
                limit=request.max_results,
            )
        )
        limitations = list(search.upstream_errors)
        if not request.fetch_pages:
            return ProspectResearchResponse(
                provider_used=search.provider_used,
                search_results=search.results,
                limitations=[
                    *limitations,
                    "fetch_pages=false: search results are source links only; no company prospect was asserted.",
                ],
                degraded=True,
            )

        company_results = [item for item in search.results if not _is_non_company_source(item.url)]
        if not company_results and search.results:
            limitations.append("Search returned official/statistical sources only; no company page was asserted.")
        fetched = (
            self.fetch_provider.fetch_batch(
                FetchRequest(
                    urls=[item.url for item in company_results[: request.max_results]],
                    format="markdown",
                    extract_links=True,
                    extract_metadata=True,
                    discovery_only=True,
                )
            )
            if company_results
            else None
        )

        search_by_url = {item.url: item for item in company_results}
        prospects: list[ResearchProspect] = []
        for result in fetched.results if fetched else []:
            if not result.ok:
                limitations.append(f"Fetch failed for {result.url}: {result.error or 'unknown error'}")
                continue

            page_url = result.final_url or result.url
            if _is_non_company_source(page_url):
                continue
            if request.commodity and not product_evidence(result.content, request.commodity, request.role.value):
                limitations.append(f"Skipped {page_url}: commodity and trading role were not supported by page text.")
                continue
            observed_country = country_evidence(result.content, request.country)
            source = search_by_url.get(result.url)
            name = _title_from_metadata(result.metadata, source.title if source else "")
            if not _usable_identity(name):
                limitations.append(f"Skipped {page_url}: no attributable company identity was found.")
                continue

            contacts = _dedupe_contacts(_extract_contacts_from_text(result.content, page_url))
            active_intent = _extract_active_buyer_intent(result.content)
            activity = BuyerActivityStatus.POTENTIAL if active_intent else BuyerActivityStatus.UNKNOWN
            category = request.resolved_category()
            hs_code = normalize_hs_digits(request.hs_code) if request.hs_code else None
            evidences = self._build_evidence(
                name=name,
                page_url=page_url,
                content=result.content,
                category=category,
                hs_code=hs_code,
                country=observed_country,
                contacts=contacts,
                active_intent=active_intent,
            )
            profile = self._build_ask_profile(
                name=name,
                page_url=page_url,
                country=observed_country,
                request=request,
                contacts=contacts,
                evidences=evidences,
                activity=activity,
                active_intent=active_intent,
            )

            registry_checks: list[RegistryCheckResult] = []
            if request.verify_registry:
                country = (request.country or "IN").upper()
                registry_type = (
                    "IEC" if country == "IN" else "UK_COMPANIES_HOUSE" if country == "GB" else "OTHER"
                )
                registry_checks.append(
                    self.registry_provider.check_registry(
                        registry_type=registry_type,
                        country_code=country,
                        company_name=name,
                    )
                )
                profile.registry_checks = registry_checks

            profile.lead_score = compute_lead_score(profile)
            verification_state = (
                CompanyVerificationState.REGISTRY_VERIFIED
                if any(check.status == "verified" for check in registry_checks)
                else CompanyVerificationState.EVIDENCE_SUPPORTED
            )
            prospects.append(
                ResearchProspect(
                    name=name,
                    website=page_url,
                    country_code=observed_country,
                    role=request.role,
                    category=category,
                    hs_code=hs_code,
                    buyer_activity_status=activity,
                    verification_state=verification_state,
                    contact_state=(
                        ContactResearchState.OBSERVED_UNVERIFIED
                        if contacts
                        else ContactResearchState.UNKNOWN
                    ),
                    contacts=contacts,
                    evidences=evidences,
                    registry_checks=registry_checks,
                    null_reasons=self._null_reasons(
                        contacts=contacts,
                        country=observed_country,
                        registry_checks=registry_checks,
                        active_intent=active_intent,
                    ),
                    lead_score=profile.lead_score,
                    limitations=[
                        "Contact ownership, consent, and deliverability are not proven by public-page observation.",
                        *(
                            ["Registry result requires independent review before use."]
                            if registry_checks and registry_checks[0].status != "verified"
                            else []
                        ),
                    ],
                )
            )

        return ProspectResearchResponse(
            provider_used=search.provider_used,
            prospects=prospects,
            search_results=search.results,
            limitations=limitations,
            degraded=search.degraded or bool(limitations and not prospects),
        )

    def verify_contacts(self, request: ContactResearchRequest) -> ContactResearchResponse:
        """Re-fetch explicit public pages and report only observed contacts."""

        urls = list(request.urls)
        if request.website_url and request.website_url not in urls:
            urls.insert(0, request.website_url)
        fetch = self.fetch_provider.fetch_batch(
            FetchRequest(urls=urls[:5], format="markdown", extract_metadata=True, discovery_only=True)
        )
        contacts: list[ContactObservation] = []
        evidences: list[FieldEvidence] = []
        limitations: list[str] = []
        for result in fetch.results:
            if not result.ok:
                limitations.append(f"Fetch failed for {result.url}: {result.error or 'unknown error'}")
                continue
            page_url = result.final_url or result.url
            if _is_non_company_source(page_url):
                continue
            page_contacts = _dedupe_contacts(_extract_contacts_from_text(result.content, page_url))
            contacts.extend(page_contacts)
            if page_contacts:
                evidences.append(
                    FieldEvidence(
                        field_name="published_contact",
                        field_value=[c.normalized_value for c in page_contacts],
                        source_url=page_url,
                        source_type="public_web",
                        provider_name="ask_fetch",
                        excerpt=result.content[:500],
                        verification_status="observed_unverified",
                        confidence_reason=(
                            "Contact was observed in fetched public-page text; ownership, consent, "
                            "and deliverability remain unverified."
                        ),
                        limitations="MX/domain checks are signals only and are not ownership proof.",
                    )
                )

        contacts = _dedupe_contacts(contacts)
        unknown_fields: dict[str, NullFieldReason] = {}
        if not any(contact.contact_type == "email" for contact in contacts):
            unknown_fields["email"] = NullFieldReason.NOT_FOUND
        if not any(contact.contact_type == "phone" for contact in contacts):
            unknown_fields["phone"] = NullFieldReason.NOT_FOUND
        if not evidences:
            limitations.append("No public contact was observed; no contact value was fabricated.")
        return ContactResearchResponse(
            company_id=request.company_id,
            fetched_urls=[result.url for result in fetch.results],
            contacts=contacts,
            evidences=evidences,
            contact_state=(
                ContactResearchState.OBSERVED_UNVERIFIED if contacts else ContactResearchState.UNKNOWN
            ),
            unknown_fields=unknown_fields,
            limitations=limitations,
        )

    @staticmethod
    def source_catalog() -> list[dict[str, Any]]:
        return RegistryProvider.list_sources()

    def persist_discovery(
        self,
        db: Session,
        *,
        organization_id: UUID,
        response: ProspectResearchResponse,
    ) -> ProspectResearchResponse:
        """Persist into existing ASK tables; this method adds no schema or migration."""

        for prospect in response.prospects:
            existing = (
                db.query(DiscoveredCompany)
                .filter(
                    DiscoveredCompany.organization_id == organization_id,
                    DiscoveredCompany.website == prospect.website,
                )
                .first()
                if prospect.website
                else None
            )
            company = existing or DiscoveredCompany(
                organization_id=organization_id,
                legal_name=prospect.name,
                country_code=(prospect.country_code or "XX")[:20],
            )
            company.legal_name = prospect.name
            company.website = prospect.website
            company.country_code = (prospect.country_code or "XX")[:20]
            company.company_type = prospect.role.value
            company.buyer_activity_status = prospect.buyer_activity_status.value
            company.categories_json = [prospect.category]
            company.hs_codes_json = [prospect.hs_code] if prospect.hs_code else []
            company.verification_state = prospect.verification_state.value
            company.approval_status = "private_research"
            if existing is None:
                db.add(company)
            db.flush()
            prospect.prospect_id = str(company.id)

            for evidence in prospect.evidences:
                db.add(
                    EvidenceObservation(
                        organization_id=organization_id,
                        discovered_company_id=company.id,
                        field_name=evidence.field_name,
                        field_value=(str(evidence.field_value) if evidence.field_value is not None else None),
                        source_url=evidence.source_url[:500],
                        source_type=evidence.source_type,
                        provider_name=evidence.provider_name,
                        excerpt=evidence.excerpt,
                        record_period=evidence.record_period,
                        verification_status=evidence.verification_status,
                        confidence_reason=evidence.confidence_reason,
                        limitations=evidence.limitations,
                        is_conflicting=evidence.is_conflicting,
                        retrieved_at=evidence.retrieved_at,
                    )
                )

            for contact in prospect.contacts:
                row = (
                    db.query(ContactObservationRow)
                    .filter(
                        ContactObservationRow.organization_id == organization_id,
                        ContactObservationRow.discovered_company_id == company.id,
                        ContactObservationRow.contact_type == contact.contact_type,
                        ContactObservationRow.normalized_value == contact.normalized_value,
                    )
                    .first()
                )
                if row is None:
                    row = ContactObservationRow(
                        organization_id=organization_id,
                        discovered_company_id=company.id,
                        contact_type=contact.contact_type,
                        normalized_value=contact.normalized_value,
                    )
                    db.add(row)
                row.label = contact.label
                row.syntax_valid = contact.syntax_valid
                row.mx_checked = contact.mx_checked
                row.domain_matches_website = contact.domain_matches_website
                row.is_published_official = contact.is_published_official
                row.source_url = contact.source_url[:500]
                row.opt_out_status = contact.opt_out_status
                row.notes = contact.notes

            for check in prospect.registry_checks:
                db.add(
                    RegistryCheck(
                        organization_id=organization_id,
                        discovered_company_id=company.id,
                        registry_type=(
                            check.registry_type
                            if check.registry_type
                            in {"IEC", "GSTIN", "CIN_LLPIN", "APEDA_RCMC", "FSSAI", "UK_COMPANIES_HOUSE", "EU_VIES"}
                            else "OTHER"
                        ),
                        jurisdiction=check.jurisdiction[:60],
                        identifier_masked=check.identifier_masked,
                        status=check.status,
                        source_url=check.source_url[:400] if check.source_url else None,
                        limitations=check.limitations,
                        checked_at=check.checked_at,
                        raw_summary_json=check.raw_summary,
                    )
                )

            if prospect.lead_score:
                db.add(
                    LeadScore(
                        organization_id=organization_id,
                        discovered_company_id=company.id,
                        identity_score=prospect.lead_score.identity_score,
                        product_relevance_score=prospect.lead_score.product_relevance_score,
                        contact_availability_score=prospect.lead_score.contact_availability_score,
                        activity_score=prospect.lead_score.activity_score,
                        freshness_score=prospect.lead_score.freshness_score,
                        overall_score=prospect.lead_score.overall_score,
                        explanation=prospect.lead_score.explanation,
                    )
                )
        return response

    @staticmethod
    def persist_contact_research(
        db: Session,
        *,
        organization_id: UUID,
        response: ContactResearchResponse,
    ) -> None:
        """Persist only observed contacts/evidence for an existing tenant row."""

        if not response.company_id:
            return
        for contact in response.contacts:
            existing = (
                db.query(ContactObservationRow)
                .filter(
                    ContactObservationRow.organization_id == organization_id,
                    ContactObservationRow.discovered_company_id == response.company_id,
                    ContactObservationRow.contact_type == contact.contact_type,
                    ContactObservationRow.normalized_value == contact.normalized_value,
                )
                .first()
            )
            if existing is None:
                db.add(
                    ContactObservationRow(
                        organization_id=organization_id,
                        discovered_company_id=response.company_id,
                        contact_type=contact.contact_type,
                        normalized_value=contact.normalized_value,
                        label=contact.label,
                        syntax_valid=contact.syntax_valid,
                        mx_checked=contact.mx_checked,
                        domain_matches_website=contact.domain_matches_website,
                        is_published_official=contact.is_published_official,
                        source_url=contact.source_url[:500],
                        opt_out_status=contact.opt_out_status,
                        notes=contact.notes,
                    )
                )
        for evidence in response.evidences:
            db.add(
                EvidenceObservation(
                    organization_id=organization_id,
                    discovered_company_id=response.company_id,
                    field_name=evidence.field_name,
                    field_value=str(evidence.field_value),
                    source_url=evidence.source_url[:500],
                    source_type=evidence.source_type,
                    provider_name=evidence.provider_name,
                    excerpt=evidence.excerpt,
                    verification_status=evidence.verification_status,
                    confidence_reason=evidence.confidence_reason,
                    limitations=evidence.limitations,
                    is_conflicting=evidence.is_conflicting,
                    retrieved_at=evidence.retrieved_at,
                )
            )

    @staticmethod
    def _build_evidence(
        *,
        name: str,
        page_url: str,
        content: str,
        category: str,
        hs_code: str | None,
        country: str | None,
        contacts: list[ContactObservation],
        active_intent: str | None,
    ) -> list[FieldEvidence]:
        excerpt = content[:500]
        evidence = [
            FieldEvidence(
                field_name="legal_name",
                field_value=name,
                source_url=page_url,
                source_type="public_web",
                provider_name="ask_fetch",
                excerpt=excerpt,
                confidence_reason="Name was taken from fetched page metadata or an attributable result title; it is not registry proof.",
            ),
            FieldEvidence(
                field_name="website",
                field_value=page_url,
                source_url=page_url,
                source_type="public_web",
                provider_name="ask_fetch",
                excerpt=excerpt,
                confidence_reason="Page was fetched through the SSRF-protected ASK fetch provider.",
            ),
            FieldEvidence(
                field_name="agriculture_relevance",
                field_value={"category": category, "hs_code": hs_code},
                source_url=page_url,
                source_type="research_context",
                provider_name="agroverse_taxonomy",
                verification_status="unverified",
                confidence_reason="Agriculture scope comes from the requested taxonomy signal; page-specific product claims require review.",
            ),
        ]
        if country:
            evidence.append(
                FieldEvidence(
                    field_name="country_code",
                    field_value=country.upper(),
                    source_url=page_url,
                    source_type="research_context",
                    provider_name="agroverse_request",
                    excerpt=excerpt,
                    verification_status="unverified",
                    confidence_reason="Country is the requested search context and is not independently proven by this page.",
                )
            )
        if contacts:
            evidence.append(
                FieldEvidence(
                    field_name="published_contact",
                    field_value=[c.normalized_value for c in contacts],
                    source_url=page_url,
                    source_type="public_web",
                    provider_name="ask_fetch",
                    excerpt=excerpt,
                    verification_status="observed_unverified",
                    confidence_reason="Contact values were observed in public page text; ownership, consent, and deliverability remain unverified.",
                    limitations="MX and domain-match fields are signals only.",
                )
            )
        if active_intent:
            evidence.append(
                FieldEvidence(
                    field_name="buyer_intent",
                    field_value=active_intent,
                    source_url=page_url,
                    source_type="public_web",
                    provider_name="ask_fetch",
                    excerpt=active_intent,
                    confidence_reason="A sourcing statement was observed. Current purchasing demand and its deadline are unverified.",
                )
            )
        return evidence

    @staticmethod
    def _build_ask_profile(
        *,
        name: str,
        page_url: str,
        country: str | None,
        request: ProspectResearchRequest,
        contacts: list[ContactObservation],
        evidences: list[FieldEvidence],
        activity: BuyerActivityStatus,
        active_intent: str | None,
    ) -> DiscoveredCompanyProfile:
        return DiscoveredCompanyProfile(
            legal_name=name,
            website=page_url,
            country_code=country.upper() if country else None,
            company_type=request.role.value,
            buyer_activity_status=activity,
            categories=[request.resolved_category()],
            hs_codes=[normalize_hs_digits(request.hs_code)] if request.hs_code else [],
            contacts=contacts,
            evidences=evidences,
            verification_state=CompanyVerificationState.EVIDENCE_SUPPORTED,
            documented_rfq=None,
        )

    @staticmethod
    def _null_reasons(
        *,
        contacts: list[ContactObservation],
        country: str | None,
        registry_checks: list[RegistryCheckResult],
        active_intent: str | None,
    ) -> dict[str, NullFieldReason]:
        reasons: dict[str, NullFieldReason] = {}
        if not any(contact.contact_type == "email" for contact in contacts):
            reasons["primary_email"] = NullFieldReason.NOT_FOUND
        if not any(contact.contact_type == "phone" for contact in contacts):
            reasons["primary_phone"] = NullFieldReason.NOT_FOUND
        if not country:
            reasons["country_code"] = NullFieldReason.NOT_FOUND
        if not registry_checks:
            reasons["registry_id"] = NullFieldReason.NOT_YET_CHECKED
        elif not any(check.status == "verified" for check in registry_checks):
            reasons["registry_id"] = NullFieldReason.RESTRICTED_MANUAL
        reasons["documented_rfq"] = NullFieldReason.NOT_FOUND
        return reasons
