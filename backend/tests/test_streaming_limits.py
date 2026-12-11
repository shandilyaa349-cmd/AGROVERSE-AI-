import pytest
from fastapi import HTTPException

from app.api.v1.verification import _read_upload_with_limit
from app.security.ask_guards import ResponseSizeExceededError
from app.trade_ai.ask.providers import FetchProvider


class _ChunkedUpload:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0
        self.read_sizes: list[int] = []

    async def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        if self.offset >= len(self.data):
            return b""
        chunk = self.data[self.offset : self.offset + size]
        self.offset += len(chunk)
        return chunk


@pytest.mark.asyncio
async def test_verification_upload_stops_after_first_byte_over_limit() -> None:
    upload = _ChunkedUpload(b"123456789-unread-data")

    with pytest.raises(HTTPException) as exc_info:
        await _read_upload_with_limit(upload, 8)  # type: ignore[arg-type]

    assert exc_info.value.status_code == 413
    assert upload.offset == 9
    assert len(upload.read_sizes) == 1


def test_fetch_response_stops_consuming_after_first_oversized_chunk(monkeypatch) -> None:
    monkeypatch.setattr("app.trade_ai.ask.providers.DEFAULT_MAX_FETCH_BYTES", 8)
    consumed: list[bytes] = []

    class Response:
        headers = {"content-type": "text/plain"}

        def iter_bytes(self):
            for chunk in (b"1234", b"5678", b"9", b"unread"):
                consumed.append(chunk)
                yield chunk

    with pytest.raises(ResponseSizeExceededError, match="fetch limit"):
        FetchProvider._read_response_with_cap(Response())  # type: ignore[arg-type]

    assert consumed == [b"1234", b"5678", b"9"]
