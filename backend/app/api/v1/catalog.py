"""Public & supplier catalog routes: categories, product search, CSV export, companies."""

from __future__ import annotations

import re
import secrets
import uuid
from decimal import Decimal
from typing import Optional
from typing import cast as type_cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import Text, asc, case, cast, desc, func, or_, select
from sqlalchemy.orm import Session, contains_eager

from app.core.categories import (
    AGRI_CATEGORIES,
    NonAgriculturalCategoryError,
    list_categories,
    normalize_category_slug,
    validate_agricultural_category,
)
from app.core.database import set_rls_context
from app.core.security import (
    AuthContext,
    get_current_auth,
    get_optional_auth,
    get_rls_db,
    require_trade_capability,
)
from app.models import Company, Product, VerificationRecord
from app.schemas.catalog import (
    CategoryOut,
    CompanyCreateOrUpdate,
    CompanyPrivateOut,
    CompanyPublicOut,
    Incoterm,
    IncotermsEdition,
    ProductCreate,
    ProductDisclosureOut,
    ProductOut,
    ProductUpdate,
)
from app.schemas.common import PaginatedResponse
from app.schemas.compliance import QualityReportBody
from app.services.account_profiles import invalidate_identity_verification
from app.services.audit import record_audit_log
from app.services.csv_export import export_products_csv
from app.services.localization import commodity_terms, normalized
from app.services.marketplace_quality import (
    add_quality_review,
    current_verification_filter,
    flag_company_duplicate,
    flag_listing_quality,
    normalize_country,
    normalize_unit,
    public_trust,
    quality_warnings,
)
from app.services.public_catalog_cache import anonymous_catalog_key, public_catalog_cache
from app.trade_ai.taxonomy import KEYWORD_HS_MAP

router = APIRouter(tags=["catalog"])


@router.get("/marketplace/public-discovery")
def public_discovery(response: Response) -> dict:
    """Public, read-only previews from reviewed sources; never private workspace data."""
    from app.services.public_market_discovery import public_market_preview

    response.headers["Cache-Control"] = "no-store"
    return public_market_preview()


@router.post("/marketplace/quality-reports", status_code=201)
def report_marketplace_quality(payload: QualityReportBody, request: Request,
                               auth: AuthContext = Depends(get_current_auth),
                               db: Session = Depends(get_rls_db)) -> dict:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    model = Company if payload.target_type == "company" else Product
    target = db.get(model, payload.target_id)
    if not target or (target.organization_id != auth.org_id and target.moderation_status != "approved"):
        raise HTTPException(status_code=404, detail="Marketplace record not found.")
    if model is Product and target.organization_id != auth.org_id:
        company = db.get(Company, target.company_id)
        if not company or company.moderation_status != "approved":
            raise HTTPException(status_code=404, detail="Marketplace record not found.")
    add_quality_review(db, auth.org_id, payload.target_type, target.id, f"User report: {payload.reason}")
    record_audit_log(db, action="marketplace.quality_reported", resource_type=payload.target_type,
                     resource_id=str(target.id), actor_user_id=auth.user_id, actor_org_id=auth.org_id,
                     request=request, metadata={"reason": payload.reason})
    db.commit()
    return {"status": "pending"}


_BADGE_MAP: dict[str, str] = {
    "IEC_DGFT": "IEC",
    "GSTIN": "GSTIN",
    "APEDA_ERCMC": "APEDA",
    "BUSINESS_REGISTRY": "REGISTRY",
    "PHYTOSANITARY": "PHYTO",
}
_BADGE_ORDER: tuple[str, ...] = ("IEC", "GSTIN", "APEDA", "REGISTRY", "PHYTO")


def _restore_rls(db: Session, auth: Optional[AuthContext]) -> None:
    if auth:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    else:
        set_rls_context(db, role="anonymous", bypass=False)


def _json_array_contains(db: Session, column, value: str):
    bind = getattr(db, "bind", None)
    dialect = bind.dialect.name if bind is not None else "postgresql"
    if dialect == "postgresql":
        return column.contains([value])
    return cast(column, Text).ilike(f'%"{value}"%')


def _profile_category_for_hs(hs_code: str) -> str | None:
    """Resolve a code against the same category rules used by marketplace profiles."""
    matches = [
        (len(prefix), category.slug)
        for category in AGRI_CATEGORIES.values()
        if not any(hs_code.startswith(prefix) for prefix in category.excluded_hs_prefixes)
        for prefix in category.hs_prefixes
        if hs_code.startswith(prefix)
    ]
    return max(matches)[1] if matches else None


def _company_product_counts(
    db: Session,
    company_ids: list[uuid.UUID],
    *,
    approved_only: bool,
) -> dict[uuid.UUID, int]:
    if not company_ids:
        return {}
    query = db.query(Product.company_id, func.count(Product.id)).filter(
        Product.company_id.in_(company_ids)
    )
    if approved_only:
        query = query.filter(Product.moderation_status == "approved")
    rows = query.group_by(Product.company_id).all()
    return {cid: int(cnt) for cid, cnt in rows}


def _trust_map(db: Session, companies: list[Company], auth: Optional[AuthContext]) -> dict:
    set_rls_context(db, bypass=True)
    try:
        return public_trust(db, [c.id for c in companies])
    finally:
        _restore_rls(db, auth)


def _badges(trust: dict) -> list[str]:
    types = {claim["type"] for claim in trust.get("claims", []) if claim["status"] == "verified"}
    return [label for kind, label in _BADGE_MAP.items() if kind in types]


def _safe_status(company: Company, trust: dict) -> str:
    return trust.get("status", "unverified" if company.verification_status == "verified" else company.verification_status)


def _verification_ids(db: Session) -> list:
    # The projection contains only company IDs. Private evidence is never returned.
    return [row[0] for row in db.query(VerificationRecord.company_id).filter(current_verification_filter()).distinct().all()]


def _current_verified_ids(db: Session, auth: Optional[AuthContext]) -> list:
    set_rls_context(db, bypass=True)
    try:
        return _verification_ids(db)
    finally:
        _restore_rls(db, auth)


def _normalize_listing(data: dict) -> dict:
    try:
        if data.get("origin_country") is not None:
            data["origin_country"] = normalize_country(data["origin_country"])
        if data.get("destination_markets") is not None:
            data["destination_markets"] = list(dict.fromkeys(
                "GLOBAL" if v.strip().upper() == "GLOBAL" else normalize_country(v)
                for v in data["destination_markets"]
            ))
        if data.get("unit") is not None:
            data["unit"] = normalize_unit(data["unit"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return data


def _validate_listing_quality(title, hs, unit, minimum, maximum) -> list[str]:
    warnings = quality_warnings(title, hs, unit, minimum, maximum)
    if any("outside the supported HS" in w or "Title and HS" in w or "Minimum price" in w for w in warnings):
        raise HTTPException(status_code=422, detail={"code": "LISTING_DATA_CONFLICT", "messages": warnings})
    return warnings


def _validate_trade_details(incoterm, edition):
    if incoterm == "DPU" and edition == "2010":
        raise HTTPException(status_code=422, detail="DPU requires Incoterms 2020.")


def _normalize_hs(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"(?:[0-9]{4}|[0-9]{6}|[0-9]{8}|[0-9]{10}|[0-9]{4}(?:\.[0-9]{2}){1,3})", value):
        raise HTTPException(status_code=422, detail="Use a 4, 6, 8 or 10 digit HS code.")
    return value.replace(".", "")


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return f"{s[:80] or 'item'}-{secrets.token_hex(3)}"


def _to_company_public(
    company: Company,
    *,
    product_count: int = 0,
    verified_badges: Optional[list[str]] = None,
    verification_checked_at=None,
    trust: dict | None = None,
) -> CompanyPublicOut:
    return CompanyPublicOut(
        id=company.id,
        organization_id=company.organization_id,
        display_name=company.display_name,
        company_type=company.company_type,
        country=company.country,
        state_province=company.state_province,
        city=company.city,
        description=company.description,
        primary_categories=company.primary_categories or [],
        export_markets=company.export_markets or [],
        website=company.website,
        public_contact_email=company.public_contact_email if company.show_contact_publicly else None,
        public_contact_phone=company.public_contact_phone if company.show_contact_publicly else None,
        show_public_rfqs=company.show_public_rfqs,
        verification_status=_safe_status(company, trust or {}),
        moderation_status=company.moderation_status,
        is_demo=company.is_demo,
        product_count=product_count,
        verified_badges=verified_badges if verified_badges is not None else [],
        verification_checked_at=verification_checked_at,
        verification_claims=(trust or {}).get("claims", []),
        created_at=company.created_at,
    )


def _without_cached_contacts(result: PaginatedResponse[CompanyPublicOut]) -> PaginatedResponse[CompanyPublicOut]:
    return result.model_copy(update={"items": [
        item.model_copy(update={"public_contact_email": None, "public_contact_phone": None})
        for item in result.items
    ]})


def _restore_public_contacts(db: Session, result: PaginatedResponse[CompanyPublicOut]) -> PaginatedResponse[CompanyPublicOut]:
    # Contact visibility can change in another process during the cache TTL.
    # Re-read the current opt-in before returning contact details.
    _restore_rls(db, None)
    rows = db.query(Company.id, Company.public_contact_email, Company.public_contact_phone).filter(
        Company.id.in_([item.id for item in result.items]),
        Company.moderation_status == "approved",
        Company.show_contact_publicly.is_(True),
    ).all()
    contacts = {row.id: (row.public_contact_email, row.public_contact_phone) for row in rows}
    return result.model_copy(update={"items": [
        item.model_copy(update={"public_contact_email": contacts.get(item.id, (None, None))[0],
                                "public_contact_phone": contacts.get(item.id, (None, None))[1]})
        for item in result.items
    ]})


def _to_company_private(
    company: Company,
    *,
    product_count: int = 0,
    verified_badges: Optional[list[str]] = None,
    trust: dict | None = None,
) -> CompanyPrivateOut:
    return CompanyPrivateOut(
        id=company.id,
        organization_id=company.organization_id,
        display_name=company.display_name,
        legal_name=company.legal_name,
        company_type=company.company_type,
        country=company.country,
        state_province=company.state_province,
        city=company.city,
        description=company.description,
        primary_categories=company.primary_categories or [],
        export_markets=company.export_markets or [],
        website=company.website,
        public_contact_email=company.public_contact_email,
        public_contact_phone=company.public_contact_phone,
        show_contact_publicly=company.show_contact_publicly,
        show_public_rfqs=company.show_public_rfqs,
        iec_number=company.iec_number,
        gstin_number=company.gstin_number,
        apeda_rcmc_number=company.apeda_rcmc_number,
        verification_status=_safe_status(company, trust or {}),
        moderation_status=company.moderation_status,
        is_demo=company.is_demo,
        product_count=product_count,
        verified_badges=verified_badges if verified_badges is not None else [],
        verification_claims=(trust or {}).get("claims", []),
        created_at=company.created_at,
    )


def _to_product_out(product: Product, company: Optional[Company] = None, trust: dict | None = None) -> ProductOut:
    comp = company or product.company
    return ProductOut(
        id=product.id,
        company_id=product.company_id,
        organization_id=product.organization_id,
        title=product.title,
        slug=product.slug,
        category_slug=product.category_slug,
        hs_code=product.hs_code,
        variety_grade=product.variety_grade,
        description=product.description,
        origin_country=product.origin_country,
        origin_state=product.origin_state,
        destination_markets=product.destination_markets or [],
        moq=product.moq,
        unit=product.unit,
        price_min_usd=product.price_min_usd,
        price_max_usd=product.price_max_usd,
        available_quantity=product.available_quantity,
        gst_rate_percent=product.gst_rate_percent,
        incoterm=type_cast(Incoterm | None, product.incoterm),
        incoterms_edition=type_cast(IncotermsEdition | None, product.incoterms_edition),
        named_place=product.named_place,
        lead_time_days=product.lead_time_days,
        payment_terms=product.payment_terms,
        availability_status=product.availability_status,
        harvest_season=product.harvest_season,
        packaging_details=product.packaging_details,
        certifications=product.certifications or [],
        moderation_status=product.moderation_status,
        is_demo=product.is_demo,
        supplier_name=comp.display_name if comp else None,
        supplier_verification_status=_safe_status(comp, trust or {}) if comp else None,
        company_name=comp.display_name if comp else None,
        company_country=comp.country if comp else None,
        company_verification_status=_safe_status(comp, trust or {}) if comp else None,
        company_type=comp.company_type if comp else None,
        disclosure=ProductDisclosureOut(),
        created_at=product.created_at,
    )


@router.get("/categories", response_model=list[CategoryOut])
def get_categories() -> list[CategoryOut]:
    return [
        CategoryOut(
            slug=c.slug,
            name=c.name,
            description=c.description,
            hs_prefixes=list(c.hs_prefixes),
            sample_hs_codes=list(c.sample_hs_codes),
            allowed_units=list(c.allowed_units),
        )
        for c in list_categories()
    ]


def _build_filtered_products_query(
    db: Session,
    *,
    auth: Optional[AuthContext],
    q: Optional[str],
    category: Optional[str],
    origin_country: Optional[str],
    destination_country: Optional[str],
    hs_code: Optional[str],
    min_moq: Optional[Decimal],
    max_moq: Optional[Decimal],
    min_price_usd: Optional[Decimal],
    max_price_usd: Optional[Decimal],
    certification: Optional[str],
    unit: Optional[str],
    availability: Optional[str],
    verification_status: Optional[str],
    include_demo: bool,
    sort: str = "newest",
    company_id: Optional[uuid.UUID] = None,
    has_price: Optional[bool] = None,
    origin_country_name: Optional[str] = None,
    specification: Optional[str] = None,
):
    query = (
        db.query(Product)
        .join(Company, Product.company_id == Company.id)
        .options(contains_eager(Product.company))
    )
    if company_id is not None:
        query = query.filter(Product.company_id == company_id)

    # Public & non-owner users see only approved products from approved companies
    if not auth or auth.role not in {"admin", "moderator"}:
        if auth:
            query = query.filter(
                or_(
                    Product.organization_id == auth.org_id,
                    (Product.moderation_status == "approved") & (Company.moderation_status == "approved"),
                )
            )
        else:
            query = query.filter(
                Product.moderation_status == "approved",
                Company.moderation_status == "approved",
            )

    if not include_demo:
        query = query.filter(Product.is_demo.is_(False))

    if q:
        term = f"%{q.strip()}%"
        translated_terms = [f"%{word}%" for word in commodity_terms(q)
                            if normalized(word) not in normalized(q)]
        query = query.filter(
            or_(
                Product.title.ilike(term),
                Product.description.ilike(term),
                Product.variety_grade.ilike(term),
                Product.hs_code.ilike(term),
                Company.display_name.ilike(term),
                Product.origin_country.ilike(term),
                Company.country.ilike(term),
                *(Product.title.ilike(word) for word in translated_terms),
                *(Product.variety_grade.ilike(word) for word in translated_terms),
            )
        )
    if category:
        norm = normalize_category_slug(category)
        query = query.filter(Product.category_slug == norm)
    if origin_country:
        query = query.filter(or_(Product.origin_country.ilike(origin_country.strip()),
                                 Product.origin_country.ilike(origin_country_name.strip())) if origin_country_name
                             else Product.origin_country.ilike(origin_country.strip()))
    if destination_country:
        dest = destination_country.strip().upper()
        query = query.filter(
            or_(
                _json_array_contains(db, Product.destination_markets, dest),
                _json_array_contains(db, Product.destination_markets, "GLOBAL"),
            )
        )
    if hs_code:
        digits = re.sub(r"[^0-9]", "", hs_code)
        query = query.filter(Product.hs_code.startswith(digits))
    if min_moq is not None:
        query = query.filter(Product.moq >= min_moq)
    if max_moq is not None:
        query = query.filter(Product.moq <= max_moq)
    if min_price_usd is not None:
        query = query.filter(
            func.coalesce(Product.price_max_usd, Product.price_min_usd) >= min_price_usd
        )
    if max_price_usd is not None:
        query = query.filter(
            func.coalesce(Product.price_min_usd, Product.price_max_usd) <= max_price_usd
        )
    if has_price is not None:
        priced = or_(Product.price_min_usd.isnot(None), Product.price_max_usd.isnot(None))
        query = query.filter(priced if has_price else ~priced)
    if certification:
        cert_key = re.sub(r"[^a-z0-9]", "", certification.lower())
        if cert_key == "globalgap":
            # Match the complete declared certificate name, excluding demo suffixes.
            bind = getattr(db, "bind", None)
            postgres = bind is None or bind.dialect.name == "postgresql"
            values = (func.jsonb_array_elements_text(Product.certifications) if postgres
                      else func.json_each(Product.certifications)).table_valued("value").alias("cert_values")
            if postgres:
                values = values.render_derived()
            normalized_cert = func.lower(values.c.value)
            for char in (".", "-", " ", "_", "/", "(", ")", ":"):
                normalized_cert = func.replace(normalized_cert, char, "")
            query = query.filter(select(1).select_from(values).where(normalized_cert == "globalgap")
                                 .correlate(Product).exists())
        else:
            cert_term = f"%{certification.strip()}%"
            query = query.filter(cast(Product.certifications, Text).ilike(cert_term))
    if specification:
        spec = f"%{specification.strip()}%"
        query = query.filter(or_(Product.variety_grade.ilike(spec), Product.description.ilike(spec),
                                 Product.packaging_details.ilike(spec), cast(Product.certifications, Text).ilike(spec)))
    if unit:
        query = query.filter(Product.unit.ilike(unit.strip()))
    if availability:
        query = query.filter(Product.availability_status == availability.strip().lower())
    if verification_status:
        value = verification_status.strip().lower()
        query = query.filter(Company.id.in_(_current_verified_ids(db, auth))) if value == "verified" else query.filter(Company.verification_status == value)

    low_price = func.coalesce(Product.price_min_usd, Product.price_max_usd)
    high_price = func.coalesce(Product.price_max_usd, Product.price_min_usd)
    if sort == "relevance":
        ranking = []
        if hs_code:
            ranking.append(desc(case((Product.hs_code == hs_code, 1), else_=0)))
        if q and q.strip():
            ranking.extend([
                desc(case((func.lower(Product.title) == q.strip().lower(), 2),
                          (Product.title.ilike(f"{q.strip()}%"), 1), else_=0)),
            ])
        query = query.order_by(*ranking, desc(Company.id.in_(_current_verified_ids(db, auth))),
                               desc(Product.created_at), asc(Product.id))
    elif sort == "moq_asc":
        query = query.order_by(asc(Product.moq), asc(Product.id))
    elif sort == "moq_desc":
        query = query.order_by(desc(Product.moq), asc(Product.id))
    elif sort == "price_asc":
        query = query.order_by(asc(low_price.is_(None)), asc(low_price), desc(Product.created_at), asc(Product.id))
    elif sort == "price_desc":
        query = query.order_by(asc(high_price.is_(None)), desc(high_price), desc(Product.created_at), asc(Product.id))
    elif sort == "verified":
        query = query.order_by(
            desc(Company.id.in_(_current_verified_ids(db, auth))),
            desc(Product.created_at),
            asc(Product.id),
        )
    else:
        query = query.order_by(desc(Product.created_at), asc(Product.id))
    return query


@router.get("/products", response_model=PaginatedResponse[ProductOut])
def search_products(
    request: Request,
    response: Response,
    company_id: Optional[uuid.UUID] = Query(default=None),
    q: Optional[str] = Query(default=None, max_length=160),
    category: Optional[str] = Query(default=None, max_length=80),
    origin_country: Optional[str] = Query(default=None, max_length=80),
    origin_country_name: Optional[str] = Query(default=None, max_length=80),
    destination_country: Optional[str] = Query(default=None, max_length=80),
    hs_code: Optional[str] = Query(default=None, max_length=20),
    min_moq: Optional[Decimal] = Query(default=None, ge=0),
    max_moq: Optional[Decimal] = Query(default=None, ge=0),
    min_price_usd: Optional[Decimal] = Query(default=None, ge=0),
    max_price_usd: Optional[Decimal] = Query(default=None, ge=0),
    has_price: Optional[bool] = Query(default=None),
    specification: Optional[str] = Query(default=None, max_length=120),
    certification: Optional[str] = Query(default=None, max_length=80),
    unit: Optional[str] = Query(default=None, max_length=30),
    availability: Optional[str] = Query(default=None, max_length=30),
    verification_status: Optional[str] = Query(default=None, max_length=30),
    include_demo: bool = Query(default=True),
    sort: str = Query(
        default="newest",
        pattern="^(newest|price_asc|price_desc|moq_asc|moq_desc|verified|relevance)$",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> PaginatedResponse[ProductOut]:
    cache_key = anonymous_catalog_key(request, auth, db)
    if cache_key:
        response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=300"
    else:
        response.headers["Cache-Control"] = "private, no-store"
    cached, generation = public_catalog_cache.lookup(cache_key) if cache_key else (None, None)
    if cached is not None:
        return PaginatedResponse[ProductOut].model_validate_json(cached)
    _restore_rls(db, auth)

    query = _build_filtered_products_query(
        db,
        company_id=company_id,
        auth=auth,
        q=q,
        category=category,
        origin_country=origin_country,
        origin_country_name=origin_country_name,
        destination_country=destination_country,
        hs_code=hs_code,
        min_moq=min_moq,
        max_moq=max_moq,
        min_price_usd=min_price_usd,
        max_price_usd=max_price_usd,
        has_price=has_price,
        specification=specification,
        certification=certification,
        unit=unit,
        availability=availability,
        verification_status=verification_status,
        include_demo=include_demo,
        sort=sort,
    )
    total = query.order_by(None).count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    trust = _trust_map(db, [p.company for p in rows if p.company], auth)
    items = [_to_product_out(p, trust=trust.get(p.company_id, {})) for p in rows]
    result = PaginatedResponse(items=items, total=total, page=page, page_size=page_size)
    if cache_key and generation is not None:
        public_catalog_cache.store(cache_key, result.model_dump_json(), generation)
    return result


@router.get("/products/export")
def export_products_shortlist_csv(
    company_id: Optional[uuid.UUID] = Query(default=None),
    q: Optional[str] = Query(default=None, max_length=160),
    category: Optional[str] = Query(default=None, max_length=80),
    origin_country: Optional[str] = Query(default=None, max_length=80),
    destination_country: Optional[str] = Query(default=None, max_length=80),
    hs_code: Optional[str] = Query(default=None, max_length=20),
    min_moq: Optional[Decimal] = Query(default=None, ge=0),
    max_moq: Optional[Decimal] = Query(default=None, ge=0),
    min_price_usd: Optional[Decimal] = Query(default=None, ge=0),
    max_price_usd: Optional[Decimal] = Query(default=None, ge=0),
    certification: Optional[str] = Query(default=None, max_length=80),
    unit: Optional[str] = Query(default=None, max_length=30),
    availability: Optional[str] = Query(default=None, max_length=30),
    verification_status: Optional[str] = Query(default=None, max_length=30),
    include_demo: bool = Query(default=True),
    sort: str = Query(
        default="newest",
        pattern="^(newest|price_asc|price_desc|moq_asc|moq_desc|verified)$",
    ),
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> Response:
    _restore_rls(db, auth)

    matched = (
        _build_filtered_products_query(
            db,
            company_id=company_id,
            auth=auth,
            q=q,
            category=category,
            origin_country=origin_country,
            destination_country=destination_country,
            hs_code=hs_code,
            min_moq=min_moq,
            max_moq=max_moq,
            min_price_usd=min_price_usd,
            max_price_usd=max_price_usd,
            certification=certification,
            unit=unit,
            availability=availability,
            verification_status=verification_status,
            include_demo=include_demo,
            sort=sort,
        )
        .limit(500)
        .all()
    )

    trust = _trust_map(db, [p.company for p in matched[:500] if p.company], auth)
    rows = [
        [
            str(p.id),
            p.title,
            p.category_slug,
            p.hs_code,
            p.variety_grade or "",
            p.origin_country,
            p.origin_state or "",
            "|".join(p.destination_markets or []),
            str(p.moq),
            p.unit,
            str(p.price_min_usd) if p.price_min_usd is not None else "",
            str(p.price_max_usd) if p.price_max_usd is not None else "",
            p.availability_status,
            p.company.display_name if p.company else "",
            _safe_status(p.company, trust.get(p.company_id, {})) if p.company else "unverified",
            "DEMO" if p.is_demo else "LIVE",
        ]
        for p in matched[:500]
    ]
    csv_body = export_products_csv(rows)
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="agroverse-shortlist.csv"'},
    )


@router.get("/products/{product_id}", response_model=ProductOut)
def get_product(
    product_id: uuid.UUID,
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> ProductOut:
    if auth:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    is_owner = bool(auth and auth.org_id == product.organization_id)
    is_mod = bool(auth and auth.role in {"admin", "moderator"})
    if product.moderation_status != "approved" and not (is_owner or is_mod):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    trust = _trust_map(db, [product.company] if product.company else [], auth)
    return _to_product_out(product, trust=trust.get(product.company_id, {}))


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    request: Request,
    auth: AuthContext = Depends(require_trade_capability("supplier")),
    db: Session = Depends(get_rls_db),
) -> ProductOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    try:
        cat = validate_agricultural_category(
            payload.category_slug,
            title=payload.title,
            description=payload.description,
            hs_code=payload.hs_code,
        )
    except NonAgriculturalCategoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc

    company = db.query(Company).filter(Company.organization_id == auth.org_id).first()
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Company profile required.")

    digits_hs = _normalize_hs(payload.hs_code)
    values = _normalize_listing(payload.model_dump())
    _validate_trade_details(payload.incoterm, payload.incoterms_edition)
    _validate_listing_quality(payload.title, digits_hs, values["unit"], payload.price_min_usd, payload.price_max_usd)
    product = Product(
        company_id=company.id,
        organization_id=auth.org_id,
        title=" ".join(payload.title.split()),
        slug=_slugify(payload.title),
        category_slug=cat.slug,
        hs_code=digits_hs,
        variety_grade=payload.variety_grade,
        description=payload.description,
        origin_country=values["origin_country"],
        origin_state=payload.origin_state,
        destination_markets=values["destination_markets"],
        moq=payload.moq,
        unit=values["unit"],
        price_min_usd=payload.price_min_usd,
        price_max_usd=payload.price_max_usd,
        available_quantity=payload.available_quantity,
        gst_rate_percent=payload.gst_rate_percent,
        incoterm=payload.incoterm,
        incoterms_edition=payload.incoterms_edition,
        named_place=payload.named_place,
        lead_time_days=payload.lead_time_days,
        payment_terms=payload.payment_terms,
        availability_status=payload.availability_status,
        harvest_season=payload.harvest_season,
        packaging_details=payload.packaging_details,
        certifications=payload.certifications,
        moderation_status="approved" if company.moderation_status == "approved" else "pending",
        is_demo=auth.org.is_demo,
    )
    db.add(product)
    db.flush()
    if flag_listing_quality(db, product):
        product.moderation_status = "pending"
    record_audit_log(
        db,
        action="product.created",
        resource_type="product",
        resource_id=str(product.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"category_slug": cat.slug, "hs_code": digits_hs},
    )
    db.commit()
    db.refresh(product)
    trust = _trust_map(db, [company], auth)
    return _to_product_out(product, company, trust.get(company.id, {}))


@router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(
    product_id: uuid.UUID,
    payload: ProductUpdate,
    request: Request,
    auth: AuthContext = Depends(require_trade_capability("supplier")),
    db: Session = Depends(get_rls_db),
) -> ProductOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    if product.organization_id != auth.org_id and auth.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant modification denied.")

    new_cat = payload.category_slug or product.category_slug
    new_title = payload.title or product.title
    new_desc = payload.description if payload.description is not None else product.description
    new_hs = payload.hs_code or product.hs_code
    new_hs = _normalize_hs(new_hs)
    try:
        cat = validate_agricultural_category(
            new_cat, title=new_title, description=new_desc, hs_code=new_hs
        )
    except NonAgriculturalCategoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc

    values = _normalize_listing(payload.model_dump(exclude_unset=True))
    _validate_trade_details(values.get("incoterm", product.incoterm),
                            values.get("incoterms_edition", product.incoterms_edition))
    if any(key in values and values[key] is None for key in
           ("title", "category_slug", "hs_code", "origin_country", "destination_markets", "unit", "moq", "availability_status", "certifications")):
        raise HTTPException(status_code=422, detail="Required listing fields cannot be null.")
    _validate_listing_quality(new_title, new_hs, values.get("unit") or product.unit,
                              values.get("price_min_usd", product.price_min_usd),
                              values.get("price_max_usd", product.price_max_usd))
    for field_name, val in values.items():
        if field_name == "category_slug":
            product.category_slug = cat.slug
        elif field_name == "hs_code" and val:
            product.hs_code = new_hs
        elif field_name == "title" and val:
            product.title = " ".join(val.split())
        elif field_name == "origin_country" and val:
            product.origin_country = val
        elif field_name == "destination_markets" and val is not None:
            product.destination_markets = val
        elif field_name == "unit" and val:
            product.unit = val
        else:
            setattr(product, field_name, val)

    if flag_listing_quality(db, product):
        product.moderation_status = "pending"
    record_audit_log(
        db,
        action="product.updated",
        resource_type="product",
        resource_id=str(product.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    db.refresh(product)
    trust = _trust_map(db, [product.company] if product.company else [], auth)
    return _to_product_out(product, trust=trust.get(product.company_id, {}))


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(require_trade_capability("supplier")),
    db: Session = Depends(get_rls_db),
) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    if product.organization_id != auth.org_id and auth.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant deletion denied.")
    db.delete(product)
    record_audit_log(
        db,
        action="product.deleted",
        resource_type="product",
        resource_id=str(product_id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()


@router.get("/companies", response_model=PaginatedResponse[CompanyPublicOut])
def list_companies(
    request: Request,
    response: Response,
    q: Optional[str] = Query(default=None, max_length=160),
    company_type: Optional[str] = Query(default=None, pattern="^(buyer|supplier|both)$"),
    country_code: Optional[str] = Query(default=None, max_length=80),
    country_name: Optional[str] = Query(default=None, max_length=80),
    category: Optional[str] = Query(default=None, max_length=80),
    hs_code: Optional[str] = Query(default=None, pattern=r"^\d{4,10}$"),
    verification_status: Optional[str] = Query(default=None, max_length=30),
    include_demo: bool = Query(default=True),
    sort: str = Query(default="verified", pattern="^(verified|name_asc|newest)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> PaginatedResponse[CompanyPublicOut]:
    cache_key = anonymous_catalog_key(request, auth, db)
    if cache_key:
        response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=300"
    else:
        response.headers["Cache-Control"] = "private, no-store"
    cached, generation = public_catalog_cache.lookup(cache_key) if cache_key else (None, None)
    if cached is not None:
        result = PaginatedResponse[CompanyPublicOut].model_validate_json(cached)
        return _restore_public_contacts(db, result) if result.items else result
    _restore_rls(db, auth)

    query = db.query(Company)
    if not auth or auth.role not in {"admin", "moderator"}:
        if auth:
            query = query.filter(
                or_(Company.moderation_status == "approved", Company.organization_id == auth.org_id)
            )
        else:
            query = query.filter(Company.moderation_status == "approved")

    if not include_demo:
        query = query.filter(Company.is_demo.is_(False))
    if company_type:
        query = query.filter(or_(Company.company_type == company_type, Company.company_type == "both"))
    if country_code:
        query = query.filter(or_(Company.country.ilike(country_code.strip()), Company.country.ilike(country_name.strip()))
                             if country_name else Company.country.ilike(country_code.strip()))
    if verification_status:
        value = verification_status.strip().lower()
        query = query.filter(Company.id.in_(_current_verified_ids(db, auth))) if value == "verified" else query.filter(Company.verification_status == value)
    if category:
        norm = normalize_category_slug(category)
        query = query.filter(_json_array_contains(db, Company.primary_categories, norm))
    if hs_code:
        # Company profiles declare categories, not exact HS codes. Match the
        # corresponding category and leave exact classification unconfirmed.
        hs_category = _profile_category_for_hs(hs_code)
        query = query.filter(_json_array_contains(db, Company.primary_categories, hs_category)) if hs_category else query.filter(False)
    if q:
        term = f"%{q.strip()}%"
        words = set(re.findall(r"[a-z]+", q.lower()))
        keywords = {keyword: code for keyword, code, _, _ in KEYWORD_HS_MAP}
        qualifiers = {"organic", "fresh", "raw", "dried", "milled", "white", "brown"}
        matched_categories = {
            category for word in words if word in keywords
            if (category := _profile_category_for_hs(keywords[word]))
        } if words and words <= (set(keywords) | qualifiers) else set()
        matched_categories.update(
            category for word in commodity_terms(q) if word in keywords
            if (category := _profile_category_for_hs(keywords[word]))
        )
        query = query.filter(
            or_(Company.display_name.ilike(term), Company.description.ilike(term), Company.city.ilike(term),
                Company.country.ilike(term),
                cast(Company.primary_categories, Text).ilike(term),
                *(_json_array_contains(db, Company.primary_categories, category) for category in matched_categories))
        )

    if sort == "name_asc":
        query = query.order_by(asc(Company.display_name), asc(Company.id))
    elif sort == "newest":
        query = query.order_by(desc(Company.created_at), asc(Company.id))
    else:
        query = query.order_by(desc(Company.id.in_(_current_verified_ids(db, auth))), asc(Company.display_name), asc(Company.id))

    total = query.order_by(None).count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    company_ids = [c.id for c in rows]
    counts = _company_product_counts(db, company_ids, approved_only=True)
    trust = _trust_map(db, rows, auth)
    result = PaginatedResponse(
        items=[
            _to_company_public(
                c,
                product_count=counts.get(c.id, 0),
                verified_badges=_badges(trust.get(c.id, {})),
                verification_checked_at=max((v["checked_at"] for v in trust.get(c.id, {}).get("claims", []) if v["status"] == "verified"), default=None),
                trust=trust.get(c.id, {}),
            )
            for c in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )
    if cache_key and generation is not None:
        public_catalog_cache.store(cache_key, _without_cached_contacts(result).model_dump_json(), generation)
    return result


@router.get("/companies/me", response_model=CompanyPrivateOut)
def get_my_company(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> CompanyPrivateOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    company = db.query(Company).filter(Company.organization_id == auth.org_id).first()
    if not company:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company profile not found.")
    counts = _company_product_counts(db, [company.id], approved_only=False)
    trust = _trust_map(db, [company], auth).get(company.id, {})
    return _to_company_private(
        company,
        product_count=counts.get(company.id, 0),
        verified_badges=_badges(trust),
        trust=trust,
    )


@router.get("/companies/{company_id}", response_model=CompanyPublicOut | CompanyPrivateOut)
def get_company(
    company_id: uuid.UUID,
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> CompanyPublicOut | CompanyPrivateOut:
    _restore_rls(db, auth)
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found.")

    from app.services.workspace_policy import permits
    is_owner = bool(auth and auth.org_id == company.organization_id and permits(auth.membership, "company.manage"))
    is_mod = bool(auth and auth.role in {"admin", "moderator"})
    if company.moderation_status != "approved" and not (is_owner or is_mod):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found.")

    counts = _company_product_counts(db, [company.id], approved_only=not (is_owner or is_mod))
    trust = _trust_map(db, [company], auth).get(company.id, {})
    if is_owner or is_mod:
        return _to_company_private(
            company,
            product_count=counts.get(company.id, 0),
            verified_badges=_badges(trust),
            trust=trust,
        )
    return _to_company_public(
        company,
        product_count=counts.get(company.id, 0),
        verified_badges=_badges(trust),
        verification_checked_at=max((v["checked_at"] for v in trust.get("claims", []) if v["status"] == "verified"), default=None),
        trust=trust,
    )


@router.patch("/companies/{company_id}", response_model=CompanyPrivateOut)
def update_company(
    company_id: uuid.UUID,
    payload: CompanyCreateOrUpdate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> CompanyPrivateOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found.")
    if company.organization_id != auth.org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant update denied.")
    if auth.role == "moderator" or not (auth.membership.is_primary or auth.role == "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization editor permission required.")

    data = payload.model_dump(exclude_unset=True)
    if "show_public_rfqs" in data:
        if data["show_public_rfqs"] is None or (data["show_public_rfqs"] and company.company_type not in {"buyer", "both"}):
            raise HTTPException(status_code=422, detail="Public RFQ association requires a buyer profile and a boolean preference.")
    if data.get("country") is not None:
        try:
            data["country"] = normalize_country(data["country"])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if "company_type" in data and data["company_type"] != company.company_type:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Marketplace role changes require administrator review.")
    if any(key in data and data[key] != getattr(company, key)
           for key in ("legal_name", "country", "iec_number", "gstin_number", "apeda_rcmc_number")):
        invalidate_identity_verification(db, company)
    if "primary_categories" in data and data["primary_categories"] is not None:
        normalized = []
        for cat_slug in data["primary_categories"]:
            try:
                normalized.append(validate_agricultural_category(cat_slug).slug)
            except NonAgriculturalCategoryError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail={"code": exc.code, "message": str(exc)},
                ) from exc
        data["primary_categories"] = normalized

    for k, v in data.items():
        setattr(company, k, v)
    if data.get("legal_name"):
        auth.org.name = data["legal_name"]
    if data.get("country"):
        auth.org.country = data["country"]
    if any(k in data for k in ("legal_name", "country")):
        flag_company_duplicate(db, company)

    record_audit_log(
        db,
        action="company.updated",
        resource_type="company",
        resource_id=str(company.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    db.refresh(company)
    counts = _company_product_counts(db, [company.id], approved_only=False)
    trust = _trust_map(db, [company], auth).get(company.id, {})
    return _to_company_private(
        company,
        product_count=counts.get(company.id, 0),
        verified_badges=_badges(trust),
        trust=trust,
    )
