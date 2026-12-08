"""Transactional email adapter (local test inbox + Resend adapter interface)."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import httpx

from app.core.config import get_settings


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

    def __init__(self, api_key: str, from_email: str) -> None:
        self.api_key = api_key
        self.from_email = from_email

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
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if dedupe_key:
            headers["Idempotency-Key"] = dedupe_key

        body = {
            "from": self.from_email,
            "to": [to_email],
            "subject": subject,
            "text": text_body,
        }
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
    if settings.EMAIL_BACKEND == "resend" and settings.RESEND_API_KEY:
        return ResendEmailAdapter(settings.RESEND_API_KEY, settings.EMAIL_FROM)
    return LocalInboxEmailAdapter(settings.LOCAL_EMAIL_INBOX_PATH)


def dispatch_email_result_dict(res: EmailDispatchResult) -> dict:
    return asdict(res)
