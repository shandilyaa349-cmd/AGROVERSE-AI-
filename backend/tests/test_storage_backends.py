import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services import storage


def _settings(**overrides):
    values = {
        "APP_ENV": "development",
        "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_PATH": "./storage_data/test-storage",
        "MAX_UPLOAD_BYTES": 1024 * 1024,
        "S3_ENDPOINT_URL": "https://s3.example.test",
        "S3_BUCKET_NAME": "agroverse-private",
        "S3_ACCESS_KEY_ID": "access",
        "S3_SECRET_ACCESS_KEY": "secret",
        "S3_REGION": "auto",
        "S3_PRESIGNED_URL_TTL_SECONDS": 120,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_production_local_storage_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(storage, "get_settings", lambda: _settings(APP_ENV="production"))

    with pytest.raises(HTTPException) as exc_info:
        storage.get_storage()

    assert exc_info.value.status_code == 503
    assert "S3-compatible" in str(exc_info.value.detail)


def test_s3_storage_upload_read_and_presigned_download(monkeypatch) -> None:
    calls = []

    class Body:
        def read(self):
            return b"hello storage"

    class FakeClient:
        def put_object(self, **kwargs):
            calls.append(("put", kwargs))

        def get_object(self, **kwargs):
            calls.append(("get", kwargs))
            return {"Body": Body()}

        def generate_presigned_url(self, *args, **kwargs):
            calls.append(("presign", args, kwargs))
            return "https://s3.example.test/agroverse-private/private/file?X-Amz-Expires=120"

        def delete_object(self, **kwargs):
            calls.append(("delete", kwargs))

    fake_client = FakeClient()
    monkeypatch.setattr(storage, "boto3", SimpleNamespace(client=lambda **kwargs: fake_client))
    monkeypatch.setattr(storage, "get_settings", lambda: _settings(STORAGE_BACKEND="s3"))

    backend = storage.get_storage()
    stored = backend.save_private_upload(
        org_id=uuid4(),
        purpose="verification_evidence",
        filename="certificate.txt",
        content_type="text/plain",
        data=b"hello storage",
    )

    assert stored.storage_key.startswith("private/")
    assert stored.quarantine_status == "clean"
    assert backend.read_private_bytes(stored.storage_key) == b"hello storage"
    assert backend.create_presigned_download_url(
        storage_key=stored.storage_key, expires_seconds=120
    ).startswith("https://s3.example.test/")
    backend.delete_private_object(stored.storage_key)
    assert [call[0] for call in calls] == ["put", "get", "presign", "delete"]


def test_s3_storage_rejects_non_private_keys(monkeypatch) -> None:
    monkeypatch.setattr(storage, "boto3", SimpleNamespace(client=lambda **kwargs: SimpleNamespace()))
    backend = storage.S3PrivateStorage(_settings())

    with pytest.raises(HTTPException) as exc_info:
        backend.create_presigned_download_url(storage_key="public/file.txt", expires_seconds=120)

    assert exc_info.value.status_code == 400


def test_s3_storage_fails_clearly_when_optional_dependency_is_disabled(monkeypatch) -> None:
    monkeypatch.setattr(storage, "boto3", None)
    monkeypatch.setattr(storage, "BotoConfig", None)

    with pytest.raises(HTTPException) as exc_info:
        storage.S3PrivateStorage(_settings())

    assert exc_info.value.status_code == 503
    assert "boto3 dependency is unavailable" in str(exc_info.value.detail)


def test_cloudflare_r2_upload_read_delete_uses_private_binding(monkeypatch) -> None:
    calls = []

    class StoredBody:
        async def arrayBuffer(self):
            return bytearray(b"r2 private data")

    class FakeBucket:
        async def put(self, key, body, options):
            calls.append(("put", key, body, options))

        async def get(self, key):
            calls.append(("get", key))
            return StoredBody()

        async def delete(self, key):
            calls.append(("delete", key))

    bucket = FakeBucket()
    monkeypatch.setattr(storage, "get_settings", lambda: _settings(STORAGE_BACKEND="r2"))
    monkeypatch.setenv("AGROVERSE_WORKER_RUNTIME", "1")
    monkeypatch.setattr(storage, "_worker_r2_binding", lambda: bucket)

    backend = storage.get_storage()
    assert isinstance(backend, storage.CloudflareR2PrivateStorage)
    stored = asyncio.run(
        backend.save_private_upload(
            org_id=uuid4(),
            purpose="ask_document",
            filename="evidence.txt",
            content_type="text/plain",
            data=b"r2 private data",
        )
    )
    assert asyncio.run(backend.read_private_bytes(stored.storage_key)) == b"r2 private data"
    asyncio.run(backend.delete_private_object(stored.storage_key))
    assert [call[0] for call in calls] == ["put", "get", "delete"]
    assert calls[0][1].startswith("private/")


def test_cloudflare_r2_requires_worker_binding(monkeypatch) -> None:
    monkeypatch.setattr(storage, "get_settings", lambda: _settings(STORAGE_BACKEND="r2"))
    monkeypatch.setenv("AGROVERSE_WORKER_RUNTIME", "1")
    monkeypatch.setattr(storage, "_worker_r2_binding", lambda: None)

    with pytest.raises(HTTPException, match="PRIVATE_STORAGE binding is unavailable"):
        storage.get_storage()
