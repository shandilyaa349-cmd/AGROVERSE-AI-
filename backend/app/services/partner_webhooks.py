"""Local-only webhook signing contract. No outbound delivery is enabled."""
import hashlib
import hmac
import time
from collections.abc import Callable


def sign(secret: bytes, event_id: str, timestamp: int, body: bytes) -> str:
    if len(secret) < 32 or not event_id or "." in event_id:
        raise ValueError("Invalid signing parameters")
    message = event_id.encode() + b"." + str(timestamp).encode() + b"." + body
    return "v1=" + hmac.new(secret, message, hashlib.sha256).hexdigest()

def verify(secret: bytes, event_id: str, timestamp: int, body: bytes, signature: str,
           consume_event: Callable[[str], bool], *, current_time: int | None = None) -> bool:
    """consume_event must atomically accept an unseen event ID once."""
    if abs((int(time.time()) if current_time is None else current_time) - timestamp) > 300:
        return False
    try:
        expected = sign(secret, event_id, timestamp, body)
    except ValueError:
        return False
    return hmac.compare_digest(expected, signature) and consume_event(event_id)

