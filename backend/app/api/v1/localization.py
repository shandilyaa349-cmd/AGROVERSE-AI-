"""Private account regional settings. No external translation or exchange-rate calls."""
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.security import AuthContext, get_current_auth, get_rls_db
from app.services.audit import record_audit_log
from app.services.country_codes import COUNTRY_CODES
from app.services.localization import CURRENCIES, LOCALES, configured_rate
from app.services.workspace_policy import permits

router = APIRouter(prefix="/regional", tags=["regional"])


class RegionalPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    locale: str
    currency: str
    time_zone: str

    @field_validator("locale")
    @classmethod
    def valid_locale(cls, value):
        if value not in LOCALES:
            raise ValueError("Unsupported language.")
        return value

    @field_validator("currency")
    @classmethod
    def valid_currency(cls, value):
        if value not in CURRENCIES:
            raise ValueError("Unsupported currency.")
        return value

    @field_validator("time_zone")
    @classmethod
    def valid_zone(cls, value):
        if len(value) > 100 or value.startswith(("/", ".")):
            raise ValueError("Invalid time zone.")
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Invalid time zone.") from exc
        return value


@router.get("/preferences")
def get_preferences(auth: AuthContext = Depends(get_current_auth)):
    return {"preferences": auth.user.regional_preferences}


@router.put("/preferences")
def save_preferences(payload: RegionalPreferences, auth: AuthContext = Depends(get_current_auth),
                     db: Session = Depends(get_rls_db)):
    auth.user.regional_preferences = payload.model_dump()
    db.commit()
    return {"preferences": payload.model_dump()}


class PostalAddress(BaseModel):
    model_config = ConfigDict(extra="forbid")
    country: str
    address_line: str = Field(default="", max_length=240)
    locality: str = Field(default="", max_length=100)
    administrative_area: str = Field(default="", max_length=100)
    postal_code: str = Field(default="", max_length=24)

    @field_validator("country")
    @classmethod
    def valid_country(cls, value):
        if value not in COUNTRY_CODES:
            raise ValueError("Unsupported country code.")
        return value


@router.get("/organization-address")
def get_address(auth: AuthContext = Depends(get_current_auth)):
    return {"address": auth.org.postal_address, "can_edit": permits(auth.membership, "workspace.manage")}


@router.put("/organization-address")
def save_address(payload: PostalAddress, request: Request, auth: AuthContext = Depends(get_current_auth),
                 db: Session = Depends(get_rls_db)):
    if not permits(auth.membership, "workspace.manage"):
        raise HTTPException(403, "Workspace management permission required.")
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    auth.org.postal_address = payload.model_dump()
    record_audit_log(db, action="workspace.address_updated", resource_type="organization",
                     resource_id=str(auth.org_id), actor_user_id=auth.user_id, actor_org_id=auth.org_id,
                     request=request)
    db.commit()
    return {"address": payload.model_dump(), "can_edit": True}


class ConversionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Decimal = Field(ge=0, le=Decimal("100000000"), allow_inf_nan=False)
    base: str
    quote: str

    @field_validator("base", "quote")
    @classmethod
    def valid_currency(cls, value):
        if value not in CURRENCIES:
            raise ValueError("Unsupported currency.")
        return value


@router.post("/convert")
def convert_currency(payload: ConversionRequest, auth: AuthContext = Depends(get_current_auth)):
    rate = configured_rate(payload.base, payload.quote)
    if not rate:
        raise HTTPException(409, "No fresh verified exchange rate is configured for this pair.")
    amount = (payload.amount * rate["rate"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {"original_amount": str(payload.amount), "original_currency": payload.base,
            "converted_amount": str(amount), "converted_currency": payload.quote,
            "rate": str(rate["rate"]), "source_url": rate["source_url"], "observed_at": rate["observed_at"]}
