"""Explainable farmer/supplier-to-buyer matching engine (Phase 4).

Matches a supply offer against persisted `IntelCompany` candidates using transparent,
deterministic weights — never inventing purchasing demand or trade volumes.
"""

from __future__ import annotations

from typing import Any

from app.models.company_intel import IntelCompany

ACQUISITION_CHANNELS: list[dict[str, str]] = [
    {"id": "organic_search", "name": "Organic Search Discovery", "status": "active", "cost": "free", "note": "SEO pages + optional SearXNG."},
    {"id": "public_registries", "name": "Public Business Registries", "status": "active", "cost": "free", "note": "GLEIF, SEC EDGAR, Wikidata live."},
    {"id": "gov_trade_dirs", "name": "Government Trade Directories", "status": "preview", "cost": "free", "note": "UN Comtrade preview & World Bank live; APEDA/DGFT credential-gated."},
    {"id": "exhibition_lists", "name": "Public Exhibition Exhibitor Lists", "status": "manual_permitted", "cost": "free", "note": "SSRF + robots.txt guarded imports only."},
    {"id": "official_websites", "name": "Official Company Websites", "status": "active", "cost": "free", "note": "JSON-LD / OpenGraph public metadata."},
    {"id": "public_procurement", "name": "Public Procurement Notices", "status": "active", "cost": "free", "note": "UNGM public notice preview."},
    {"id": "buyer_rfq", "name": "Buyer RFQ Registration", "status": "active", "cost": "free", "note": "Native /api/v1/rfqs intake."},
    {"id": "supplier_catalog", "name": "Supplier Registration", "status": "active", "cost": "free", "note": "Native /api/v1/products & verification."},
    {"id": "referrals", "name": "Referral Systems", "status": "available", "cost": "free", "note": "Org invitations via workspace seats."},
    {"id": "partnerships", "name": "Business Partnerships", "status": "available", "cost": "free", "note": "Partner API keys & webhooks."},
]


def match_supply_to_buyers(
    companies: list[IntelCompany],
    *,
    product: str,
    hs_code: str = "",
    destination_country: str = "",
    quantity_mt: float | None = None,
    quality_grade: str = "",
    certifications: list[str] | None = None,
    packaging: str = "",
    target_price_usd_mt: float | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Score and explain candidate buyer matches with attached source evidence."""
    prod_low = (product or "").strip().lower()
    dest = (destination_country or "").strip().upper()
    certs = [c.strip() for c in (certifications or []) if c.strip()]

    ranked: list[dict[str, Any]] = []
    for row in companies:
        score = 0.0
        reasons: list[dict[str, Any]] = []

        # 1. Product / commodity fit (0-30)
        comms = [str(c).lower() for c in (row.commodities or [])]
        name_low = (row.name or "").lower()
        ind_low = (row.industry or "").lower()
        if prod_low and (any(prod_low in c for c in comms) or prod_low in name_low or prod_low in ind_low):
            p_pts = 30.0
            p_note = f"Product '{product}' matches recorded commodity/industry/name."
        elif comms:
            p_pts = 10.0
            p_note = "Has agricultural commodity tags, no exact product match."
        else:
            p_pts = 0.0
            p_note = "No product match recorded."
        score += p_pts
        reasons.append({"factor": "product_type", "points": p_pts, "max": 30.0, "note": p_note})

        # 2. Destination country fit (0-25)
        if dest and row.country and row.country.upper() == dest:
            c_pts = 25.0
            c_note = f"Company registered in target destination '{dest}'."
        elif not dest:
            c_pts = 10.0
            c_note = "No destination constraint specified."
        else:
            c_pts = 0.0
            c_note = f"Registered in '{row.country or 'unknown'}', not '{dest}'."
        score += c_pts
        reasons.append({"factor": "destination_country", "points": c_pts, "max": 25.0, "note": c_note})

        # 3. Role hint (buyer/importer/supplier/exporter) (0-15)
        role_low = (row.role_hint or "").lower()
        if role_low in {"buyer", "importer"}:
            r_pts = 15.0
            r_note = f"Categorized as '{role_low}'."
        elif role_low in {"supplier", "exporter"}:
            r_pts = 8.0
            r_note = f"Categorized as '{role_low}' (potential trade partner/distributor)."
        else:
            r_pts = 0.0
            r_note = "Role unclassified."
        score += r_pts
        reasons.append({"factor": "buyer_role_fit", "points": r_pts, "max": 15.0, "note": r_note})

        # 4. Legal identity verification (0-20)
        if row.verification_state == "verified" and (row.lei or row.cik or row.iec or row.gstin):
            v_pts = 20.0
            v_note = "Legal identity verified via official registry identifier."
        elif row.verification_state == "estimated":
            v_pts = 10.0
            v_note = "Estimated/preview verification only."
        else:
            v_pts = 0.0
            v_note = "Legal identity unverified."
        score += v_pts
        reasons.append({"factor": "identity_evidence", "points": v_pts, "max": 20.0, "note": v_note})

        # 5. Public contact readiness (0-10)
        if row.public_emails or row.website:
            ct_pts = 10.0
            ct_note = "Public website or business email recorded."
        else:
            ct_pts = 0.0
            ct_note = "No public website/email enriched yet."
        score += ct_pts
        reasons.append({"factor": "contact_readiness", "points": ct_pts, "max": 10.0, "note": ct_note})

        # Note unverified commercial fields honestly (quantity, grade, certifications, packaging, price)
        missing_commercial = []
        if quantity_mt is not None:
            missing_commercial.append("quantity_mt")
        if quality_grade:
            missing_commercial.append("quality_grade")
        if certs:
            missing_commercial.append("certifications")
        if packaging:
            missing_commercial.append("packaging")
        if target_price_usd_mt is not None:
            missing_commercial.append("target_price_usd_mt")
        if hs_code:
            missing_commercial.append("hs_code")

        ev_list = [
            {"source_name": e.source_name, "url": e.url, "state": e.state}
            for e in (row.evidence or [])[:3]
        ]

        ranked.append(
            {
                "company_id": str(row.id),
                "company_name": row.name,
                "country": row.country,
                "role_hint": row.role_hint,
                "verification_state": row.verification_state,
                "match_score": round(score, 2),
                "tier": "strong" if score >= 75 else ("moderate" if score >= 50 else "weak"),
                "reasons": reasons,
                "unverified_offer_fields": missing_commercial,
                "evidence": ev_list,
                "disclaimer": "Score reflects public registry & profile fit only. Confirm demand, price, MOQ, and certs directly with buyer.",
            }
        )

    ranked.sort(key=lambda x: x["match_score"], reverse=True)
    return ranked[: max(1, min(limit, 50))]
