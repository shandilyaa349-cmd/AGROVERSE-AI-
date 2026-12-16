"""Transactional email adapter (local test inbox + Resend adapter interface)."""

from __future__ import annotations

import base64
import json
import re
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import httpx

from app.core.config import get_settings
from app.core.database import get_admin_session
from app.core.resend_webhook import is_resend_signing_secret_valid
from app.services.email_suppressions import is_email_suppressed


@dataclass(frozen=True)
class EmailDispatchResult:
    message_id: str
    provider: str
    status: str
    recipient: str
    subject: str
    dedupe_key: str | None = None
    error: str | None = None


class EmailAdapter(Protocol):
    def send_transactional(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        dedupe_key: str | None = None,
    ) -> EmailDispatchResult: ...


class UnavailableEmailAdapter:
    """Fail closed when a configured production provider is not ready."""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def send_transactional(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        dedupe_key: str | None = None,
    ) -> EmailDispatchResult:
        return EmailDispatchResult(
            message_id="",
            provider="unavailable",
            status="failed",
            recipient=to_email,
            subject=subject,
            dedupe_key=dedupe_key,
            error=self.reason,
        )


class LocalInboxEmailAdapter:
    """Deterministic local test-inbox email adapter writing files to disk with deduplication."""

    def __init__(self, inbox_dir: str) -> None:
        self.inbox_dir = Path(inbox_dir).resolve()
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self._seen_keys_file = self.inbox_dir / "_dedupe_keys.json"

    def _load_seen(self) -> set[str]:
        if not self._seen_keys_file.exists():
            return set()
        try:
            return set(json.loads(self._seen_keys_file.read_text(encoding="utf-8")))
        except Exception:
            return set()

    def _save_seen(self, keys: set[str]) -> None:
        self._seen_keys_file.write_text(json.dumps(sorted(keys)), encoding="utf-8")

    def send_transactional(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        dedupe_key: str | None = None,
    ) -> EmailDispatchResult:
        if dedupe_key:
            seen = self._load_seen()
            if dedupe_key in seen:
                return EmailDispatchResult(
                    message_id=f"dedup-{dedupe_key}",
                    provider="local_inbox",
                    status="deduplicated",
                    recipient=to_email,
                    subject=subject,
                    dedupe_key=dedupe_key,
                )
            seen.add(dedupe_key)
            self._save_seen(seen)

        msg_id = f"local-{uuid.uuid4().hex[:16]}"
        payload = {
            "message_id": msg_id,
            "from": get_settings().EMAIL_FROM,
            "to": to_email,
            "subject": subject,
            "text_body": text_body,
            "html_body": html_body,
            "dedupe_key": dedupe_key,
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }
        out_file = self.inbox_dir / f"{msg_id}.json"
        out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return EmailDispatchResult(
            message_id=msg_id,
            provider="local_inbox",
            status="delivered_to_test_inbox",
            recipient=to_email,
            subject=subject,
            dedupe_key=dedupe_key,
        )

    def list_messages(self, limit: int = 50) -> list[dict]:
        files = sorted(
            [p for p in self.inbox_dir.glob("local-*.json")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        results = []
        for f in files[:limit]:
            try:
                results.append(json.loads(f.read_text(encoding="utf-8")))
            except Exception:
                continue
        return results


class ResendEmailAdapter:
    """Resend transactional email HTTP adapter (live only when RESEND_API_KEY is configured)."""

    def __init__(
        self,
        api_key: str,
        from_email: str,
        *,
        reply_to: str = "",
        unsubscribe_url: str = "",
    ) -> None:
        self.api_key = api_key
        self.from_email = from_email
        self.reply_to = reply_to
        self.unsubscribe_url = unsubscribe_url

    def send_transactional(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        dedupe_key: str | None = None,
    ) -> EmailDispatchResult:
        if not self.api_key:
            return EmailDispatchResult(
                message_id="",
                provider="resend",
                status="failed",
                recipient=to_email,
                subject=subject,
                dedupe_key=dedupe_key,
                error="RESEND_API_KEY is not configured.",
            )
        db = get_admin_session()
        try:
            if is_email_suppressed(db, to_email):
                return EmailDispatchResult(
                    message_id="",
                    provider="resend",
                    status="suppressed",
                    recipient=to_email,
                    subject=subject,
                    dedupe_key=dedupe_key,
                    error="Recipient is on the email suppression list.",
                )
        except Exception as exc:
            return EmailDispatchResult(
                message_id="",
                provider="resend",
                status="failed",
                recipient=to_email,
                subject=subject,
                dedupe_key=dedupe_key,
                error=f"Could not verify email suppression status: {exc}",
            )
        finally:
            db.close()
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if dedupe_key:
            headers["Idempotency-Key"] = dedupe_key
        if self.unsubscribe_url:
            headers["List-Unsubscribe"] = f"<{self.unsubscribe_url}>"

        body = {
            "from": self.from_email,
            "to": [to_email],
            "subject": subject,
            "text": text_body,
        }
        if self.reply_to:
            body["reply_to"] = [self.reply_to]
        if html_body:
            body["html"] = html_body

        try:
            resp = httpx.post(
                "https://api.resend.com/emails",
                headers=headers,
                json=body,
                timeout=10.0,
            )
            if resp.status_code >= 400:
                return EmailDispatchResult(
                    message_id="",
                    provider="resend",
                    status="failed",
                    recipient=to_email,
                    subject=subject,
                    dedupe_key=dedupe_key,
                    error=f"Resend HTTP {resp.status_code}: {resp.text[:200]}",
                )
            data = resp.json()
            return EmailDispatchResult(
                message_id=str(data.get("id", "")),
                provider="resend",
                status="sent",
                recipient=to_email,
                subject=subject,
                dedupe_key=dedupe_key,
            )
        except Exception as exc:
            return EmailDispatchResult(
                message_id="",
                provider="resend",
                status="failed",
                recipient=to_email,
                subject=subject,
                dedupe_key=dedupe_key,
                error=str(exc),
            )


def get_email_adapter() -> EmailAdapter:
    settings = get_settings()
    status = get_email_status(settings)
    if status["send_ready"] and status["backend"] == "resend":
        return ResendEmailAdapter(
            settings.RESEND_API_KEY,
            settings.EMAIL_FROM,
            reply_to=settings.EMAIL_REPLY_TO,
            unsubscribe_url=settings.EMAIL_UNSUBSCRIBE_URL,
        )
    if status["send_ready"] and status["backend"] == "local_inbox":
        return LocalInboxEmailAdapter(settings.LOCAL_EMAIL_INBOX_PATH)
    return UnavailableEmailAdapter(status["reason"])


class GmailDraftAdapter:
    """Create Gmail drafts through the Gmail API; deliberately has no send method."""

    API_ROOT = "https://gmail.googleapis.com/gmail/v1/users/me"

    def __init__(self, access_token: str, *, client: httpx.Client | None = None) -> None:
        if not access_token.strip():
            raise ValueError("Gmail OAuth access token is required")
        self._token = access_token
        self._client = client or httpx.Client(timeout=10.0)

    @staticmethod
    def _raw_message(*, to_email: str, subject: str, text_body: str) -> str:
        from email.message import EmailMessage

        message = EmailMessage()
        message["To"] = to_email
        message["Subject"] = subject
        message.set_content(text_body)
        return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii").rstrip("=")

    def create_draft(self, *, to_email: str, subject: str, text_body: str) -> dict[str, str]:
        response = self._client.post(
            f"{self.API_ROOT}/drafts",
            headers={"Authorization": f"Bearer {self._token}"},
            json={"message": {"raw": self._raw_message(
                to_email=to_email, subject=subject, text_body=text_body
            )}},
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("id") or not payload.get("message", {}).get("id"):
            raise ValueError("Gmail draft response is missing draft identifiers")
        return {"draft_id": str(payload["id"]), "message_id": str(payload["message"]["id"])}

    def get_message(self, *, message_id: str) -> dict:
        response = self._client.get(
            f"{self.API_ROOT}/messages/{message_id}",
            headers={"Authorization": f"Bearer {self._token}"},
            params={"format": "full"},
        )
        response.raise_for_status()
        payload = response.json()
        if str(payload.get("id")) != message_id:
            raise ValueError("Gmail returned a mismatched message identifier")
        return payload


_EMAIL_RE = re.compile(r"^[^@\s]+@([^@\s]+)$")


def _sender_domain_is_real(address: str) -> bool:
    match = _EMAIL_RE.match(address.strip())
    if not match:
        return False
    domain = match.group(1).lower()
    return domain not in {"localhost", "example", "example.com", "agroverse.example"} and "." in domain


def get_email_status(settings=None) -> dict[str, object]:
    """Return safe, non-secret delivery readiness for admin diagnostics."""
    settings = settings or get_settings()
    backend = settings.EMAIL_BACKEND.strip().lower()
    is_production = settings.APP_ENV.strip().lower() == "production"
    domain_is_real = _sender_domain_is_real(settings.EMAIL_FROM)
    webhook_configured = is_resend_signing_secret_valid(settings.EMAIL_WEBHOOK_SECRET.strip())
    unsubscribe_configured = bool(settings.EMAIL_UNSUBSCRIBE_URL.strip())

    if backend == "disabled":
        return {
            "backend": backend, "provider": "disabled", "mode": "disabled",
            "configured": False, "send_ready": False, "from_address": "",
            "domain_verified": False, "webhook_configured": False,
            "unsubscribe_configured": False, "local_inbox_enabled": False,
            "manual_outreach_approval_required": True,
            "reason": "Email delivery is disabled for this environment.",
        }

    if backend == "local_inbox":
        if is_production:
            return {
                "backend": backend,
                "provider": "local_inbox",
                "mode": "blocked",
                "configured": True,
                "send_ready": False,
                "from_address": settings.EMAIL_FROM,
                "domain_verified": False,
                "webhook_configured": False,
                "unsubscribe_configured": False,
                "local_inbox_enabled": True,
                "manual_outreach_approval_required": True,
                "reason": "Production cannot deliver through the local test inbox. Configure Resend or another approved provider.",
            }
        return {
            "backend": backend,
            "provider": "local_inbox",
            "mode": "local_test_inbox",
            "configured": True,
            "send_ready": True,
            "from_address": settings.EMAIL_FROM,
            "domain_verified": False,
            "webhook_configured": False,
            "unsubscribe_configured": False,
            "local_inbox_enabled": True,
            "manual_outreach_approval_required": True,
            "reason": "Development mode stores messages locally; no external email is sent.",
        }

    if backend != "resend":
        reason = f"Unsupported EMAIL_BACKEND '{settings.EMAIL_BACKEND}'. Use local_inbox for development or resend for production."
    elif not settings.RESEND_API_KEY.strip():
        reason = "RESEND_API_KEY is not configured."
    elif not domain_is_real:
        reason = "EMAIL_FROM must use a real verified sending domain, not an example or localhost address."
    elif not settings.EMAIL_DOMAIN_VERIFIED:
        reason = "EMAIL_DOMAIN_VERIFIED must be true after the sending domain is verified with Resend."
    elif not webhook_configured:
        reason = "EMAIL_WEBHOOK_SECRET must be a valid Resend signing secret (whsec_...) for bounce, complaint, and unsubscribe handling."
    elif not unsubscribe_configured:
        reason = "EMAIL_UNSUBSCRIBE_URL is required for production transactional email headers."
    else:
        reason = "Resend is configured for transactional delivery."

    ready = backend == "resend" and not any(
        (
            not settings.RESEND_API_KEY.strip(),
            not domain_is_real,
            not settings.EMAIL_DOMAIN_VERIFIED,
            not webhook_configured,
            not unsubscribe_configured,
        )
    )
    return {
        "backend": backend,
        "provider": "resend" if backend == "resend" else "unavailable",
        "mode": "transactional" if ready else "blocked",
        "configured": bool(settings.RESEND_API_KEY.strip() and domain_is_real),
        "send_ready": ready,
        "from_address": settings.EMAIL_FROM,
        "domain_verified": bool(settings.EMAIL_DOMAIN_VERIFIED and domain_is_real),
        "webhook_configured": webhook_configured,
        "unsubscribe_configured": unsubscribe_configured,
        "local_inbox_enabled": False,
        "manual_outreach_approval_required": True,
        "reason": reason,
    }


def dispatch_email_result_dict(res: EmailDispatchResult) -> dict:
    return asdict(res)
