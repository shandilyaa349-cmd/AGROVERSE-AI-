"""Resend/Svix webhook signing-secret and request verification helpers."""

from __future__ import annotations

import base64
import binascii
import hmac
import time

WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS = 300


def decode_resend_signing_secret(signing_secret: str) -> bytes | None:
    """Decode the dashboard's whsec_ secret, rejecting generic shared tokens."""
    if not signing_secret.startswith("whsec_"):
        return None
    try:
        secret = base64.b64decode(signing_secret.removeprefix("whsec_"), validate=True)
    except (ValueError, binascii.Error):
        return None
    return secret or None


def is_resend_signing_secret_valid(signing_secret: str) -> bool:
    return decode_resend_signing_secret(signing_secret) is not None


def verify_resend_signature(
    *,
    raw_body: bytes,
    message_id: str | None,
    timestamp: str | None,
    signature_header: str | None,
    signing_secret: str,
    now: float | None = None,
) -> bool:
    """Verify Svix v1 signatures over the original body and enforce replay tolerance."""
    if (
        not message_id
        or len(message_id) > 256
        or not timestamp
        or len(timestamp) > 12
        or not timestamp.isascii()
        or not timestamp.isdigit()
        or not signature_header
    ):
        return False
    secret = decode_resend_signing_secret(signing_secret)
    if secret is None:
        return False
    try:
        timestamp_value = int(timestamp)
    except ValueError:
        return False
    current_time = time.time() if now is None else now
    if abs(current_time - timestamp_value) > WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS:
        return False

    signed_content = message_id.encode("utf-8") + b"." + timestamp.encode("ascii") + b"." + raw_body
    expected = base64.b64encode(hmac.digest(secret, signed_content, "sha256")).decode("ascii")
    for item in signature_header.split():
        version, separator, candidate = item.partition(",")
        if separator and version == "v1" and hmac.compare_digest(candidate, expected):
            return True
    return False
