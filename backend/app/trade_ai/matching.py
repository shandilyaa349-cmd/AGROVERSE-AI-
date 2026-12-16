"""Deterministic buyer-supplier discovery and explainable matching engine."""

from __future__ import annotations

from typing import ClassVar

from .schemas import (
    AvailabilityStatus,
    MatchCandidate,
    MatchRequest,
    MatchResult,
    MatchScoreBreakdown,
    VerificationTier,
)
from .taxonomy import (
    NonAgriculturalGoodsError,
    normalize_category_key,
    normalize_hs_digits,
    validate_agricultural_item,
)

# Compatible unit equivalence groups for agricultural bulk trade.
UNIT_FAMILIES: dict[str, tuple[str, float]] = {
    "kg": ("mass_kg", 1.0),
    "kilogram": ("mass_kg", 1.0),
    "kilograms": ("mass_kg", 1.0),
    "mt": ("mass_kg", 1000.0),
    "ton": ("mass_kg", 1000.0),
    "tonne": ("mass_kg", 1000.0),
    "metric ton": ("mass_kg", 1000.0),
    "quintal": ("mass_kg", 100.0),
    "bag": ("count", 1.0),
    "bags": ("count", 1.0),
    "carton": ("count", 1.0),
    "cartons": ("count", 1.0),
    "container": ("container", 1.0),
    "container_20ft": ("container", 1.0),
    "container_40ft": ("container", 2.0),
    "fcl": ("container", 1.0),
    "liter": ("volume_l", 1.0),
    "litre": ("volume_l", 1.0),
}

COUNTRY_ALIASES: dict[str, str] = {
    "INDIA": "IN",
    "IN": "IN",
    "IND": "IN",
    "UNITED ARAB EMIRATES": "AE",
    "UAE": "AE",
    "AE": "AE",
    "ARE": "AE",
    "UNITED STATES": "US",
    "USA": "US",
    "US": "US",
    "UNITED KINGDOM": "GB",
    "UK": "GB",
    "GB": "GB",
    "GBR": "GB",
    "SAUDI ARABIA": "SA",
    "SA": "SA",
    "SAU": "SA",
    "NETHERLANDS": "NL",
    "NL": "NL",
    "NLD": "NL",
    "GERMANY": "DE",
    "DE": "DE",
    "DEU": "DE",
    "SINGAPORE": "SG",
    "SG": "SG",
    "SGP": "SG",
}


def _normalize_country(value: str) -> str:
    cleaned = (value or "").strip().upper()
    return COUNTRY_ALIASES.get(cleaned, cleaned)

VERIFICATION_SCORES: dict[VerificationTier, float] = {
    VerificationTier.VERIFIED_PREMIUM: 1.0,
    VerificationTier.VERIFIED_REGISTRY: 0.85,
    VerificationTier.PENDING_REVIEW: 0.4,
    VerificationTier.UNVERIFIED: 0.15,
}


def _convert_to_base(qty: float, unit: str) -> tuple[str, float] | None:
    key = (unit or "").strip().lower()
    if key in UNIT_FAMILIES:
        family, factor = UNIT_FAMILIES[key]
        return family, qty * factor
    return None


class MatchingEngine:
    """Explainable multi-factor matcher for agricultural RFQs, buyers, and suppliers."""

    WEIGHTS: ClassVar[dict[str, float]] = {
        "hs": 0.30,
        "product": 0.25,
        "geo": 0.15,
        "moq": 0.15,
        "verification": 0.15,
    }

    def match(
        self,
        request: MatchRequest,
        candidates: list[MatchCandidate],
    ) -> list[MatchResult]:
        """Score and rank agricultural candidates for a given RFQ or search request."""
        # Enforce strict agriculture-only request validation when criteria are given.
        req_category = request.resolved_category()
        if request.hs_code or req_category or request.query_text:
            validate_agricultural_item(
                hs_code=request.hs_code,
                category=req_category,
                product_name=request.query_text,
            )

        results: list[MatchResult] = []
        for candidate in candidates:
            result = self._score_candidate(request, candidate)
            if result.qualified:
                results.append(result)

        results.sort(
            key=lambda item: (
                item.breakdown.total_score,
                item.breakdown.verification_score,
                item.breakdown.hs_score,
            ),
            reverse=True,
        )
        return results[: request.limit]

    def _score_candidate(self, req: MatchRequest, cand: MatchCandidate) -> MatchResult:
        disqualified: list[str] = []
        reasons: list[str] = []

        # 1. Strict agricultural-only candidate filter
        try:
            cand_category = validate_agricultural_item(
                hs_code=cand.hs_code,
                category=cand.category,
                product_name=cand.product_name,
            )
        except NonAgriculturalGoodsError as exc:
            disqualified.append(f"Non-agricultural exclusion: {exc}")
            cand_category = cand.category

        if not req.include_demo and cand.is_demo:
            disqualified.append("Demo record excluded by request filter")

        if cand.availability in (AvailabilityStatus.UNAVAILABLE, AvailabilityStatus.OUT_OF_STOCK):
            disqualified.append("Candidate product is currently unavailable")

        if req.require_verified and cand.verification_tier not in (
            VerificationTier.VERIFIED_REGISTRY,
            VerificationTier.VERIFIED_PREMIUM,
        ):
            disqualified.append("Candidate does not meet verified registry requirement")

        # 2. HS Code score
        hs_score = 0.5
        if req.hs_code:
            req_hs = normalize_hs_digits(req.hs_code)
            cand_hs = normalize_hs_digits(cand.hs_code)
            if req_hs == cand_hs:
                hs_score = 1.0
                reasons.append(f"Exact HS code match ({cand_hs})")
            elif len(req_hs) >= 4 and len(cand_hs) >= 4 and req_hs[:4] == cand_hs[:4]:
                hs_score = 0.8
                reasons.append(f"4-digit HS heading match ({cand_hs[:4]})")
            elif len(req_hs) >= 2 and len(cand_hs) >= 2 and req_hs[:2] == cand_hs[:2]:
                hs_score = 0.5
                reasons.append(f"Same HS chapter ({cand_hs[:2]})")
            else:
                hs_score = 0.0
                disqualified.append(f"HS code mismatch (wanted {req_hs}, got {cand_hs})")

        # 3. Product & category match
        product_score = 0.5
        req_cat = normalize_category_key(req.resolved_category())
        if req_cat and cand_category != req_cat:
            product_score = 0.1
            disqualified.append(f"Category mismatch (wanted {req_cat}, got {cand_category})")
        elif req_cat and cand_category == req_cat:
            product_score = 0.75
            reasons.append(f"Category match ({cand_category})")

        if req.query_text:
            tokens = [t for t in req.query_text.lower().split() if len(t) >= 2]
            haystack = f"{cand.product_name} {cand.category} {' '.join(cand.certifications)}".lower()
            hits = sum(1 for tok in tokens if tok in haystack)
            if tokens:
                token_ratio = hits / len(tokens)
                product_score = max(product_score, round(token_ratio, 4)) if req_cat is None else round((product_score + token_ratio) / 2, 4)
                if hits > 0:
                    reasons.append(f"Matched {hits}/{len(tokens)} product query terms")
                elif not req.hs_code and not req_cat:
                    disqualified.append("No query term overlap with product name")

        # 4. Geography (origin & destination corridor)
        geo_score = 0.6
        if req.origin_country:
            if _normalize_country(cand.origin_country) == _normalize_country(req.origin_country):
                geo_score = 0.85
                reasons.append(f"Origin country match ({cand.origin_country.upper()})")
            else:
                geo_score = 0.2
                disqualified.append(
                    f"Origin mismatch (wanted {req.origin_country.upper()}, got {cand.origin_country.upper()})"
                )
        if req.destination_country:
            dest = _normalize_country(req.destination_country)
            supported = {_normalize_country(c) for c in cand.destination_countries}
            if dest in supported or "GLOBAL" in supported or "WLD" in supported:
                geo_score = min(1.0, geo_score + 0.15)
                reasons.append(f"Listing declares destination {dest}")
            elif not supported:
                reasons.append("Destination coverage is not specified; confirm with supplier")
            else:
                geo_score = max(0.0, geo_score - 0.4)
                disqualified.append(f"Destination {dest} not in supplier corridors")

        # 5. MOQ & unit compatibility
        moq_score = 0.7
        target_qty = req.resolved_quantity()
        if target_qty is not None:
            req_unit = req.unit or cand.unit
            req_conv = _convert_to_base(target_qty, req_unit)
            cand_conv = _convert_to_base(cand.moq, cand.unit)
            if req_conv and cand_conv and req_conv[0] == cand_conv[0]:
                req_qty_base = req_conv[1]
                cand_moq_base = cand_conv[1]
                if cand_moq_base <= req_qty_base:
                    moq_score = 1.0
                    reasons.append(f"MOQ satisfied ({cand.moq} {cand.unit} <= {target_qty} {req_unit})")
                elif cand_moq_base <= req_qty_base * 1.25:
                    moq_score = 0.55
                    reasons.append("MOQ slightly above target quantity (within 25%)")
                else:
                    moq_score = 0.0
                    disqualified.append(
                        f"MOQ too high ({cand.moq} {cand.unit} > {target_qty} {req_unit})"
                    )
            elif req_unit.strip().lower() == cand.unit.strip().lower():
                if cand.moq <= target_qty:
                    moq_score = 1.0
                    reasons.append(f"MOQ satisfied ({cand.moq} {cand.unit})")
                else:
                    moq_score = 0.0
                    disqualified.append(f"MOQ {cand.moq} {cand.unit} exceeds target {target_qty}")
            else:
                moq_score = 0.35
                reasons.append(f"Unit difference requires manual check ({cand.unit} vs {req_unit})")

        # 6. Verification & availability
        verification_score = VERIFICATION_SCORES.get(cand.verification_tier, 0.15)
        if cand.verification_tier in (VerificationTier.VERIFIED_REGISTRY, VerificationTier.VERIFIED_PREMIUM):
            reasons.append(f"Registry verified ({cand.verification_tier.value})")
        if cand.availability == AvailabilityStatus.IN_STOCK:
            reasons.append("Listing reports in stock; confirm availability with supplier")
        elif cand.availability == AvailabilityStatus.SEASONAL:
            verification_score = max(0.0, verification_score - 0.1)
            reasons.append("Seasonal harvest availability")

        if cand.is_demo:
            reasons.append("DEMO record (isolated non-production fixture)")

        total = round(
            self.WEIGHTS["hs"] * hs_score
            + self.WEIGHTS["product"] * product_score
            + self.WEIGHTS["geo"] * geo_score
            + self.WEIGHTS["moq"] * moq_score
            + self.WEIGHTS["verification"] * verification_score,
            4,
        )

        breakdown = MatchScoreBreakdown(
            hs_score=round(hs_score, 4),
            product_score=round(product_score, 4),
            geo_score=round(geo_score, 4),
            moq_score=round(moq_score, 4),
            verification_score=round(verification_score, 4),
            total_score=min(1.0, max(0.0, total)),
        )

        return MatchResult(
            candidate_id=cand.candidate_id,
            company_id=cand.company_id,
            org_id=cand.org_id,
            company_name=cand.company_name,
            product_name=cand.product_name,
            category=cand.category,
            hs_code=cand.hs_code,
            origin_country=cand.origin_country,
            moq=cand.moq,
            unit=cand.unit,
            availability=cand.availability,
            verification_tier=cand.verification_tier,
            is_demo=cand.is_demo,
            qualified=len(disqualified) == 0,
            breakdown=breakdown,
            reasons=reasons,
            disqualified_reasons=disqualified,
        )

    def match_for_rfq(
        self,
        rfq: object,
        candidates: list[MatchCandidate],
        *,
        limit: int = 20,
        include_demo: bool = True,
    ) -> list[MatchResult]:
        """Match an RFQ ORM model or mapping against supplier MatchCandidates."""
        def _attr(name: str, default: object = None) -> object:
            if isinstance(rfq, dict):
                return rfq.get(name, default)
            return getattr(rfq, name, default)

        req = MatchRequest(
            rfq_id=str(_attr("id", "")) or None,
            query_text=str(_attr("title", "") or "") or None,
            category=str(_attr("category_slug", "") or _attr("category", "") or "") or None,
            hs_code=str(_attr("hs_code", "") or "") or None,
            origin_country=str(_attr("origin_country_preferred", "") or _attr("origin_country", "") or "") or None,
            destination_country=str(_attr("destination_country", "") or "") or None,
            target_quantity=float(_attr("quantity")) if _attr("quantity") is not None else None,
            unit=str(_attr("unit", "") or "") or None,
            include_demo=include_demo,
            limit=limit,
        )
        return self.match(req, candidates)


matching_service = MatchingEngine()
