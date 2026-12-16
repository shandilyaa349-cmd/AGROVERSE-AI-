"""Personal account and organization onboarding, scoped to the authenticated membership."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.core.categories import AGRI_CATEGORIES
from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.models import Company, VerificationRecord
from app.services.account_profiles import invalidate_identity_verification
from app.services.audit import record_audit_log
from app.services.country_codes import COUNTRY_CODES

router = APIRouter(prefix="/account-workspace", tags=["account-workspace"])


class OnboardingDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step: int = Field(default=1, ge=1, le=4)
    focus: Literal["buyer", "supplier"] | None = None
    business_name: str = Field(default="", max_length=200)
    country: str = Field(default="", pattern=r"^([A-Z]{2})?$")
    commodities: list[str] = Field(default_factory=list, max_length=30)
    markets: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("commodities")
    @classmethod
    def valid_commodities(cls, values):
        if any(value not in AGRI_CATEGORIES for value in values):
            raise ValueError("Select supported agricultural categories.")
        return list(dict.fromkeys(values))

    @field_validator("markets")
    @classmethod
    def valid_markets(cls, values):
        if any(value not in COUNTRY_CODES for value in values):
            raise ValueError("Countries must use uppercase two-letter codes.")
        return list(dict.fromkeys(values))


class OrganizationEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business_name: str = Field(min_length=2, max_length=200)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    commodities: list[str] = Field(default_factory=list, max_length=30)
    markets: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("country")
    @classmethod
    def valid_country(cls, value):
        if value not in COUNTRY_CODES:
            raise ValueError("Select a supported country.")
        return value

    @field_validator("commodities", "markets")
    @classmethod
    def validate_lists(cls, value, info):
        validator = OnboardingDraft.valid_commodities if info.field_name == "commodities" else OnboardingDraft.valid_markets
        return validator(value)


class ProfileEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(min_length=2, max_length=180)


def bind(db: Session, auth: AuthContext) -> None:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)


def can_edit(auth: AuthContext) -> bool:
    from app.services.workspace_policy import permits
    return auth.role != "moderator" and (auth.role == "admin" or permits(auth.membership, "workspace.manage"))


def require_editor(auth: AuthContext) -> None:
    if not can_edit(auth):
        raise HTTPException(403, "Only the organization owner or administrator can edit this profile.")


def company_for(db: Session, auth: AuthContext) -> Company:
    bind(db, auth)
    company = db.query(Company).filter(Company.organization_id == auth.org_id).first()
    if not company:
        raise HTTPException(404, "Organization profile not found.")
    return company


def profile_data(db: Session, auth: AuthContext, company: Company) -> dict:
    fields = {"Business name": bool(company.legal_name and company.display_name), "Country": bool(company.country),
              "Commodities": bool(company.primary_categories), "Markets": bool(company.export_markets),
              "Website": bool(company.website), "Description": bool(company.description)}
    labels = {"BUSINESS_REGISTRY": "Business registration", "IEC_DGFT": "IEC / DGFT",
              "GSTIN": "GST registration", "APEDA_ERCMC": "APEDA e-RCMC", "PHYTOSANITARY": "Phytosanitary evidence"}
    records = (db.query(VerificationRecord).filter(VerificationRecord.company_id == company.id,
               VerificationRecord.organization_id == auth.org_id).order_by(VerificationRecord.updated_at.desc()).all())
    latest = {}
    for record in records:
        latest.setdefault(record.verification_type, record)
    review_types = ["BUSINESS_REGISTRY"]
    if company.country.upper() in {"IN", "INDIA"}:
        review_types += ["GSTIN"]
        if company.company_type in {"supplier", "both"}:
            review_types += ["IEC_DGFT", "APEDA_ERCMC", "PHYTOSANITARY"]
    review_types += [key for key in latest if key not in review_types]
    documents = [{"type": key, "label": labels.get(key, key),
                  "status": latest[key].status if key in latest else "not_submitted"} for key in review_types]
    return {"business_name": company.legal_name, "country": company.country,
            "commodities": company.primary_categories, "markets": company.export_markets,
            "verification_status": company.verification_status, "moderation_status": company.moderation_status,
            "completion_fields": fields, "can_edit": can_edit(auth),
            "draft": auth.org.onboarding_draft, "focus": auth.org.onboarding_focus,
            "completed_at": auth.org.onboarding_completed_at, "verification_documents": documents}


def apply_profile(db: Session, auth: AuthContext, company: Company, name: str, country: str,
                  commodities: list[str], markets: list[str]) -> None:
    name = name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Enter a business name of at least two characters.")
    if company.legal_name != name or company.country != country:
        invalidate_identity_verification(db, company)
    if company.display_name == company.legal_name:
        company.display_name = name
    company.legal_name = name
    company.country = country
    company.primary_categories = commodities
    company.export_markets = markets
    auth.org.name = name
    auth.org.country = country


@router.get("/organization")
def get_organization(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> dict:
    return profile_data(db, auth, company_for(db, auth))


@router.patch("/organization")
def edit_organization(payload: OrganizationEdit, request: Request, auth: AuthContext = Depends(get_current_auth),
                      db: Session = Depends(get_rls_db)) -> dict:
    require_editor(auth)
    company = company_for(db, auth)
    apply_profile(db, auth, company, payload.business_name, payload.country, payload.commodities, payload.markets)
    record_audit_log(db, action="account.organization_updated", resource_type="company", resource_id=str(company.id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    db.commit()
    return profile_data(db, auth, company)


@router.put("/onboarding")
def save_onboarding(payload: OnboardingDraft, request: Request, complete: bool = False,
                    auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_rls_db)) -> dict:
    require_editor(auth)
    company = company_for(db, auth)
    if payload.focus and auth.org.org_type not in {payload.focus, "both"}:
        raise HTTPException(403, "This marketplace role is not enabled for your organization.")
    if complete:
        if not (payload.focus and len(payload.business_name.strip()) >= 2 and payload.country and payload.commodities):
            raise HTTPException(422, "Choose a role, business name, country and at least one commodity.")
        apply_profile(db, auth, company, payload.business_name, payload.country, payload.commodities, payload.markets)
        auth.org.onboarding_completed_at = datetime.now(UTC)
        auth.org.onboarding_focus = payload.focus
        auth.org.onboarding_draft = None
        record_audit_log(db, action="account.onboarding_completed", resource_type="organization",
                         resource_id=str(auth.org_id), actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    else:
        auth.org.onboarding_draft = payload.model_dump()
    db.commit()
    return profile_data(db, auth, company)


@router.patch("/profile")
def edit_profile(payload: ProfileEdit, request: Request, auth: AuthContext = Depends(get_current_auth),
                 db: Session = Depends(get_rls_db)) -> dict:
    name = payload.full_name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Enter a name of at least two characters.")
    auth.user.full_name = name
    record_audit_log(db, action="account.profile_updated", resource_type="user", resource_id=str(auth.user_id),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id, request=request)
    db.commit()
    return {"full_name": name}
