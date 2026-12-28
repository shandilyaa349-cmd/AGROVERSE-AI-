"""Wave A marketplace trust routes: ProductMedia, ProductPriceTier, OrderReview, and SampleOrder."""

from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_optional_auth, get_rls_db
from app.models import (
    Company,
    OrderRecord,
    OrderReview,
    Product,
    ProductMedia,
    ProductPriceTier,
    SampleOrder,
    StoredFile,
)
from app.security.authorization import assert_stored_file_allowed_for_parties
from app.security.sanitization import AllowedUploadPolicy, UploadValidationError, validate_upload
from app.services.audit import record_audit_log
from app.services.idempotency import hash_request_payload, lookup_idempotency, record_idempotency
from app.services.storage import (
    delete_private_object_async,
    get_storage,
    read_private_bytes_async,
    save_private_upload_async,
)

router = APIRouter(tags=["marketplace-trust"])

MAX_MEDIA_PER_PRODUCT = 12
_MEDIA_POLICY = AllowedUploadPolicy(
    allowed_extensions=frozenset({".jpg", ".jpeg", ".png", ".webp", ".pdf"}),
    allowed_mime_types=frozenset({"image/jpeg", "image/png", "image/webp", "application/pdf"}),
    max_bytes=10 * 1024 * 1024,
)

_SAMPLE_TRANSITIONS: dict[str, dict[str, set[str]]] = {
    "supplier": {
        "requested": {"approved", "rejected"},
        "approved": {"dispatched", "rejected"},
    },
    "buyer": {
        "requested": {"cancelled"},
        "approved": {"cancelled"},
        "dispatched": {"received"},
    },
}


class ProductMediaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    file_id: Optional[uuid.UUID] = None
    media_type: str
    caption: Optional[str] = None
    sort_order: int
    is_primary: bool
    download_url: Optional[str] = None
    created_at: datetime


class ProductMediaPatch(BaseModel):
    caption: Optional[str] = Field(default=None, max_length=240)
    sort_order: Optional[int] = Field(default=None, ge=0, le=1000)
    is_primary: Optional[bool] = None


class PriceTierIn(BaseModel):
    min_quantity: Decimal = Field(gt=0)
    max_quantity: Optional[Decimal] = Field(default=None, gt=0)
    unit_price: Decimal = Field(gt=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    incoterm: Optional[str] = Field(default=None, max_length=16)
    valid_until: Optional[date] = None

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("max_quantity")
    @classmethod
    def _check_range(cls, value: Optional[Decimal], info) -> Optional[Decimal]:
        min_q = info.data.get("min_quantity")
        if value is not None and min_q is not None and value < min_q:
            raise ValueError("max_quantity must be greater than or equal to min_quantity.")
        return value


class PriceTierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    min_quantity: Decimal
    max_quantity: Optional[Decimal] = None
    unit_price: Decimal
    currency: str
    incoterm: Optional[str] = None
    valid_until: Optional[date] = None
    created_at: datetime


class OrderReviewCreate(BaseModel):
    rating_overall: int = Field(ge=1, le=5)
    rating_quality: int = Field(ge=1, le=5)
    rating_packaging: int = Field(ge=1, le=5)
    rating_communication: int = Field(ge=1, le=5)
    comment: Optional[str] = Field(default=None, max_length=2000)


class OrderReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    rating_overall: int
    rating_quality: int
    rating_packaging: int
    rating_communication: int
    comment: Optional[str] = None
    verified_order: bool = True
    created_at: datetime


class CompanyReviewsSummaryOut(BaseModel):
    company_id: uuid.UUID
    total_reviews: int
    avg_overall: Optional[float] = None
    avg_quality: Optional[float] = None
    avg_packaging: Optional[float] = None
    avg_communication: Optional[float] = None
    items: list[OrderReviewOut]


class SampleOrderCreate(BaseModel):
    product_id: uuid.UUID
    quantity: Decimal = Field(gt=0, le=1000)
    unit: Literal["kg", "g", "packet"] = "kg"
    shipping_address_note: Optional[str] = Field(default=None, max_length=1000)
    notes: Optional[str] = Field(default=None, max_length=1000)


class SampleOrderPatch(BaseModel):
    status: Literal["approved", "dispatched", "received", "cancelled", "rejected"]
    courier_reference: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=1000)


class SampleOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sample_number: str
    product_id: uuid.UUID
    buyer_org_id: uuid.UUID
    supplier_org_id: uuid.UUID
    quantity: Decimal
    unit: str
    shipping_address_note: Optional[str] = None
    courier_reference: Optional[str] = None
    status: str
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


def _restore_rls(db: Session, auth: Optional[AuthContext]) -> None:
    if auth:
        set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    else:
        set_rls_context(db, role="anonymous", bypass=False)


def _get_visible_product(db: Session, product_id: uuid.UUID, auth: Optional[AuthContext]) -> Product:
    _restore_rls(db, auth)
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    is_owner = auth is not None and product.organization_id == auth.org_id
    is_admin = auth is not None and auth.role in {"admin", "moderator"}
    if product.moderation_status != "approved" and not (is_owner or is_admin):
        raise HTTPException(status_code=404, detail="Product not found.")
    return product


def _get_owned_product(db: Session, product_id: uuid.UUID, auth: AuthContext) -> Product:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    if product.organization_id != auth.org_id and auth.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized to modify this product.")
    return product


def _media_out(item: ProductMedia) -> ProductMediaOut:
    url = f"/api/v1/products/{item.product_id}/media/{item.id}/content" if item.file_id else None
    return ProductMediaOut(
        id=item.id,
        product_id=item.product_id,
        file_id=item.file_id,
        media_type=item.media_type,
        caption=item.caption,
        sort_order=item.sort_order,
        is_primary=item.is_primary,
        download_url=url,
        created_at=item.created_at,
    )


# ─────────────────────────── Product Media Gallery ───────────────────────────


@router.get("/products/{product_id}/media", response_model=list[ProductMediaOut])
def list_product_media(
    product_id: uuid.UUID,
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> list[ProductMediaOut]:
    _get_visible_product(db, product_id, auth)
    rows = (
        db.query(ProductMedia)
        .filter(ProductMedia.product_id == product_id)
        .order_by(ProductMedia.is_primary.desc(), ProductMedia.sort_order.asc(), ProductMedia.created_at.asc())
        .all()
    )
    return [_media_out(r) for r in rows]


@router.get("/products/{product_id}/media/{media_id}/content")
async def get_product_media_content(
    product_id: uuid.UUID,
    media_id: uuid.UUID,
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> Response:
    _get_visible_product(db, product_id, auth)
    media = (
        db.query(ProductMedia)
        .filter(ProductMedia.id == media_id, ProductMedia.product_id == product_id)
        .first()
    )
    if not media or not media.file_id:
        raise HTTPException(status_code=404, detail="Media item not found.")
    stored = assert_stored_file_allowed_for_parties(
        db.get(StoredFile, media.file_id),
        allowed_org_ids=(media.organization_id,),
        require_clean=True,
        detail="Stored file not found.",
    )
    data = await read_private_bytes_async(get_storage(), stored.storage_key)
    return Response(
        content=data,
        media_type=stored.content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=3600",
        },
    )


@router.post("/products/{product_id}/media", response_model=ProductMediaOut, status_code=status.HTTP_201_CREATED)
async def upload_product_media(
    product_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    media_type: Literal["image", "lab_report", "packaging_spec"] = Form("image"),
    caption: Optional[str] = Form(None),
    is_primary: bool = Form(False),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> ProductMediaOut:
    product = _get_owned_product(db, product_id, auth)
    count = db.query(func.count(ProductMedia.id)).filter(ProductMedia.product_id == product_id).scalar() or 0
    if count >= MAX_MEDIA_PER_PRODUCT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {MAX_MEDIA_PER_PRODUCT} media items allowed per product.",
        )
    content = await file.read()
    try:
        validated = validate_upload(
            filename=file.filename or "upload",
            content_type=file.content_type or "application/octet-stream",
            data=content,
            policy=_MEDIA_POLICY,
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    stored_obj = await save_private_upload_async(
        get_storage(),
        org_id=product.organization_id,
        purpose="product_spec",
        filename=validated.safe_filename,
        content_type=validated.content_type,
        data=content,
        max_bytes=10 * 1024 * 1024,
    )
    stored = StoredFile(
        organization_id=product.organization_id,
        uploaded_by_user_id=auth.user_id,
        purpose="product_spec",
        original_filename=stored_obj.safe_filename,
        content_type=stored_obj.content_type,
        size_bytes=stored_obj.size_bytes,
        sha256_hex=stored_obj.sha256_hex,
        storage_key=stored_obj.storage_key,
        quarantine_status=stored_obj.quarantine_status,
        is_private=True,
    )
    db.add(stored)
    db.flush()

    if is_primary:
        db.query(ProductMedia).filter(
            ProductMedia.product_id == product_id, ProductMedia.is_primary.is_(True)
        ).update({"is_primary": False})

    media = ProductMedia(
        product_id=product_id,
        organization_id=product.organization_id,
        file_id=stored.id,
        media_type=media_type,
        caption=(caption or "").strip()[:240] or None,
        sort_order=int(count),
        is_primary=is_primary or (media_type == "image" and count == 0),
    )
    db.add(media)
    record_audit_log(
        db,
        action="product_media.uploaded",
        resource_type="product_media",
        resource_id=str(media.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"product_id": str(product_id), "media_type": media_type},
    )
    db.commit()
    db.refresh(media)
    return _media_out(media)


@router.patch("/products/{product_id}/media/{media_id}", response_model=ProductMediaOut)
def update_product_media(
    product_id: uuid.UUID,
    media_id: uuid.UUID,
    payload: ProductMediaPatch,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> ProductMediaOut:
    _get_owned_product(db, product_id, auth)
    media = (
        db.query(ProductMedia)
        .filter(ProductMedia.id == media_id, ProductMedia.product_id == product_id)
        .first()
    )
    if not media:
        raise HTTPException(status_code=404, detail="Media item not found.")
    if payload.caption is not None:
        media.caption = payload.caption.strip()[:240] or None
    if payload.sort_order is not None:
        media.sort_order = payload.sort_order
    if payload.is_primary is True:
        db.query(ProductMedia).filter(
            ProductMedia.product_id == product_id, ProductMedia.is_primary.is_(True)
        ).update({"is_primary": False})
        media.is_primary = True
    elif payload.is_primary is False:
        media.is_primary = False
    db.commit()
    db.refresh(media)
    return _media_out(media)


@router.delete("/products/{product_id}/media/{media_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product_media(
    product_id: uuid.UUID,
    media_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> None:
    _get_owned_product(db, product_id, auth)
    media = (
        db.query(ProductMedia)
        .filter(ProductMedia.id == media_id, ProductMedia.product_id == product_id)
        .first()
    )
    if not media:
        raise HTTPException(status_code=404, detail="Media item not found.")
    storage_key = None
    stored = db.get(StoredFile, media.file_id) if media.file_id else None
    if stored and stored.organization_id == media.organization_id:
        storage_key = stored.storage_key
    else:
        stored = None
    db.delete(media)
    if stored:
        db.delete(stored)
    db.commit()
    if storage_key:
        await delete_private_object_async(get_storage(), storage_key)


# ─────────────────────────── Tiered MOQ Pricing ───────────────────────────


@router.get("/products/{product_id}/price-tiers", response_model=list[PriceTierOut])
def list_price_tiers(
    product_id: uuid.UUID,
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> list[PriceTierOut]:
    _get_visible_product(db, product_id, auth)
    rows = (
        db.query(ProductPriceTier)
        .filter(ProductPriceTier.product_id == product_id)
        .order_by(ProductPriceTier.min_quantity.asc())
        .all()
    )
    return [PriceTierOut.model_validate(r) for r in rows]


@router.put("/products/{product_id}/price-tiers", response_model=list[PriceTierOut])
def replace_price_tiers(
    product_id: uuid.UUID,
    tiers: list[PriceTierIn],
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[PriceTierOut]:
    product = _get_owned_product(db, product_id, auth)
    if len(tiers) > 10:
        raise HTTPException(status_code=422, detail="At most 10 price tiers allowed per product.")
    ordered = sorted(tiers, key=lambda t: t.min_quantity)
    for idx in range(len(ordered) - 1):
        current, nxt = ordered[idx], ordered[idx + 1]
        if current.max_quantity is None or current.max_quantity >= nxt.min_quantity:
            raise HTTPException(
                status_code=422,
                detail="Price tier quantity ranges must not overlap.",
            )
    db.query(ProductPriceTier).filter(ProductPriceTier.product_id == product_id).delete(
        synchronize_session=False
    )
    created: list[ProductPriceTier] = []
    for item in ordered:
        row = ProductPriceTier(
            product_id=product_id,
            organization_id=product.organization_id,
            min_quantity=item.min_quantity,
            max_quantity=item.max_quantity,
            unit_price=item.unit_price,
            currency=item.currency,
            incoterm=item.incoterm.strip().upper() if item.incoterm else None,
            valid_until=item.valid_until,
        )
        db.add(row)
        created.append(row)
    db.commit()
    for row in created:
        db.refresh(row)
    return [PriceTierOut.model_validate(r) for r in created]


# ─────────────────────────── Verified Order Reviews ───────────────────────────


@router.post("/orders/{order_id}/review", response_model=OrderReviewOut, status_code=status.HTTP_201_CREATED)
def create_order_review(
    order_id: uuid.UUID,
    payload: OrderReviewCreate,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> OrderReviewOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    order = db.get(OrderRecord, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.buyer_org_id != auth.org_id:
        raise HTTPException(status_code=403, detail="Only the buying organization may review this order.")
    if order.status != "delivered":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Verified reviews are only allowed after the order is marked delivered.",
        )
    existing = db.query(OrderReview).filter(OrderReview.order_id == order_id).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A verified review has already been submitted for this order.",
        )
    review = OrderReview(
        order_id=order.id,
        buyer_org_id=order.buyer_org_id,
        supplier_org_id=order.supplier_org_id,
        reviewer_user_id=auth.user_id,
        rating_overall=payload.rating_overall,
        rating_quality=payload.rating_quality,
        rating_packaging=payload.rating_packaging,
        rating_communication=payload.rating_communication,
        comment=(payload.comment or "").strip() or None,
        moderation_status="published",
    )
    db.add(review)
    record_audit_log(
        db,
        action="order_review.created",
        resource_type="order_review",
        resource_id=str(review.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"order_id": str(order.id), "rating_overall": payload.rating_overall},
    )
    db.commit()
    db.refresh(review)
    return OrderReviewOut.model_validate(review)


@router.get("/companies/{company_id}/reviews", response_model=CompanyReviewsSummaryOut)
def list_company_reviews(
    company_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> CompanyReviewsSummaryOut:
    _restore_rls(db, auth)
    company = db.get(Company, company_id)
    if not company or (
        company.moderation_status != "approved"
        and (auth is None or (company.organization_id != auth.org_id and auth.role not in {"admin", "moderator"}))
    ):
        raise HTTPException(status_code=404, detail="Company not found.")
    agg = (
        db.query(
            func.count(OrderReview.id),
            func.avg(OrderReview.rating_overall),
            func.avg(OrderReview.rating_quality),
            func.avg(OrderReview.rating_packaging),
            func.avg(OrderReview.rating_communication),
        )
        .filter(
            OrderReview.supplier_org_id == company.organization_id,
            OrderReview.moderation_status == "published",
        )
        .one()
    )
    rows = (
        db.query(OrderReview)
        .filter(
            OrderReview.supplier_org_id == company.organization_id,
            OrderReview.moderation_status == "published",
        )
        .order_by(OrderReview.created_at.desc())
        .limit(limit)
        .all()
    )
    def _round(v) -> Optional[float]:
        return round(float(v), 2) if v is not None else None
    return CompanyReviewsSummaryOut(
        company_id=company_id,
        total_reviews=int(agg[0] or 0),
        avg_overall=_round(agg[1]),
        avg_quality=_round(agg[2]),
        avg_packaging=_round(agg[3]),
        avg_communication=_round(agg[4]),
        items=[OrderReviewOut.model_validate(r) for r in rows],
    )


# ─────────────────────────── Sample Orders (No Live Payment) ───────────────────────────


@router.post("/samples", response_model=SampleOrderOut, status_code=status.HTTP_201_CREATED)
def create_sample_order(
    payload: SampleOrderCreate,
    request: Request,
    response: Response,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> SampleOrderOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    req_hash = hash_request_payload(payload.model_dump(mode="json"))
    replayed = lookup_idempotency(
        db,
        org_id=auth.org_id,
        method="POST",
        path=request.url.path,
        idempotency_key=idempotency_key,
        request_hash=req_hash,
    )
    if replayed is not None:
        code, body = replayed
        response.status_code = code
        return SampleOrderOut.model_validate(body)

    product = db.get(Product, payload.product_id)
    if not product or product.moderation_status != "approved":
        raise HTTPException(status_code=404, detail="Approved product not found.")
    if product.organization_id == auth.org_id:
        raise HTTPException(status_code=400, detail="Cannot request a sample from your own organization.")

    sample = SampleOrder(
        sample_number=f"SMP-{datetime.now(timezone.utc).strftime('%Y%m')}-{secrets.token_hex(3).upper()}",
        product_id=product.id,
        buyer_org_id=auth.org_id,
        supplier_org_id=product.organization_id,
        requested_by_user_id=auth.user_id,
        quantity=payload.quantity,
        unit=payload.unit,
        shipping_address_note=(payload.shipping_address_note or "").strip() or None,
        status="requested",
        notes=(payload.notes or "").strip() or None,
    )
    db.add(sample)
    db.flush()
    out = SampleOrderOut.model_validate(sample)
    record_idempotency(
        db,
        org_id=auth.org_id,
        user_id=auth.user_id,
        method="POST",
        path=request.url.path,
        idempotency_key=idempotency_key,
        request_hash=req_hash,
        status_code=status.HTTP_201_CREATED,
        response_body=out.model_dump(mode="json"),
    )
    record_audit_log(
        db,
        action="sample_order.created",
        resource_type="sample_order",
        resource_id=str(sample.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"product_id": str(product.id), "sample_number": sample.sample_number},
    )
    db.commit()
    return out


@router.get("/samples", response_model=list[SampleOrderOut])
def list_sample_orders(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> list[SampleOrderOut]:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    rows = (
        db.query(SampleOrder)
        .filter((SampleOrder.buyer_org_id == auth.org_id) | (SampleOrder.supplier_org_id == auth.org_id))
        .order_by(SampleOrder.created_at.desc())
        .limit(100)
        .all()
    )
    return [SampleOrderOut.model_validate(r) for r in rows]


@router.patch("/samples/{sample_id}", response_model=SampleOrderOut)
def update_sample_order(
    sample_id: uuid.UUID,
    payload: SampleOrderPatch,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> SampleOrderOut:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    sample = db.get(SampleOrder, sample_id)
    if not sample:
        raise HTTPException(status_code=404, detail="Sample request not found.")
    party = (
        "supplier"
        if auth.org_id == sample.supplier_org_id
        else "buyer"
        if auth.org_id == sample.buyer_org_id
        else None
    )
    if party is None:
        raise HTTPException(status_code=403, detail="Not authorized to update this sample request.")
    allowed_next = _SAMPLE_TRANSITIONS[party].get(sample.status, set())
    if payload.status not in allowed_next:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Transition from '{sample.status}' to '{payload.status}' is not allowed for {party}.",
        )
    sample.status = payload.status
    if payload.courier_reference is not None:
        sample.courier_reference = payload.courier_reference.strip()[:120] or None
    if payload.notes is not None:
        sample.notes = payload.notes.strip()[:1000] or None
    record_audit_log(
        db,
        action="sample_order.updated",
        resource_type="sample_order",
        resource_id=str(sample.id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
        metadata={"status": sample.status},
    )
    db.commit()
    db.refresh(sample)
    return SampleOrderOut.model_validate(sample)
