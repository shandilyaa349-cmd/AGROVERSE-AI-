"""Authentication, JWT rotation/revocation, logout, and password recovery routes."""

from __future__ import annotations

import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.security import (
    AuthContext,
    create_access_token,
    create_email_verification_token,
    create_refresh_token,
    decode_jwt_token,
    get_current_auth,
    get_optional_auth,
    get_rls_db,
    hash_password,
    sha256_hex,
    verify_login_password,
)
from app.models import (
    Company,
    Membership,
    Organization,
    OrgQuota,
    PasswordResetToken,
    RefreshToken,
    User,
)
from app.schemas.auth import (
    AuthTokenResponse,
    CompanySessionOut,
    LoginRequest,
    LogoutRequest,
    MembershipOut,
    MeResponse,
    OrganizationOut,
    QuotaSummaryOut,
    RecoveryConfirmBody,
    RecoveryRequestBody,
    RefreshRequest,
    RegisterRequest,
    TokenPairResponse,
    UserOut,
    VerifyEmailConfirmBody,
    VerifyEmailRequestBody,
)
from app.security import TurnstileResult, TurnstileVerificationError
from app.services.audit import record_audit_log
from app.services.email import LocalInboxEmailAdapter, get_email_adapter
from app.services.marketplace_quality import flag_company_duplicate, normalize_country

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("agroverse.auth")

REFRESH_COOKIE_NAME = "agroverse_refresh_token"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    settings = get_settings()
    is_secure = settings.APP_ENV.strip().lower() in {"preview", "staging", "production"}
    samesite = settings.AUTH_COOKIE_SAMESITE.strip().lower()
    if samesite not in {"lax", "strict", "none"}:
        samesite = "lax"
    # Browsers require Secure when SameSite=None.
    secure = is_secure or samesite == "none"
    domain = settings.AUTH_COOKIE_DOMAIN.strip() or None
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        httponly=True,
        secure=secure,
        samesite=samesite,  # type: ignore[arg-type]
        path=REFRESH_COOKIE_PATH,
        domain=domain,
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    domain = settings.AUTH_COOKIE_DOMAIN.strip() or None
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        domain=domain,
    )


def _verify_cookie_csrf_origin(request: Request) -> None:
    """Reject cross-site cookie-authenticated auth requests from untrusted Origins or Referers."""
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not origin:
        referer = (request.headers.get("referer") or "").strip()
        if not referer:
            return
        parsed = urlsplit(referer)
        if not parsed.scheme or not parsed.netloc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Untrusted Referer for cookie-authenticated session request.",
            )
        origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    allowed = {item.rstrip("/") for item in get_settings().cors_origin_list}
    if origin not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Untrusted Origin for cookie-authenticated session request.",
        )


def _body_refresh_token(refresh_token: str) -> str | None:
    return refresh_token if get_settings().AUTH_RETURN_REFRESH_TOKEN_IN_BODY else None


def _send_account_message(*, email: str, subject: str, body: str, dedupe_key: str) -> None:
    """Keep provider failures from revealing whether an account exists."""
    try:
        result = get_email_adapter().send_transactional(
            to_email=email, subject=subject, text_body=body, dedupe_key=dedupe_key,
        )
        if result.status in {"failed", "suppressed"}:
            logger.warning("Account notification delivery unavailable")
    except Exception:
        logger.warning("Account notification delivery unavailable")


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:90] or "org"


def check_turnstile_if_applicable(request: Request, token: str | None) -> None:
    settings = get_settings()
    is_production = settings.APP_ENV.strip().lower() in {"preview", "staging", "production"}
    sec = getattr(request.app.state, "security_runtime", None)
    if sec is None:
        if is_production or settings.TURNSTILE_ENFORCE:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Bot protection is not initialized.",
            )
        return
    header_token = request.headers.get("x-turnstile-token")
    raw_token = token if token is not None else header_token
    effective_token = (raw_token or "").strip() or None
    if is_production and (not settings.TURNSTILE_SITE_KEY.strip() or not settings.TURNSTILE_SECRET_KEY.strip()):
        missing = []
        if not settings.TURNSTILE_SITE_KEY.strip():
            missing.append("TURNSTILE_SITE_KEY")
        if not settings.TURNSTILE_SECRET_KEY.strip():
            missing.append("TURNSTILE_SECRET_KEY")
        raise TurnstileVerificationError(
            TurnstileResult(
                success=False,
                reason="missing_configuration",
                mode="live",
                error_codes=tuple(f"missing-{name.lower()}" for name in missing),
            ),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if settings.TURNSTILE_ENFORCE or is_production or effective_token is not None:
        remote_ip = request.client.host if request.client else None
        sec.turnstile.require(effective_token, remote_ip=remote_ip)


def _issue_session_tokens(
    db: Session,
    *,
    user_id: uuid.UUID,
    org_id: uuid.UUID,
    role: str,
    session_id: str | None = None,
) -> tuple[str, str]:
    session_id = session_id or uuid.uuid4().hex
    access_token, _, _ = create_access_token(user_id=user_id, org_id=org_id, role=role, session_id=session_id)
    refresh_token, refresh_jti, refresh_exp = create_refresh_token(
        user_id=user_id, org_id=org_id, role=role
    )
    db.add(
        RefreshToken(
            user_id=user_id,
            session_id=session_id,
            token_jti=refresh_jti,
            token_hash=sha256_hex(refresh_token),
            expires_at=refresh_exp,
        )
    )
    return access_token, refresh_token


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_rls_db),
) -> AuthTokenResponse:
    check_turnstile_if_applicable(request, payload.turnstile_token)

    set_rls_context(db, bypass=True)
    email = payload.email.strip().lower()
    if get_settings().APP_ENV.strip().lower() == "production" and (
        email.endswith("@agroverse.example") or ".demo@" in email
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Demo accounts and reserved demo domains are disabled in production.",
        )
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    try:
        country = normalize_country(payload.country_code)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    base_slug = _slugify(payload.org_name)
    slug = f"{base_slug}-{secrets.token_hex(3)}"

    org = Organization(
        name=payload.org_name.strip(),
        slug=slug,
        org_type=payload.org_type,
        country=country,
        state=payload.state_region,
        city=payload.city,
        is_demo=False,
    )
    db.add(org)
    db.flush()

    db.add(OrgQuota(organization_id=org.id))

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        is_active=True,
        is_verified_email=False,
        is_demo=False,
    )
    db.add(user)
    db.flush()

    role = "supplier" if payload.org_type == "supplier" else "buyer"
    membership = Membership(
        user_id=user.id,
        organization_id=org.id,
        role=role,
        is_primary=True,
    )
    db.add(membership)

    company = Company(
        organization_id=org.id,
        legal_name=payload.org_name.strip(),
        display_name=payload.org_name.strip(),
        company_type=payload.org_type,
        country=country,
        state_province=payload.state_region,
        city=payload.city,
        primary_categories=[],
        export_markets=[],
        verification_status="unverified",
        moderation_status="pending",
        is_demo=False,
    )
    db.add(company)
    db.flush()
    flag_company_duplicate(db, company)

    access_token, refresh_token = _issue_session_tokens(
        db, user_id=user.id, org_id=org.id, role=role
    )
    record_audit_log(
        db,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=user.id,
        actor_org_id=org.id,
        request=request,
        metadata={"org_type": payload.org_type, "role": role},
    )
    db.commit()
    db.refresh(user)
    db.refresh(org)
    db.refresh(membership)
    db.refresh(company)

    _set_refresh_cookie(response, refresh_token)
    return AuthTokenResponse(
        user=UserOut.model_validate(user),
        org=OrganizationOut.model_validate(org),
        membership=MembershipOut.model_validate(membership),
        company=CompanySessionOut.model_validate(company),
        org_type=org.org_type,
        company_type=company.company_type,
        moderation_status=company.moderation_status,
        access_token=access_token,
        refresh_token=_body_refresh_token(refresh_token),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_rls_db),
) -> AuthTokenResponse:
    check_turnstile_if_applicable(request, payload.turnstile_token)

    set_rls_context(db, bypass=True)
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    password_ok = verify_login_password(payload.password, user)
    if not user or not user.is_active or user.deleted_at is not None or not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    membership = (
        db.query(Membership)
        .filter(Membership.user_id == user.id)
        .order_by(Membership.is_primary.desc(), Membership.created_at.asc())
        .first()
    )
    if not membership:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No organization membership found.")

    org = db.get(Organization, membership.organization_id)
    if not org:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization not found.")
    if get_settings().APP_ENV.strip().lower() == "production" and (user.is_demo or org.is_demo):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    access_token, refresh_token = _issue_session_tokens(
        db, user_id=user.id, org_id=org.id, role=membership.role
    )
    record_audit_log(
        db,
        action="auth.login",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=user.id,
        actor_org_id=org.id,
        request=request,
    )
    company = db.query(Company).filter(Company.organization_id == org.id).first()
    db.commit()

    _set_refresh_cookie(response, refresh_token)
    return AuthTokenResponse(
        user=UserOut.model_validate(user),
        org=OrganizationOut.model_validate(org),
        membership=MembershipOut.model_validate(membership),
        company=CompanySessionOut.model_validate(company) if company else None,
        org_type=org.org_type,
        company_type=company.company_type if company else org.org_type,
        moderation_status=company.moderation_status if company else None,
        access_token=access_token,
        refresh_token=_body_refresh_token(refresh_token),
    )


@router.post("/refresh", response_model=TokenPairResponse)
def refresh_session(
    request: Request,
    response: Response,
    payload: Optional[RefreshRequest] = Body(default=None),
    db: Session = Depends(get_rls_db),
) -> TokenPairResponse:
    body_token = payload.refresh_token if payload and payload.refresh_token else None
    cookie_token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not body_token and cookie_token:
        _verify_cookie_csrf_origin(request)
    raw_refresh_token = body_token or cookie_token
    if not raw_refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token required.")
    claims = decode_jwt_token(raw_refresh_token, expected_type="refresh")
    jti = claims["jti"]
    user_id = uuid.UUID(claims["sub"])
    org_id = uuid.UUID(claims["org_id"])

    set_rls_context(db, bypass=True)
    stored = db.query(RefreshToken).filter(RefreshToken.token_jti == jti).with_for_update().first()
    if not stored or stored.user_id != user_id or not secrets.compare_digest(
        stored.token_hash, sha256_hex(raw_refresh_token)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token unrecognized.")

    now = datetime.now(timezone.utc)
    if stored.revoked_at is not None:
        # Reuse invalidates this session, including its outstanding access tokens.
        db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id, RefreshToken.session_id == stored.session_id,
            RefreshToken.revoked_at.is_(None)
        ).update({"revoked_at": now})
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token was already revoked; session family invalidated.",
        )

    if stored.expires_at <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

    user = db.get(User, user_id)
    membership = (
        db.query(Membership)
        .filter(Membership.user_id == user_id, Membership.organization_id == org_id)
        .first()
    )
    org = db.get(Organization, org_id)
    if not user or not user.is_active or user.deleted_at is not None or not membership or not org:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive or missing.")
    if get_settings().APP_ENV.strip().lower() == "production" and (user.is_demo or org.is_demo):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Demo accounts are disabled.")

    stored.revoked_at = now
    access_token, new_refresh_token = _issue_session_tokens(
        db, user_id=user_id, org_id=org_id, role=membership.role, session_id=stored.session_id
    )
    record_audit_log(
        db,
        action="auth.refresh",
        resource_type="user",
        resource_id=str(user_id),
        actor_user_id=user_id,
        actor_org_id=org_id,
        request=request,
    )
    db.commit()

    _set_refresh_cookie(response, new_refresh_token)
    return TokenPairResponse(
        access_token=access_token,
        refresh_token=_body_refresh_token(new_refresh_token),
    )


@router.post("/logout")
def logout(
    payload: LogoutRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, str]:
    if request.cookies.get(REFRESH_COOKIE_NAME):
        _verify_cookie_csrf_origin(request)
    set_rls_context(db, bypass=True)
    now = datetime.now(timezone.utc)
    db.query(RefreshToken).filter(
        RefreshToken.user_id == auth.user_id,
        RefreshToken.session_id == auth.session_id,
        RefreshToken.revoked_at.is_(None),
    ).update({"revoked_at": now})

    record_audit_log(
        db,
        action="auth.logout",
        resource_type="user",
        resource_id=str(auth.user_id),
        actor_user_id=auth.user_id,
        actor_org_id=auth.org_id,
        request=request,
    )
    db.commit()
    _clear_refresh_cookie(response)
    return {"status": "logged_out"}


@router.get("/me", response_model=MeResponse)
def get_me(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_rls_db),
) -> MeResponse:
    set_rls_context(db, user_id=auth.user_id, org_id=auth.org_id, role=auth.role, bypass=False)
    quota = db.query(OrgQuota).filter(OrgQuota.organization_id == auth.org_id).first()
    quota_out = (
        QuotaSummaryOut(
            daily_ai_jobs_limit=quota.daily_ai_jobs_limit,
            daily_ai_jobs_used=quota.daily_ai_jobs_used,
            storage_bytes_limit=quota.storage_bytes_limit,
            storage_bytes_used=quota.storage_bytes_used,
            daily_rfqs_limit=quota.daily_rfqs_limit,
            daily_rfqs_used=quota.daily_rfqs_used,
            alert_threshold_pct=quota.alert_threshold_pct,
        )
        if quota
        else None
    )
    company = db.query(Company).filter(Company.organization_id == auth.org_id).first()
    return MeResponse(
        user=UserOut.model_validate(auth.user),
        org=OrganizationOut.model_validate(auth.org),
        membership=MembershipOut.model_validate(auth.membership),
        company=CompanySessionOut.model_validate(company) if company else None,
        org_type=auth.org.org_type,
        company_type=company.company_type if company else auth.org.org_type,
        moderation_status=company.moderation_status if company else None,
        quota=quota_out,
    )


@router.post("/recovery/request", status_code=status.HTTP_202_ACCEPTED)
def request_account_recovery(
    payload: RecoveryRequestBody,
    request: Request,
    db: Session = Depends(get_rls_db),
) -> dict[str, str]:
    check_turnstile_if_applicable(request, payload.turnstile_token)
    set_rls_context(db, bypass=True)
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if user and get_settings().APP_ENV.strip().lower() == "production" and user.is_demo:
        user = None
    if user and user.deleted_at is None:
        raw_token = secrets.token_urlsafe(32)
        reset = PasswordResetToken(
            user_id=user.id,
            token_hash=sha256_hex(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        )
        db.add(reset)
        record_audit_log(
            db,
            action="auth.recovery_requested",
            resource_type="user",
            resource_id=str(user.id),
            actor_user_id=user.id,
            request=request,
        )
        db.commit()
        _send_account_message(
            email=user.email,
            subject="AGROVERSE AI Account Recovery",
            body=(f"Hello {user.full_name},\n\n"
                  f"Use this recovery token within 30 minutes to reset your password:\n{raw_token}\n"),
            dedupe_key=f"recovery-{user.id}-{reset.token_hash[:12]}",
        )
    return {"message": "If an account exists, recovery instructions were dispatched."}


@router.post("/recovery/confirm")
def confirm_account_recovery(
    payload: RecoveryConfirmBody,
    request: Request,
    db: Session = Depends(get_rls_db),
) -> dict[str, str]:
    set_rls_context(db, bypass=True)
    now = datetime.now(timezone.utc)
    rec = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == sha256_hex(payload.token))
        .with_for_update()
        .first()
    )
    if not rec or rec.used_at is not None or rec.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired recovery token.",
        )
    user = db.get(User, rec.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Account unavailable.")

    user.password_hash = hash_password(payload.new_password)
    rec.used_at = now
    # Revoke all existing refresh tokens on password reset
    db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)
    ).update({"revoked_at": now})
    record_audit_log(
        db,
        action="auth.recovery_confirmed",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=user.id,
        request=request,
    )
    db.commit()
    return {"status": "password_reset"}


@router.post("/verify-email/request", status_code=status.HTTP_202_ACCEPTED)
def request_email_verification(
    request: Request,
    payload: Optional[VerifyEmailRequestBody] = Body(default=None),
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Session = Depends(get_rls_db),
) -> dict[str, str]:
    check_turnstile_if_applicable(request, payload.turnstile_token if payload else None)
    raw_email = payload.email if (payload and payload.email) else (auth.user.email if auth else None)
    if not raw_email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Email address is required when unauthenticated.",
        )

    set_rls_context(db, bypass=True)
    email = raw_email.strip().lower()
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if user and get_settings().APP_ENV.strip().lower() == "production" and user.is_demo:
        user = None
    if user and user.deleted_at is None and not user.is_verified_email:
        raw_token, jti, _ = create_email_verification_token(user_id=user.id, email=user.email)
        record_audit_log(
            db,
            action="auth.email_verification_requested",
            resource_type="user",
            resource_id=str(user.id),
            actor_user_id=user.id,
            request=request,
        )
        db.commit()
        _send_account_message(
            email=user.email,
            subject="AGROVERSE AI Email Verification",
            body=(f"Hello {user.full_name},\n\n"
                  f"Use this verification token within 24 hours to verify your email:\n{raw_token}\n"),
            dedupe_key=f"verify-email-{user.id}-{jti[:12]}",
        )
    return {"message": "If an unverified account exists, verification instructions were dispatched."}


@router.post("/verify-email/confirm")
def confirm_email_verification(
    payload: VerifyEmailConfirmBody,
    request: Request,
    db: Session = Depends(get_rls_db),
) -> dict[str, str | bool]:
    try:
        claims = decode_jwt_token(payload.token, expected_type="email_verification")
        user_id = uuid.UUID(claims["sub"])
        token_email = str(claims.get("email") or "").strip().lower()
    except (HTTPException, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token.",
        ) from exc

    set_rls_context(db, bypass=True)
    user = db.get(User, user_id)
    if (
        not user
        or not user.is_active
        or user.deleted_at is not None
        or user.email.strip().lower() != token_email
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Account unavailable.")
    if user.is_verified_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email is already verified or verification token was already used.",
        )

    user.is_verified_email = True
    record_audit_log(
        db,
        action="auth.email_verified",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=user.id,
        request=request,
    )
    db.commit()
    return {"status": "email_verified", "is_verified_email": True}


@router.get("/dev-inbox")
def get_dev_email_inbox(auth: AuthContext = Depends(get_current_auth)) -> dict:
    """Dev/test inspection endpoint for local test inbox messages (admin/dev only)."""
    settings = get_settings()
    if settings.APP_ENV.strip().lower() not in {"development", "test"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unavailable in production.")
    adapter = get_email_adapter()
    if isinstance(adapter, LocalInboxEmailAdapter):
        messages = adapter.list_messages(limit=30)
        # Only return messages addressed to requester unless admin
        if auth.role != "admin":
            messages = [m for m in messages if m.get("to") == auth.user.email]
        return {"items": messages}
    return {"items": []}
