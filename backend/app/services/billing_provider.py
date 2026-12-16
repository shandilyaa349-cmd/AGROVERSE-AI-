"""Provider boundary. Only the offline simulator is implemented."""
import hashlib
import hmac
import re
import time
import uuid
from dataclasses import dataclass
from typing import Protocol

from fastapi import HTTPException

from app.core.config import get_settings
from app.services.billing import require_simulation


@dataclass(frozen=True)
class CheckoutResult:
    reference: str
    status: str


class BillingProvider(Protocol):
    def checkout(self, organization_id, amount_minor: int, currency: str) -> CheckoutResult: ...

    def verify_webhook(self, body: bytes, timestamp: str, signature: str) -> None: ...


class SimulatedBillingProvider:
    def checkout(self, organization_id, amount_minor, currency):
        require_simulation()
        if amount_minor < 0 or currency not in {"INR", "USD"}:
            raise ValueError("Invalid simulated checkout.")
        return CheckoutResult("sim:" + uuid.uuid4().hex, "paid")

    def verify_webhook(self, body: bytes, timestamp: str, signature: str):
        require_simulation()
        secret = get_settings().BILLING_SIMULATION_WEBHOOK_SECRET
        if len(secret) < 32:
            raise HTTPException(503, "Simulated webhook verification is not configured.")
        try:
            fresh = abs(time.time() - int(timestamp)) <= 300
        except ValueError:
            fresh = False
        expected = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
        if not fresh or not re.fullmatch(r"[a-f0-9]{64}", signature) or not hmac.compare_digest(expected, signature):
            raise HTTPException(401, "Invalid webhook signature.")


provider: BillingProvider = SimulatedBillingProvider()
