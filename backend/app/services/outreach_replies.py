"""Provider-neutral inbound reply normalization for Resend and Gmail payloads."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.utils import getaddresses, parseaddr
from html.parser import HTMLParser
from typing import Any, Mapping

from app.services.email_suppressions import normalize_email


class ReplyNormalizationError(ValueError):
    """Raised when an inbound payload has no trustworthy sender."""


@dataclass(frozen=True)
class InboundReply:
    provider: str
    provider_message_id: str
    thread_id: str | None
    sender_email: str
    sender_name: str
    recipient_emails: tuple[str, ...]
    subject: str
    body_text: str
    body_html: str | None
    received_at: datetime
    in_reply_to: str | None = None
    references: tuple[str, ...] = ()
    headers: Mapping[str, str] = field(default_factory=dict)


class _HTMLTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        return " ".join(" ".join(self.parts).split())


def _header_map(value: Any) -> dict[str, str]:
    if not isinstance(value, list):
        return {}
    result: dict[str, str] = {}
    for item in value:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name") or "").strip().lower()
        raw = item.get("value")
        if name and raw is not None:
            result[name] = _decode_header(str(raw))
    return result


def _decode_header(value: str) -> str:
    try:
        return str(make_header(decode_header(value))).strip()
    except (LookupError, UnicodeError, ValueError):
        return value.strip()


def _decode_base64url(value: str) -> str:
    padded = value + ("=" * (-len(value) % 4))
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", "replace")
    except (ValueError, UnicodeEncodeError):
        return ""


def _address(value: Any) -> tuple[str, str]:
    if isinstance(value, Mapping):
        value = value.get("email") or value.get("address") or value.get("value") or ""
    name, address = parseaddr(str(value or ""))
    normalized = normalize_email(address)
    if not normalized or "@" not in normalized:
        raise ReplyNormalizationError("Inbound reply is missing a valid sender address")
    return normalized, _decode_header(name).strip()


def _addresses(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    values = value if isinstance(value, list) else [value]
    pairs = getaddresses([str(item) for item in values if item is not None])
    normalized: list[str] = []
    for _, address in pairs:
        candidate = normalize_email(address)
        if candidate and "@" in candidate and candidate not in normalized:
            normalized.append(candidate)
    return tuple(normalized)


def _parse_received_at(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _gmail_bodies(part: Mapping[str, Any]) -> tuple[str, str | None]:
    text_body = ""
    html_body: str | None = None
    mime_type = str(part.get("mimeType") or "").lower()
    body = part.get("body")
    if isinstance(body, Mapping) and body.get("data"):
        decoded = _decode_base64url(str(body["data"]))
        if mime_type == "text/plain":
            text_body = decoded
        elif mime_type == "text/html":
            html_body = decoded
    parts = part.get("parts")
    if isinstance(parts, list):
        for child in parts:
            if not isinstance(child, Mapping):
                continue
            child_text, child_html = _gmail_bodies(child)
            if child_text and not text_body:
                text_body = child_text
            if child_html and html_body is None:
                html_body = child_html
    return text_body, html_body


def _html_to_text(value: str) -> str:
    parser = _HTMLTextParser()
    parser.feed(value)
    return parser.text()


def _strip_quoted_history(value: str) -> str:
    lines = value.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    kept: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(">") or stripped.lower().startswith("-----original message"):
            break
        if re.match(r"^on .+ wrote:$", stripped, flags=re.IGNORECASE):
            break
        kept.append(line)
    return "\n".join(kept).strip()


def normalize_inbound_reply(payload: Mapping[str, Any], *, provider: str) -> InboundReply:
    """Normalize a Resend webhook/fetched email or Gmail message response.

    Resend webhook events contain metadata only.  If the caller has not fetched
    the message body, this function preserves an empty body rather than inventing
    content; the Resend skill requires the receiving API lookup to happen before
    body-dependent processing.
    """

    provider_name = provider.strip().lower()
    root = payload.get("data") if isinstance(payload.get("data"), Mapping) else payload
    data = root if isinstance(root, Mapping) else {}
    gmail_payload = data.get("payload") if isinstance(data.get("payload"), Mapping) else {}
    headers = _header_map(gmail_payload.get("headers"))
    if not headers:
        headers = _header_map(data.get("headers"))

    sender_value = data.get("from") or data.get("sender") or headers.get("from")
    sender_email, sender_name = _address(sender_value)
    recipients = _addresses(data.get("to") or headers.get("to"))
    if not recipients:
        recipients = _addresses(data.get("cc") or headers.get("cc"))

    text_body = str(data.get("text") or data.get("text_body") or data.get("body_text") or "")
    html_body_value = data.get("html") or data.get("html_body")
    html_body = str(html_body_value) if html_body_value else None
    if gmail_payload:
        gmail_text, gmail_html = _gmail_bodies(gmail_payload)
        text_body = text_body or gmail_text
        html_body = html_body or gmail_html
    if not text_body and html_body:
        text_body = _html_to_text(html_body)

    message_id = str(
        data.get("message_id")
        or data.get("email_id")
        or data.get("id")
        or headers.get("message-id")
        or ""
    ).strip()
    subject = _decode_header(str(data.get("subject") or headers.get("subject") or "")).strip()
    references_value = data.get("references") or headers.get("references") or ""
    references = tuple(item for item in str(references_value).split() if item)
    in_reply_to = str(data.get("in_reply_to") or headers.get("in-reply-to") or "").strip() or None

    return InboundReply(
        provider=provider_name,
        provider_message_id=message_id,
        thread_id=(str(data.get("thread_id") or data.get("threadId") or "").strip() or None),
        sender_email=sender_email,
        sender_name=sender_name,
        recipient_emails=recipients,
        subject=subject,
        body_text=_strip_quoted_history(text_body),
        body_html=html_body,
        received_at=_parse_received_at(data.get("received_at") or data.get("internalDate")),
        in_reply_to=in_reply_to,
        references=references,
        headers=headers,
    )
