"""Server-only Stripe Checkout and verified webhook processing.

Trust boundary:
- Never trust client-supplied user_id, organization_id, price, amount, or isPaid flags.
- Always verify webhooks against unmodified raw request bytes using the official Stripe SDK
  (stripe.Webhook.construct_event) and the server-only STRIPE_WEBHOOK_SECRET.
- Grant paid entitlements strictly after verified, allowlisted events with valid price IDs,
  matching customer/org ownership, and monotonic event ordering.
- Immediately downgrade effective access on past_due, unpaid, incomplete, canceled,
  full refund, or dispute events.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import stripe
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.billing import BillingSubscription, BillingWebhook
from app.models.compliance import OrgQuota
from app.services.billing import lock_subscription, record_change
from app.services.billing_plans import PLANS

logger = logging.getLogger("agroverse.billing.stripe")

SUPPORTED_EVENTS = frozenset({
    "checkout.session.completed",
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "invoice.paid",
    "invoice.payment_failed",
    "charge.refunded",
    "charge.dispute.created",
})

_NON_ENTITLED_STATUSES = frozenset({
    "past_due",
    "unpaid",
    "incomplete",
    "incomplete_expired",
    "canceled",
    "paused",
})


def stripe_enabled() -> bool:
    settings = get_settings()
    return bool(settings.STRIPE_BILLING_ENABLED and settings.STRIPE_SECRET_KEY.strip())


def validate_stripe_mode() -> None:
    """Fail closed if Stripe secrets are missing or a live key is used outside production."""
    settings = get_settings()
    secret = settings.STRIPE_SECRET_KEY.strip()
    env = settings.APP_ENV.strip().lower()
    if secret.startswith("sk_live_") and env != "production":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Live Stripe keys are forbidden outside production.",
        )
    if not settings.STRIPE_BILLING_ENABLED or not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Stripe billing is not enabled in this environment.",
        )


def price_allowlist() -> dict[str, tuple[str, str]]:
    """Map explicit server-configured Stripe Price IDs to internal (plan_id, interval)."""
    settings = get_settings()
    mapping: dict[str, tuple[str, str]] = {}
    entries = (
        (settings.STRIPE_PRICE_PRO_BUYER_MONTHLY, "pro_buyer", "monthly"),
        (settings.STRIPE_PRICE_PRO_BUYER_ANNUAL, "pro_buyer", "annual"),
        (settings.STRIPE_PRICE_PRO_SUPPLIER_MONTHLY, "pro_supplier", "monthly"),
        (settings.STRIPE_PRICE_PRO_SUPPLIER_ANNUAL, "pro_supplier", "annual"),
    )
    for price_id, plan_id, interval in entries:
        cleaned = price_id.strip()
        if cleaned:
            mapping[cleaned] = (plan_id, interval)
    return mapping


def _price_id_for_plan(plan: str, interval: str) -> str:
    for price_id, (mapped_plan, mapped_interval) in price_allowlist().items():
        if mapped_plan == plan and mapped_interval == interval:
            return price_id
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Requested plan is not configured for Stripe checkout.",
    )


def _utc_from_unix(value: Any) -> datetime | None:
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value, tz=UTC)
    return None


def _downgrade_to_free(db: Session, sub: BillingSubscription, *, reason: str, event_id: str) -> None:
    sub.plan = "free"
    sub.status = "canceled"
    sub.cancel_at_end = False
    sub.overrides = {}
    sub.stripe_price_id = None
    sub.revoked_reason = reason
    quota = db.query(OrgQuota).filter_by(organization_id=sub.organization_id).with_for_update().first()
    if quota:
        quota.storage_bytes_limit = PLANS["free"].storage
    record_change(
        db,
        sub.organization_id,
        None,
        f"stripe-revoke:{event_id}",
        "stripe_revoked",
        {"reason": reason, "event_id": event_id},
    )


def _apply_entitled_plan(
    db: Session,
    sub: BillingSubscription,
    *,
    plan_id: str,
    interval: str,
    price_id: str,
    subscription_id: str | None,
    sub_status: str,
    period_start: datetime | None,
    period_end: datetime | None,
    cancel_at_end: bool,
) -> None:
    now = datetime.now(UTC)
    if period_end is None or period_end <= now:
        sub.status = "past_due"
        return
    sub.payment_provider = "stripe"
    sub.plan = plan_id
    sub.interval = interval
    sub.stripe_price_id = price_id
    if subscription_id:
        sub.stripe_subscription_id = subscription_id
        sub.provider_ref = subscription_id
    sub.status = sub_status
    sub.period_start = period_start or now
    sub.period_end = period_end
    sub.cancel_at_end = cancel_at_end
    sub.overrides = {"seats": PLANS[plan_id].seats}
    sub.revoked_reason = None
    quota = db.query(OrgQuota).filter_by(organization_id=sub.organization_id).with_for_update().first()
    if quota:
        quota.storage_bytes_limit = PLANS[plan_id].storage


def verify_stripe_webhook(raw_body: bytes, sig_header: str) -> dict[str, Any]:
    """Verify webhook signature on exact unmodified raw bytes using official Stripe SDK."""
    settings = get_settings()
    if settings.STRIPE_SECRET_KEY.strip().startswith("sk_live_") and settings.APP_ENV.strip().lower() != "production":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Live Stripe keys are forbidden outside production.",
        )
    webhook_secret = settings.STRIPE_WEBHOOK_SECRET.strip()
    if not webhook_secret or not webhook_secret.startswith("whsec_"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Stripe webhook secret is not configured.",
        )
    if not sig_header or not sig_header.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing Stripe-Signature header.",
        )
    try:
        stripe.Webhook.construct_event(
            payload=raw_body,
            sig_header=sig_header.strip(),
            secret=webhook_secret,
        )
    except (ValueError, stripe.SignatureVerificationError) as exc:
        logger.warning("Rejected invalid Stripe webhook signature (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Stripe webhook signature.",
        ) from exc
    return json.loads(raw_body.decode("utf-8"))


def create_checkout_session(
    db: Session,
    *,
    org_id: uuid.UUID,
    user_email: str,
    plan: str,
    interval: str,
    idempotency_key: str,
) -> dict[str, str]:
    """Create a Stripe Checkout Session for a server-validated plan without granting access yet."""
    validate_stripe_mode()
    if plan not in {"pro_buyer", "pro_supplier"}:
        raise HTTPException(status_code=422, detail="Only Pro Buyer and Pro Supplier plans support self-serve checkout.")
    price_id = _price_id_for_plan(plan, interval)
    settings = get_settings()
    client = stripe.StripeClient(settings.STRIPE_SECRET_KEY.strip())

    sub = lock_subscription(db, org_id)
    if not sub.stripe_customer_id:
        customer = client.customers.create(
            params={
                "email": user_email,
                "metadata": {"organization_id": str(org_id)},
            },
            options={"idempotency_key": f"cust:{org_id}"},
        )
        sub.stripe_customer_id = str(customer.id)
        db.flush()

    frontend = settings.FRONTEND_URL.rstrip("/")
    session = client.checkout.sessions.create(
        params={
            "mode": "subscription",
            "customer": sub.stripe_customer_id,
            "client_reference_id": str(org_id),
            "line_items": [{"price": price_id, "quantity": 1}],
            "success_url": f"{frontend}/settings/billing/success?session_id={{CHECKOUT_SESSION_ID}}",
            "cancel_url": f"{frontend}/settings/billing?checkout=cancelled",
            "subscription_data": {
                "metadata": {"organization_id": str(org_id), "plan": plan, "interval": interval},
            },
            "metadata": {"organization_id": str(org_id), "plan": plan, "interval": interval},
        },
        options={"idempotency_key": f"chk:{org_id}:{idempotency_key}"},
    )
    return {"checkout_url": str(session.url), "session_id": str(session.id)}


def _extract_price_id(obj: dict[str, Any]) -> str | None:
    items = obj.get("items", {})
    if isinstance(items, dict):
        data = items.get("data")
        if isinstance(data, list) and data:
            price = data[0].get("price") if isinstance(data[0], dict) else None
            if isinstance(price, dict) and isinstance(price.get("id"), str):
                return price["id"]
    if isinstance(obj.get("price_id"), str):
        return obj["price_id"]
    return None


def _resolve_subscription_for_event(
    db: Session,
    *,
    event_type: str,
    obj: dict[str, Any],
) -> BillingSubscription | None:
    customer_id = obj.get("customer") if isinstance(obj.get("customer"), str) else None
    subscription_id = None
    if event_type.startswith("customer.subscription.") and isinstance(obj.get("id"), str):
        subscription_id = obj["id"]
    elif isinstance(obj.get("subscription"), str):
        subscription_id = obj["subscription"]

    sub = None
    if subscription_id:
        sub = db.query(BillingSubscription).filter_by(stripe_subscription_id=subscription_id).first()
    if sub is None and customer_id:
        sub = db.query(BillingSubscription).filter_by(stripe_customer_id=customer_id).first()
    if sub is None:
        return None

    # Cross-check customer & org ownership so an event for Customer A can NEVER upgrade Org B.
    if customer_id and sub.stripe_customer_id and sub.stripe_customer_id != customer_id:
        raise HTTPException(status_code=400, detail="Stripe customer does not match organization record.")
    claimed_org = obj.get("client_reference_id")
    if not claimed_org and isinstance(obj.get("metadata"), dict):
        claimed_org = obj["metadata"].get("organization_id")
    if claimed_org and str(sub.organization_id) != str(claimed_org):
        logger.warning(
            "Stripe ownership mismatch blocked (expected_org=%s claimed_org=%s)",
            sub.organization_id,
            claimed_org,
        )
        raise HTTPException(status_code=400, detail="Organization ownership mismatch.")
    return lock_subscription(db, sub.organization_id)


def process_stripe_event(
    db: Session,
    *,
    event: dict[str, Any],
    raw_body: bytes,
    request_id: str | None = None,
) -> str:
    """Process a verified Stripe webhook event idempotently with out-of-order protection."""
    event_id = str(event.get("id") or "").strip()
    event_type = str(event.get("type") or "").strip()
    event_created = _utc_from_unix(event.get("created"))
    obj = event.get("data", {}).get("object") if isinstance(event.get("data"), dict) else None
    if not event_id or not event_type or not isinstance(obj, dict):
        raise HTTPException(status_code=400, detail="Malformed Stripe event envelope.")

    digest = hashlib.sha256(raw_body).hexdigest()
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"billing-event:{event_id}"})
    existing = db.get(BillingWebhook, event_id)
    if existing:
        if existing.digest != digest:
            raise HTTPException(status_code=409, detail="Stripe event ID reused with modified payload.")
        logger.info(
            "Stripe webhook duplicate ignored",
            extra={"event_id": event_id, "event_type": event_type, "outcome": "duplicate", "request_id": request_id},
        )
        return "duplicate"

    if event_type not in SUPPORTED_EVENTS:
        db.add(BillingWebhook(event_id=event_id, digest=digest, status="ignored_unsupported"))
        logger.info(
            "Stripe webhook unsupported event ignored",
            extra={"event_id": event_id, "event_type": event_type, "outcome": "ignored_unsupported", "request_id": request_id},
        )
        return "ignored_unsupported"

    sub = _resolve_subscription_for_event(db, event_type=event_type, obj=obj)
    if sub is None:
        db.add(BillingWebhook(event_id=event_id, digest=digest, status="ignored_unknown_customer"))
        logger.warning(
            "Stripe webhook unmatched customer/subscription",
            extra={"event_id": event_id, "event_type": event_type, "outcome": "ignored_unknown_customer", "request_id": request_id},
        )
        return "ignored_unknown_customer"

    # Out-of-order protection: never let an older event overwrite newer state or resurrect revoked access.
    if event_created and sub.last_event_created_at and event_created < sub.last_event_created_at:
        db.add(BillingWebhook(event_id=event_id, digest=digest, status="ignored_stale"))
        logger.info(
            "Stripe webhook stale event ignored",
            extra={"event_id": event_id, "event_type": event_type, "outcome": "ignored_stale", "request_id": request_id},
        )
        return "ignored_stale"

    outcome = "processed"
    allowlist = price_allowlist()

    if event_type == "checkout.session.completed":
        mode = obj.get("mode")
        payment_status = obj.get("payment_status")
        if mode != "subscription" or payment_status not in {"paid", "no_payment_required"}:
            outcome = "ignored_unpaid"
        elif sub.revoked_reason in {"refunded", "disputed"}:
            outcome = "ignored_revoked"
        else:
            price_id = _extract_price_id(obj) or (obj.get("metadata", {}) or {}).get("price_id")
            if price_id and price_id not in allowlist:
                raise HTTPException(status_code=400, detail="Unrecognized Stripe price ID.")
            sub.payment_provider = "stripe"
            if isinstance(obj.get("subscription"), str):
                sub.stripe_subscription_id = obj["subscription"]
                sub.provider_ref = obj["subscription"]
            if price_id and price_id in allowlist:
                plan_id, interval = allowlist[price_id]
                _apply_entitled_plan(
                    db,
                    sub,
                    plan_id=plan_id,
                    interval=interval,
                    price_id=price_id,
                    subscription_id=obj.get("subscription"),
                    sub_status="active",
                    period_start=event_created or datetime.now(UTC),
                    period_end=_utc_from_unix(obj.get("current_period_end")),
                    cancel_at_end=False,
                )
            record_change(
                db,
                sub.organization_id,
                None,
                f"stripe:{event_id}",
                "stripe_checkout_completed",
                {"event_id": event_id, "payment_status": payment_status},
            )

    elif event_type in {"customer.subscription.created", "customer.subscription.updated"}:
        sub_status = str(obj.get("status") or "").lower()
        price_id = _extract_price_id(obj)
        if sub.revoked_reason in {"refunded", "disputed"} and sub_status in {"active", "trialing"}:
            outcome = "ignored_revoked"
        elif sub_status in {"active", "trialing"}:
            if not price_id or price_id not in allowlist:
                raise HTTPException(status_code=400, detail="Unrecognized or missing Stripe price ID.")
            plan_id, interval = allowlist[price_id]
            _apply_entitled_plan(
                db,
                sub,
                plan_id=plan_id,
                interval=interval,
                price_id=price_id,
                subscription_id=obj.get("id") if isinstance(obj.get("id"), str) else None,
                sub_status=sub_status,
                period_start=_utc_from_unix(obj.get("current_period_start")),
                period_end=_utc_from_unix(obj.get("current_period_end")),
                cancel_at_end=bool(obj.get("cancel_at_period_end", False)),
            )
        elif sub_status == "canceled":
            _downgrade_to_free(db, sub, reason="canceled", event_id=event_id)
        elif sub_status in _NON_ENTITLED_STATUSES:
            sub.status = sub_status
            sub.revoked_reason = None
        else:
            outcome = "ignored_unknown_status"

    elif event_type == "customer.subscription.deleted":
        _downgrade_to_free(db, sub, reason="canceled", event_id=event_id)

    elif event_type == "invoice.payment_failed":
        sub.status = "past_due"
        record_change(db, sub.organization_id, None, f"stripe:{event_id}", "stripe_payment_failed", {"event_id": event_id})

    elif event_type == "invoice.paid":
        if sub.revoked_reason in {"refunded", "disputed"}:
            outcome = "ignored_revoked"
        else:
            period_end = _utc_from_unix(obj.get("period_end"))
            if period_end and period_end > datetime.now(UTC):
                sub.period_end = period_end
                if sub.stripe_price_id and sub.stripe_price_id in allowlist:
                    sub.status = "active"
                    sub.payment_provider = "stripe"
            record_change(db, sub.organization_id, None, f"stripe:{event_id}", "stripe_invoice_paid", {"event_id": event_id})

    elif event_type == "charge.refunded":
        amount = int(obj.get("amount") or 0)
        amount_refunded = int(obj.get("amount_refunded") or 0)
        if amount > 0 and amount_refunded >= amount:
            _downgrade_to_free(db, sub, reason="refunded", event_id=event_id)
        else:
            outcome = "ignored_partial_refund"

    elif event_type == "charge.dispute.created":
        _downgrade_to_free(db, sub, reason="disputed", event_id=event_id)

    if event_created is not None:
        sub.last_event_created_at = event_created
    sub.last_event_id = event_id
    db.add(BillingWebhook(event_id=event_id, digest=digest, status=outcome))
    logger.info(
        "Stripe webhook processed",
        extra={"event_id": event_id, "event_type": event_type, "outcome": outcome, "request_id": request_id},
    )
    return outcome
