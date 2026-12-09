"""Public & supplier catalog routes: categories, product search, CSV export, companies."""

from __future__ import annotations

import re
import secrets
import uuid
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session

from app.core.categories import (
    NonAgriculturalCategoryError,
    list_categories,
    normalize_category_slug,
    validate_agricultural_category,
)
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_optional_auth, get_rls_db, require_roles
from app.models import Company, Product
from app.schemas.catalog import (
    CategoryOut,
    CompanyCreateOrUpdate,
    CompanyPrivateOut,
    CompanyPublicOut,
    ProductCreate,
    ProductDisclosureOut,
    ProductOut,
    ProductUpdate,
)
from app.schemas.common import PaginatedResponse
from app.services.audit import record_audit_log
from app.services.csv_export import export_products_csv

router = APIRouter(tags=["catalog"])


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return f"{s[:80] or 'item'}-{secrets.token_hex(3)}"


def _to_company_public(company: Company) -> CompanyPublicOut:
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
        verification_status=company.verification_status,
        moderation_status=company.moderation_status,
        is_demo=company.is_demo,
        created_at=company.created_at,
    )


def _to_product_out(product: Product, company: Optional[Company] = None) -> ProductOut:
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
        availability_status=product.availability_status,
        harvest_season=product.harvest_season,
        packaging_details=product.packaging_details,
        certifications=product.certifications or [],
        moderation_status=product.moderation_status,
        is_demo=product.is_demo,
        supplier_name=comp.display_name if comp else None,
        supplier_verification_status=comp.verification_status if comp else None,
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


def _filtered_products_query(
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
    unit: Optional[str],
    availability: Optional[str],
    verification_status: Optional[str],
    include_demo: bool,
):
    query = db.query(Product).join(Company, Product.company_id == Company.id)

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
        query = query.filter(
            or_(
                Product.title.ilike(term),
                Product.description.ilike(term),
                Product.variety_grade.ilike(term),
                Product.hs_code.ilike(term),
            )
        )
    if category:
        norm = normalize_category_slug(category)
        query = query.filter(Product.category_slug == norm)
    if origin_country:
        query = query.filter(Product.origin_country.ilike(origin_country.strip()))
    if hs_code:
        digits = re.sub(r"[^0-9]", "", hs_code)
        query = query.filter(Product.hs_code.startswith(digits))
    if min_moq is not None:
        query = query.filter(Product.moq >= min_moq)
    if max_moq is not None:
        query = query.filter(Product.moq <= max_moq)
    if unit:
        query = query.filter(Product.unit.ilike(unit.strip()))
    if availability:
        query = query.filter(Product.availability_status == availability.strip().lower())
    if verification_status:
        query = query.filter(Company.verification_status == verification_status.strip().lower())

    rows = query.all()
    if destination_country:
        dest = destination_country.strip().upper()
        rows = [
            p
            for p in rows
            if any(
                m.upper() in {dest, "GLOBAL"} for m in (p.destination_markets or [])
            )
        ]
    return rows


@router.get("/products", response_model=PaginatedResponse[ProductOut])
def search_products(
    q: Optional[str] = Query(default=None, max_length=160),
    category: Optional[str] = Query(default=None, max_length=80),
    origin_country: Optional[str] = Query(default=None, max_length=80),
    destination_country: Optional[str] = Query(default=None, max_length=80),
    hs_code: Optional[str] = Query(default=None, max_length=20),
    min_moq: Optional[Decimal] = Query(default=None, ge=0),
    max_moq: Optional[Decimal] = Query(default=None, ge=0),
    unit: Optional[str] = Query(default=None, max_length=30),
    availability: Optional[str] = Query(default=None, max_length=30),
    verification_status: Optional[str] = Query(default=None, max_length=30),
    include_demo: bool = Query(default=True),
    sort: str = Query(default="newest", pattern="^(newest|moq_asc|moq_desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> PaginatedResponse[ProductOut]:
    if auth:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    else:
        set_rls_context(db, role="anonymous", bypass=False)

    matched = _filtered_products_query(
        db,
        auth=auth,
        q=q,
        category=category,
        origin_country=origin_country,
        destination_country=destination_country,
        hs_code=hs_code,
        min_moq=min_moq,
        max_moq=max_moq,
        unit=unit,
        availability=availability,
        verification_status=verification_status,
        include_demo=include_demo,
    )
    if sort == "moq_asc":
        matched.sort(key=lambda p: p.moq)
    elif sort == "moq_desc":
        matched.sort(key=lambda p: p.moq, reverse=True)
    else:
        matched.sort(key=lambda p: p.created_at, reverse=True)

    total = len(matched)
    start = (page - 1) * page_size
    items = [_to_product_out(p) for p in matched[start : start + page_size]]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/products/export")
def export_products_shortlist_csv(
    q: Optional[str] = Query(default=None, max_length=160),
    category: Optional[str] = Query(default=None, max_length=80),
    origin_country: Optional[str] = Query(default=None, max_length=80),
    destination_country: Optional[str] = Query(default=None, max_length=80),
    hs_code: Optional[str] = Query(default=None, max_length=20),
    min_moq: Optional[Decimal] = Query(default=None, ge=0),
    max_moq: Optional[Decimal] = Query(default=None, ge=0),
    unit: Optional[str] = Query(default=None, max_length=30),
    availability: Optional[str] = Query(default=None, max_length=30),
    verification_status: Optional[str] = Query(default=None, max_length=30),
    include_demo: bool = Query(default=True),
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> Response:
    if auth:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    else:
        set_rls_context(db, role="anonymous", bypass=False)

    matched = _filtered_products_query(
        db,
        auth=auth,
        q=q,
        category=category,
        origin_country=origin_country,
        destination_country=destination_country,
        hs_code=hs_code,
        min_moq=min_moq,
        max_moq=max_moq,
        unit=unit,
        availability=availability,
        verification_status=verification_status,
        include_demo=include_demo,
    )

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
            p.company.verification_status if p.company else "unverified",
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
    return _to_product_out(product)


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    request: Request,
    auth: AuthContext = Depends(require_roles("supplier", "admin")),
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
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc

    company = db.query(Company).filter(Company.organization_id == auth.org_id).first()
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Company profile required.")

    digits_hs = re.sub(r"[^0-9]", "", payload.hs_code)
    product = Product(
        company_id=company.id,
        organization_id=auth.org_id,
        title=payload.title.strip(),
        slug=_slugify(payload.title),
        category_slug=cat.slug,
        hs_code=digits_hs,
        variety_grade=payload.variety_grade,
        description=payload.description,
        origin_country=payload.origin_country.strip().upper(),
        origin_state=payload.origin_state,
        destination_markets=[m.strip().upper() for m in payload.destination_markets],
        moq=payload.moq,
        unit=payload.unit.strip().lower(),
        price_min_usd=payload.price_min_usd,
        price_max_usd=payload.price_max_usd,
        availability_status=payload.availability_status,
        harvest_season=payload.harvest_season,
        packaging_details=payload.packaging_details,
        certifications=payload.certifications,
        moderation_status="approved" if company.moderation_status == "approved" else "pending",
        is_demo=auth.org.is_demo,
    )
    db.add(product)
    db.flush()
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
    return _to_product_out(product, company)


@router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(
    product_id: uuid.UUID,
    payload: ProductUpdate,
    request: Request,
    auth: AuthContext = Depends(require_roles("supplier", "admin")),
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
    try:
        cat = validate_agricultural_category(
            new_cat, title=new_title, description=new_desc, hs_code=new_hs
        )
    except NonAgriculturalCategoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc

    for field_name, val in payload.model_dump(exclude_unset=True).items():
        if field_name == "category_slug":
            product.category_slug = cat.slug
        elif field_name == "hs_code" and val:
            product.hs_code = re.sub(r"[^0-9]", "", val)
        else:
            setattr(product, field_name, val)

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
    return _to_product_out(product)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(require_roles("supplier", "admin")),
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
    q: Optional[str] = Query(default=None, max_length=160),
    company_type: Optional[str] = Query(default=None, pattern="^(buyer|supplier|both)$"),
    country_code: Optional[str] = Query(default=None, max_length=80),
    category: Optional[str] = Query(default=None, max_length=80),
    verification_status: Optional[str] = Query(default=None, max_length=30),
    include_demo: bool = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> PaginatedResponse[CompanyPublicOut]:
    if auth:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    else:
        set_rls_context(db, role="anonymous", bypass=False)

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
        query = query.filter(Company.country.ilike(country_code.strip()))
    if verification_status:
        query = query.filter(Company.verification_status == verification_status.strip().lower())
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(Company.display_name.ilike(term), Company.description.ilike(term)))

    rows = query.order_by(desc(Company.verification_status == "verified"), asc(Company.display_name)).all()
    if category:
        norm = normalize_category_slug(category)
        rows = [c for c in rows if norm in (c.primary_categories or [])]

    total = len(rows)
    start = (page - 1) * page_size
    return PaginatedResponse(
        items=[_to_company_public(c) for c in rows[start : start + page_size]],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/companies/{company_id}", response_model=CompanyPublicOut | CompanyPrivateOut)
def get_company(
    company_id: uuid.UUID,
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> CompanyPublicOut | CompanyPrivateOut:
    if auth:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found.")

    is_owner = bool(auth and auth.org_id == company.organization_id)
    is_mod = bool(auth and auth.role in {"admin", "moderator"})
    if company.moderation_status != "approved" and not (is_owner or is_mod):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found.")

    if is_owner or is_mod:
        return CompanyPrivateOut(
            **_to_company_public(company).model_dump(),
            legal_name=company.legal_name,
            show_contact_publicly=company.show_contact_publicly,
            iec_number=company.iec_number,
            gstin_number=company.gstin_number,
            apeda_rcmc_number=company.apeda_rcmc_number,
        )
    return _to_company_public(company)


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
    if company.organization_id != auth.org_id and auth.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant update denied.")

    data = payload.model_dump(exclude_unset=True)
    if "primary_categories" in data and data["primary_categories"] is not None:
        normalized = []
        for cat_slug in data["primary_categories"]:
            try:
                normalized.append(validate_agricultural_category(cat_slug).slug)
            except NonAgriculturalCategoryError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail={"code": exc.code, "message": str(exc)},
                ) from exc
        data["primary_categories"] = normalized

    for k, v in data.items():
        setattr(company, k, v)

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
    return CompanyPrivateOut(
        **_to_company_public(company).model_dump(),
        legal_name=company.legal_name,
        show_contact_publicly=company.show_contact_publicly,
        iec_number=company.iec_number,
        gstin_number=company.gstin_number,
        apeda_rcmc_number=company.apeda_rcmc_number,
    )
