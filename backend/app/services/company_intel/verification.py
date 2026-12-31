"""Multi-dimensional buyer verification and dnspython email syntax/DNS/MX validation.

Invariants:
- Never classify a company as an importer/buyer merely because its name contains a product word.
- Never combine registry verification with buyer verification without trade/activity evidence.
- Never claim mailbox deliverability from DNS/MX checks alone.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Literal

from .base import CompanyCandidate

EmailCheckStatus = Literal[
    "mx_valid",
    "syntax_only",
    "domain_invalid",
    "syntax_invalid",
    "dns_unavailable",
]

VerificationTier = Literal[
    "candidate",
    "partially_verified",
    "verified_business_activity",
    "verified_current_demand",
]

_EMAIL_SYNTAX_RE = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}$")
_ACTIVITY_WORDS = frozenset(
    {
        "import",
        "importer",
        "imports",
        "export",
        "exporter",
        "exports",
        "trading",
        "trader",
        "wholesale",
        "wholesaler",
        "distributor",
        "distribution",
        "procurement",
        "commodity",
        "commodities",
        "supply",
        "supplier",
    }
)


def validate_email_address(email: str, *, check_dns: bool = True, timeout: float = 3.0) -> dict[str, Any]:
    """Validate email syntax and optionally resolve MX/A DNS records.

    Explicitly notes that MX validation does NOT confirm mailbox existence or deliverability.
    """
    cleaned = (email or "").strip().lower()
    if not cleaned or not _EMAIL_SYNTAX_RE.match(cleaned) or ".." in cleaned:
        return {
            "email": cleaned,
            "syntax_valid": False,
            "domain": None,
            "mx_records": [],
            "status": "syntax_invalid",
            "deliverability_confirmed": False,
            "note": "Email failed RFC-style syntax validation.",
        }

    domain = cleaned.split("@", 1)[1]
    if not check_dns:
        return {
            "email": cleaned,
            "syntax_valid": True,
            "domain": domain,
            "mx_records": [],
            "status": "syntax_only",
            "deliverability_confirmed": False,
            "note": "Syntax valid; DNS/MX check skipped.",
        }

    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        return {
            "email": cleaned,
            "syntax_valid": True,
            "domain": domain,
            "mx_records": [],
            "status": "dns_unavailable",
            "deliverability_confirmed": False,
            "note": "dnspython not installed; DNS/MX check unavailable.",
        }

    resolver = dns.resolver.Resolver()
    resolver.lifetime = timeout
    try:
        answers = resolver.resolve(domain, "MX")
        mx_hosts = sorted(
            (int(r.preference), str(r.exchange).rstrip("."))
            for r in answers
        )
        return {
            "email": cleaned,
            "syntax_valid": True,
            "domain": domain,
            "mx_records": [h for _, h in mx_hosts[:5]],
            "status": "mx_valid" if mx_hosts else "domain_invalid",
            "deliverability_confirmed": False,
            "note": "Domain has valid MX records. Mailbox existence/deliverability is NOT confirmed.",
        }
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        return {
            "email": cleaned,
            "syntax_valid": True,
            "domain": domain,
            "mx_records": [],
            "status": "domain_invalid",
            "deliverability_confirmed": False,
            "note": "Domain has no resolvable MX record.",
        }
    except dns.exception.DNSException as exc:
        return {
            "email": cleaned,
            "syntax_valid": True,
            "domain": domain,
            "mx_records": [],
            "status": "dns_unavailable",
            "deliverability_confirmed": False,
            "note": f"DNS lookup could not complete ({type(exc).__name__}).",
        }


def _is_evidence_fresh(candidate: CompanyCandidate, max_age_days: int = 30) -> bool:
    for ev in candidate.evidence:
        try:
            dt = datetime.fromisoformat(ev.retrieved_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            if (datetime.now(UTC) - dt).days <= max_age_days:
                return True
        except ValueError:
            continue
    return False


def evaluate_verification_dimensions(
    candidate: CompanyCandidate,
    *,
    target_products: list[str] | None = None,
    has_active_rfq_match: bool = False,
    has_trade_evidence: bool = False,
    max_age_days: int = 30,
) -> dict[str, Any]:
    """Compute 7 independent verification dimensions and strict overall classification."""
    # 1. Legal company identity
    has_registry_id = any(
        [candidate.lei, candidate.cik, candidate.iec, candidate.gstin, candidate.apeda_rcmc, candidate.registration_number]
    )
    legal_identity = "verified" if (candidate.verification_state == "verified" and has_registry_id) else (
        "unverified" if has_registry_id else "unavailable"
    )

    # 2. Official website ownership evidence
    has_website = bool(candidate.website and candidate.website.startswith(("http://", "https://")))
    has_site_ev = any(ev.source_id in {"public_website", "wikidata", "sec_edgar"} and ev.url for ev in candidate.evidence)
    website_ownership = "verified" if (has_website and has_site_ev) else ("unverified" if has_website else "unavailable")

    # 3. Product relevance (requires explicit evidence-backed commodities or evidence snippet match)
    # Query hints alone MUST NEVER verify product relevance.
    targets = {p.strip().lower() for p in (target_products or []) if p.strip()}
    has_evidence = any(bool(ev.url or ev.snippet.strip()) for ev in candidate.evidence)
    c_comms = {c.strip().lower() for c in candidate.commodities if c.strip()} if has_evidence else set()
    ev_text = " ".join(ev.snippet.lower() for ev in candidate.evidence)
    if targets:
        prod_match = bool(targets & c_comms) or any(t in ev_text for t in targets)
    else:
        prod_match = bool(c_comms)
    product_relevance = "verified" if prod_match else "unverified"

    # 4. Importer/exporter/distributor activity evidence (NEVER inferred from product word alone)
    name_tokens = set(re.findall(r"[a-z]+", candidate.name.lower()))
    has_activity_signal = bool(has_trade_evidence or candidate.iec or candidate.apeda_rcmc)
    has_activity_hint = bool(name_tokens & _ACTIVITY_WORDS)
    if has_activity_signal:
        trade_activity = "verified"
    elif has_activity_hint:
        trade_activity = "unverified"  # Name hints at trade but needs customs/registry evidence
    else:
        trade_activity = "unavailable"

    # 5. Public business contact availability
    if candidate.public_emails or candidate.public_phones:
        public_contact_availability = "unverified"  # Published, not mailbox-confirmed
    else:
        public_contact_availability = "unavailable"

    # 6. Current buying demand
    current_buying_demand = "verified" if has_active_rfq_match else "unavailable"

    # 7. Evidence freshness
    evidence_freshness = "verified" if _is_evidence_fresh(candidate, max_age_days=max_age_days) else "unavailable"

    dimensions = {
        "legal_identity": legal_identity,
        "website_ownership": website_ownership,
        "product_relevance": product_relevance,
        "trade_activity": trade_activity,
        "public_contact_availability": public_contact_availability,
        "current_buying_demand": current_buying_demand,
        "evidence_freshness": evidence_freshness,
    }

    # Strict tier classification (never promote registry-only to buyer-verified!)
    if current_buying_demand == "verified" and legal_identity == "verified":
        tier: VerificationTier = "verified_current_demand"
    elif trade_activity == "verified" and legal_identity == "verified":
        tier = "verified_business_activity"
    elif legal_identity == "verified" or website_ownership == "verified":
        tier = "partially_verified"
    else:
        tier = "candidate"

    return {
        "company_name": candidate.name,
        "classification": tier,
        "dimensions": dimensions,
        "note": (
            "Registry identity alone never implies active importer/buyer status. "
            "Promote to verified_business_activity only with customs/IEC/APEDA/trade evidence."
        ),
    }


_BULK_TERMS = ("wholesale", "wholesaler", "import", "importer", "trading", "commodity", "commodities", "terminal", "produce market", "agro")
_DIST_TERMS = ("distributor", "distribution", "supplier", "supply", "foods", "foodstuff", "logistics")
_EXPORT_TERMS = ("export", "exporter", "exports", "mills", "processing")
_RETAIL_ONLY_TERMS = ("supermarket", "convenience_store", "grocery_store", "bodega", "mini_market", "bakery", "cafe", "restaurant", "deli")


def classify_buyer_tier(
    name: str,
    categories: list[str] | None = None,
    role_hint: str | None = None,
) -> str:
    """Distinguish bulk/wholesale/distributor/exporter candidates from retail-only shops."""
    text = " ".join([name or "", *(categories or [])]).lower()
    if any(t in text for t in _EXPORT_TERMS) or (role_hint or "").lower() == "exporter":
        return "exporter_candidate"
    if any(t in text for t in _BULK_TERMS):
        return "bulk_candidate"
    if any(t in text for t in _DIST_TERMS):
        return "distributor_candidate"
    if any(t in text for t in _RETAIL_ONLY_TERMS):
        return "retail_only"
    return "unclassified"
