"""Private sourcing recommendations and opt-in, in-app saved-search alerts."""
from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.categories import AGRI_CATEGORIES, normalize_category_slug
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import RFQ, Company, Product, SourcingFeedback, SourcingPreference, SourcingSearch
from app.services.marketplace_quality import normalize_country
from app.services.sourcing_recommendations import CANDIDATE_LIMIT, WEIGHTS, public_projection, recommendations
from app.services.workspace_policy import require
from app.trade_ai.ask import DeterministicASKPlanner
from app.trade_ai.ask.ollama_client import COUNTRY_MENTIONS
from app.trade_ai.taxonomy import is_agricultural_hs_code

router = APIRouter(prefix="/sourcing", tags=["sourcing"])
Kind = Literal["products", "suppliers", "buyers", "rfqs"]


class Criteria(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str | None = Field(default=None, max_length=80)
    hs_code: str | None = Field(default=None, pattern=r"^\d{4,10}$")
    keyword: str | None = Field(default=None, min_length=1, max_length=100)
    origin: str | None = Field(default=None, max_length=80)
    destination: str | None = Field(default=None, max_length=80)
    quantity: Decimal | None = Field(default=None, gt=0, le=1000000000, allow_inf_nan=False)
    unit: Literal["kg", "mt", "g", "lb"] | None = None
    specifications: str | None = Field(default=None, min_length=1, max_length=120)
    currency: Literal["USD", "INR", "AED", "EUR", "GBP"] | None = None
    max_price: Decimal | None = Field(default=None, gt=0, le=1000000000, allow_inf_nan=False)
    require_verified: bool = False
    prefer_verified: bool = True
    include_demo: bool = False
    weights: dict[str, int] = Field(default_factory=dict)

    @field_validator("category")
    @classmethod
    def category_valid(cls, value):
        if value and value not in AGRI_CATEGORIES:
            raise ValueError("Unknown agricultural category.")
        return value

    @field_validator("origin", "destination")
    @classmethod
    def country_valid(cls, value):
        return normalize_country(value) if value else None

    @model_validator(mode="after")
    def valid_options(self):
        if self.hs_code and not is_agricultural_hs_code(self.hs_code):
            raise ValueError("HS code is outside the agricultural scope.")
        if self.quantity and not self.unit:
            raise ValueError("Select a quantity unit.")
        if self.max_price and (not self.currency or not self.unit):
            raise ValueError("Price comparison needs a currency and unit.")
        if any(k not in WEIGHTS or type(v) is not int or not 1 <= v <= 100 for k, v in self.weights.items()):
            raise ValueError("Invalid matching weights.")
        return self


class PreferenceInput(BaseModel):
    criteria: Criteria
    feedback_enabled: bool = True


class FeedbackInput(BaseModel):
    kind: Kind
    target_id: uuid.UUID
    decision: Literal["useful", "not_useful", "hidden"]


class SearchInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kind: Kind
    criteria: Criteria

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class QuestionInput(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


@router.post("/parse")
def parse_question(payload: QuestionInput, auth: AuthContext = Depends(get_current_auth),
                   db: Session = Depends(get_rls_db)):
    scope(auth, db)
    try:
        plan = DeterministicASKPlanner.parse_goal(payload.question)
    except ValueError as exc:
        raise HTTPException(422, "Enter an agricultural sourcing question.") from exc
    text = payload.question.casefold()
    proposed: dict[str, object] = {}
    if plan.get("category_slug"):
        category = normalize_category_slug(plan["category_slug"], plan.get("hs_code"))
        if category in AGRI_CATEGORIES:
            proposed["category"] = category
    if plan.get("commodity") and plan.get("role_target") != "buyer":
        proposed["keyword"] = plan["commodity"]
    explicit_hs = re.search(r"\bhs(?:\s+code)?\s*(?:[:#-]\s*)?(\d{4,10})\b", text)
    if explicit_hs:
        proposed["hs_code"] = explicit_hs.group(1)
    # Only apply countries when their direction is explicitly stated.
    for name, code in sorted(COUNTRY_MENTIONS, key=lambda item: len(item[0]), reverse=True):
        escaped = re.escape(name.casefold())
        if "origin" not in proposed and re.search(r"\bfrom\s+" + escaped + r"\b", text):
            proposed["origin"] = code
        if "destination" not in proposed and re.search(r"\b(?:to|for)\s+" + escaped + r"\b", text):
            proposed["destination"] = code
        if ("origin" not in proposed and plan.get("role_target") == "supplier"
                and re.search(r"\bin\s+" + escaped + r"\b", text)):
            proposed["origin"] = code
        elif ("destination" not in proposed and plan.get("role_target") == "buyer"
                and re.search(r"\bin\s+" + escaped + r"\b", text)):
            proposed["destination"] = code
    if plan.get("quantity_value") and plan.get("quantity_unit") in {"metric_tonnes", "kg", "kgs", "kilogram", "kilograms"}:
        proposed["quantity"] = str(plan["quantity_value"])
        proposed["unit"] = "mt" if plan["quantity_unit"] == "metric_tonnes" else "kg"
    if re.search(r"\b(?:verified|reviewed)\b", text):
        proposed["require_verified"] = True
    kind = "rfqs" if re.search(r"\brfqs?\b", text) else {
        "buyer": "buyers", "supplier": "suppliers"}.get(str(plan.get("role_target") or ""), "suppliers")
    missing = [name for name in ("category", "destination", "quantity") if not proposed.get(name)]
    try:
        criteria = Criteria.model_validate(proposed)
    except ValidationError as exc:
        raise HTTPException(422, "Review the proposed agricultural criteria manually.") from exc
    return {"criteria": criteria_dict(criteria), "kind": kind, "missing": missing}


def scope(auth, db):
    require(auth.membership, "marketplace.read")
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)


def criteria_dict(value):
    return value.model_dump(mode="json", exclude_none=True)


def preference(db, auth):
    return db.get(SourcingPreference, (auth.org_id, auth.user_id))


@router.get("/preferences")
def get_preferences(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope(auth, db)
    row = preference(db, auth)
    if row and row.criteria:
        return {"criteria": row.criteria, "feedback_enabled": row.feedback_enabled, "source": "personal"}
    company = db.query(Company).filter(Company.organization_id == auth.org_id).first()
    categories = (company.primary_categories or []) if company else []
    category = next((c for c in categories if c in AGRI_CATEGORIES), None)
    return {"criteria": {"category": category} if category else {}, "feedback_enabled": row.feedback_enabled if row else True,
            "source": "organization profile" if category else "defaults"}


@router.put("/preferences")
def save_preferences(payload: PreferenceInput, auth: AuthContext = Depends(get_current_auth),
                     db: Session = Depends(get_rls_db)):
    scope(auth, db)
    stmt = insert(SourcingPreference).values(organization_id=auth.org_id, user_id=auth.user_id,
        criteria=criteria_dict(payload.criteria), feedback_enabled=payload.feedback_enabled)
    db.execute(stmt.on_conflict_do_update(index_elements=["organization_id", "user_id"],
        set_={"criteria": stmt.excluded.criteria, "feedback_enabled": stmt.excluded.feedback_enabled,
              "updated_at": datetime.now(UTC)}))
    db.commit()
    return {"criteria": criteria_dict(payload.criteria), "feedback_enabled": payload.feedback_enabled}


@router.delete("/preferences", status_code=204)
def reset_preferences(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope(auth, db)
    row = preference(db, auth)
    if row:
        if row.feedback_enabled:
            db.delete(row)
        else:
            row.criteria = {}  # Preserve the user's privacy opt-out.
        db.commit()
    return Response(status_code=204)


@router.post("/recommendations/{kind}")
def get_recommendations(kind: Kind, criteria: Criteria, offset: int = Query(0, ge=0, le=CANDIDATE_LIMIT),
                        limit: int = Query(20, ge=1, le=50), search_id: uuid.UUID | None = None,
                        auth: AuthContext = Depends(get_current_auth),
                        db: Session = Depends(get_rls_db)):
    scope(auth, db)
    only_ids = None
    values = criteria_dict(criteria)
    if search_id:
        row = owned(db, auth, search_id)
        if row.kind != kind:
            raise HTTPException(404, "Saved search not found.")
        values, only_ids = row.criteria, set(row.new_ids or [])
    return recommendations(db, auth.org_id, auth.user_id, kind, values, offset=offset, limit=limit, only_ids=only_ids)


@router.get("/topics")
def topics(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope(auth, db)
    return {"items": [
        {"title": "Compare supplier specifications", "prompt": "Compare shortlisted suppliers using documented specifications and identify missing information."},
        {"title": "Research a trade lane", "prompt": "Research the agricultural trade requirements for my selected origin and destination. Cite official sources."},
        {"title": "Review public sourcing demand", "prompt": "Find public agricultural RFQs matching my sourcing requirements. Cite the original notices."},
    ]}


def visible_target(db, org_id, kind, target_id):
    with public_projection(db):
        if kind == "rfqs":
            return db.query(RFQ.id).filter(RFQ.id == target_id, RFQ.is_public_to_suppliers.is_(True),
                RFQ.buyer_org_id != org_id, RFQ.status == "open").first() is not None
        if kind == "products":
            return db.query(Product.id).join(Company, Product.company_id == Company.id).filter(
                Product.id == target_id, Product.organization_id != org_id, Product.moderation_status == "approved",
                Company.moderation_status == "approved", Company.company_type.in_(["supplier", "both"])).first() is not None
        return db.query(Company.id).filter(Company.id == target_id, Company.organization_id != org_id,
            Company.moderation_status == "approved", Company.company_type.in_(
                ["buyer", "both"] if kind == "buyers" else ["supplier", "both"])).first() is not None


@router.put("/feedback", status_code=204)
def save_feedback(payload: FeedbackInput, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope(auth, db)
    pref = preference(db, auth)
    if pref and not pref.feedback_enabled:
        raise HTTPException(409, "Recommendation feedback is disabled.")
    if not visible_target(db, auth.org_id, payload.kind, payload.target_id):
        raise HTTPException(404, "Public recommendation not found.")
    stmt = insert(SourcingFeedback).values(organization_id=auth.org_id, user_id=auth.user_id,
        kind=payload.kind, target_id=payload.target_id, decision=payload.decision)
    db.execute(stmt.on_conflict_do_update(constraint="uq_sourcing_feedback",
        set_={"decision": stmt.excluded.decision, "updated_at": datetime.now(UTC)}))
    db.commit()
    return Response(status_code=204)


@router.delete("/feedback", status_code=204)
def reset_feedback(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope(auth, db)
    db.query(SourcingFeedback).filter_by(organization_id=auth.org_id, user_id=auth.user_id).delete()
    db.commit()
    return Response(status_code=204)


def search_out(row):
    return {"id": row.id, "name": row.name, "kind": row.kind, "criteria": row.criteria,
            "paused": row.paused, "new_count": row.new_count, "checked_at": row.checked_at,
            "next_run_at": row.next_run_at, "new_ids": row.new_ids or [], "last_error": row.last_error}


def owned(db, auth, search_id):
    row = db.query(SourcingSearch).filter_by(id=search_id, organization_id=auth.org_id, user_id=auth.user_id).first()
    if not row:
        raise HTTPException(404, "Saved search not found.")
    return row


@router.get("/searches")
def list_searches(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope(auth, db)
    rows = db.query(SourcingSearch).filter_by(organization_id=auth.org_id, user_id=auth.user_id).order_by(
        SourcingSearch.created_at.desc()).limit(100).all()
    return {"items": [search_out(row) for row in rows]}


@router.post("/searches", status_code=201)
def create_search(payload: SearchInput, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope(auth, db)
    # Serialize creation for this user to prevent duplicate subscriptions.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
               {"key": f"sourcing:{auth.org_id}:{auth.user_id}"})
    existing = db.query(SourcingSearch).filter_by(organization_id=auth.org_id, user_id=auth.user_id).all()
    criteria = criteria_dict(payload.criteria)
    if any(row.kind == payload.kind and row.criteria == criteria for row in existing):
        raise HTTPException(409, "This sourcing search is already saved.")
    if len(existing) >= 30:
        raise HTTPException(409, "Saved search limit reached.")
    initial = recommendations(db, auth.org_id, auth.user_id, payload.kind, criteria, limit=CANDIDATE_LIMIT)
    now = datetime.now(UTC)
    row = SourcingSearch(organization_id=auth.org_id, user_id=auth.user_id, name=payload.name.strip(),
                         kind=payload.kind, criteria=criteria, seen_ids=[r["id"] for r in initial["items"]],
                         checked_at=now, next_run_at=now + timedelta(days=1), new_count=0)
    db.add(row)
    db.commit()
    return search_out(row)


@router.patch("/searches/{search_id}")
def update_search(search_id: uuid.UUID, paused: bool | None = None, mark_read: bool = False,
                  auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope(auth, db)
    row = owned(db, auth, search_id)
    if paused is not None:
        row.paused = paused
        if not paused:
            row.next_run_at = datetime.now(UTC)
    if mark_read:
        row.new_count = 0
        row.new_ids = []
    db.commit()
    return search_out(row)


@router.delete("/searches/{search_id}", status_code=204)
def delete_search(search_id: uuid.UUID, auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)):
    scope(auth, db)
    db.delete(owned(db, auth, search_id))
    db.commit()
    return Response(status_code=204)
