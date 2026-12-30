"""Deterministic agricultural B2B lead scoring and export compliance checklist."""

from __future__ import annotations

from typing import Any

from .base import CompanyCandidate


def score_lead(
    candidate: CompanyCandidate,
    *,
    target_commodities: list[str] | None = None,
    target_countries: list[str] | None = None,
) -> dict[str, Any]:
    """Compute a transparent 0-100 lead score with factor-level breakdown."""
    factors: list[dict[str, Any]] = []
    total = 0.0

    # 1. Verification state (0-35 pts)
    if candidate.verification_state == "verified":
        pts = 35.0
        note = "Verified via an authoritative registry."
    elif candidate.verification_state == "estimated":
        pts = 18.0
        note = "Supported by preview/estimated source data."
    elif candidate.verification_state == "unverified":
        pts = 8.0
        note = "Unverified; registry confirmation pending."
    else:
        pts = 0.0
        note = "No verification data available."
    total += pts
    factors.append({"factor": "verification_state", "points": pts, "max_points": 35.0, "note": note})

    # 2. Trade & Registry identifiers (0-20 pts)
    has_trade_id = any([candidate.iec, candidate.apeda_rcmc, candidate.gstin, candidate.lei, candidate.cik])
    id_pts = 20.0 if has_trade_id else (10.0 if candidate.registration_number else 0.0)
    total += id_pts
    factors.append(
        {
            "factor": "registry_identifiers",
            "points": id_pts,
            "max_points": 20.0,
            "note": "Has trade/legal identifier(s)." if id_pts else "No official identifier recorded.",
        }
    )

    # 3. Evidence provenance (0-15 pts)
    src_count = len({ev.source_id for ev in candidate.evidence if ev.url})
    ev_pts = min(15.0, src_count * 7.5)
    total += ev_pts
    factors.append(
        {
            "factor": "evidence_sources",
            "points": ev_pts,
            "max_points": 15.0,
            "note": f"{src_count} distinct evidence source(s) attached.",
        }
    )

    # 4. Public business contact readiness (0-10 pts)
    contact_pts = 10.0 if (candidate.public_emails or candidate.website) else 0.0
    total += contact_pts
    factors.append(
        {
            "factor": "public_contact_readiness",
            "points": contact_pts,
            "max_points": 10.0,
            "note": "Public website or business email present." if contact_pts else "No public contact URL/email.",
        }
    )

    # 5. Commodity & geography fit (0-20 pts)
    fit_pts = 0.0
    t_comm = {c.strip().lower() for c in (target_commodities or []) if c.strip()}
    c_comm = {c.strip().lower() for c in candidate.commodities if c.strip()}
    if t_comm and (t_comm & c_comm):
        fit_pts += 10.0
    elif not t_comm:
        fit_pts += 5.0
    t_countries = {c.strip().upper() for c in (target_countries or []) if c.strip()}
    if t_countries and candidate.country and candidate.country.upper() in t_countries:
        fit_pts += 10.0
    elif not t_countries:
        fit_pts += 5.0
    total += fit_pts
    factors.append(
        {
            "factor": "trade_fit",
            "points": fit_pts,
            "max_points": 20.0,
            "note": "Evaluated against requested commodities and target countries.",
        }
    )

    final_score = round(min(100.0, total), 2)
    tier = "high" if final_score >= 70 else ("medium" if final_score >= 45 else "low")
    return {
        "company_name": candidate.name,
        "score": final_score,
        "tier": tier,
        "verification_state": candidate.verification_state,
        "factors": factors,
    }


def build_export_compliance_checklist(
    *,
    origin_country: str,
    destination_country: str,
    hs_code: str,
) -> dict[str, Any]:
    """Return a structured, non-legal-advice export compliance checklist for agri trade."""
    origin = (origin_country or "").strip().upper()
    dest = (destination_country or "").strip().upper()
    hs = "".join(ch for ch in (hs_code or "") if ch.isdigit())[:6]

    items: list[dict[str, str]] = [
        {
            "id": "commercial_invoice",
            "title": "Commercial Invoice & Packing List",
            "authority": "Customs (Origin & Destination)",
            "status": "required",
            "note": "Must match HS code, Incoterms, net/gross weight, and unit price.",
        },
        {
            "id": "certificate_of_origin",
            "title": "Certificate of Origin (CoO)",
            "authority": "Chamber of Commerce / Exporting Authority",
            "status": "required",
            "note": "Verify preferential FTA eligibility between origin and destination.",
        },
        {
            "id": "phytosanitary_certificate",
            "title": "Phytosanitary Certificate",
            "authority": "National Plant Protection Organization (NPPO)",
            "status": "recommended_agri",
            "note": "Mandatory for most plant/grain/produce shipments to clear quarantine.",
        },
        {
            "id": "lab_residue_test",
            "title": "Maximum Residue Limit (MRL) / Quality Lab Report",
            "authority": "Accredited Testing Lab (ISO 17025)",
            "status": "recommended_agri",
            "note": "Check destination pesticide, aflatoxin, and moisture limits.",
        },
        {
            "id": "bill_of_lading",
            "title": "Bill of Lading / Air Waybill",
            "authority": "Carrier / Freight Forwarder",
            "status": "required",
            "note": "Required for customs release and trade document verification.",
        },
    ]

    if origin == "IN":
        items.extend(
            [
                {
                    "id": "in_iec_dgft",
                    "title": "DGFT Importer Exporter Code (IEC)",
                    "authority": "DGFT (India)",
                    "status": "required_origin",
                    "note": "Active 10-character IEC required for Indian exports.",
                },
                {
                    "id": "in_apeda_rcmc",
                    "title": "APEDA e-RCMC (if scheduled agri product)",
                    "authority": "APEDA (India)",
                    "status": "conditional",
                    "note": "Required for scheduled products such as basmati rice, fruits, vegetables, and processed foods.",
                },
                {
                    "id": "in_gst_lut",
                    "title": "GST Registration & Letter of Undertaking (LUT)",
                    "authority": "CBIC / GSTN (India)",
                    "status": "required_origin",
                    "note": "Needed for zero-rated export billing under GST.",
                },
            ]
        )

    if dest in {"US", "USA"}:
        items.append(
            {
                "id": "us_fda_prior_notice",
                "title": "FDA Prior Notice & Facility Registration",
                "authority": "U.S. FDA",
                "status": "required_destination",
                "note": "Food/feed shipments into the U.S. require prior notice before arrival.",
            }
        )
    elif dest in {"EU", "DE", "NL", "FR", "IT", "ES", "BE"}:
        items.append(
            {
                "id": "eu_traces_ched",
                "title": "EU TRACES NT / CHED-PP Entry Document",
                "authority": "European Commission / Border Control Post",
                "status": "required_destination",
                "note": "Confirm EU plant health and MRL compliance prior to loading.",
            }
        )

    return {
        "origin_country": origin,
        "destination_country": dest,
        "hs_code": hs,
        "disclaimer": "Operational checklist only; verify live regulations with licensed customs brokers and official authorities.",
        "items": items,
    }
