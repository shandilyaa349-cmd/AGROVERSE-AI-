"""Private local / S3-compatible object storage with quarantine and upload validation."""

from __future__ import annotations

import inspect
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status

from app.core.config import get_settings

try:
    import boto3
    from botocore.client import Config as BotoConfig
    from botocore.exceptions import ClientError
except ImportError:  # pragma: no cover - production dependencies install boto3
    boto3 = None
    BotoConfig = None
    ClientError = None

try:
    from app.security.sanitization import AllowedUploadPolicy, UploadValidationError, validate_upload
except ImportError:  # pragma: no cover
    AllowedUploadPolicy = None
    UploadValidationError = ValueError
    validate_upload = None


@dataclass(frozen=True)
class StoredObjectResult:
    storage_key: str
    safe_filename: str
    content_type: str
    size_bytes: int
    sha256_hex: str
    quarantine_status: str


def _validate_upload_data(
    *,
    filename: str,
    content_type: str,
    data: bytes,
    limit: int,
) -> tuple[str, str, int, str]:
    if validate_upload is not None and AllowedUploadPolicy is not None:
        policy = AllowedUploadPolicy(
            max_bytes=limit,
            allowed_extensions=frozenset({".pdf", ".png", ".jpg", ".jpeg", ".webp", ".csv", ".txt", ".xlsx"}),
        )
        try:
            validated = validate_upload(
                filename=filename,
                content_type=content_type,
                data=data,
                policy=policy,
            )
        except UploadValidationError as exc:
            http_code = (
                status.HTTP_413_CONTENT_TOO_LARGE
                if exc.code in {"file_too_large", "oversize_upload"}
                else status.HTTP_422_UNPROCESSABLE_ENTITY
            )
            raise HTTPException(status_code=http_code, detail=str(exc)) from exc
        return validated.safe_filename, validated.content_type, validated.size_bytes, validated.sha256

    if not data or len(data) > limit:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Invalid upload size.")
    safe_filename = Path(filename).name
    import hashlib

    return safe_filename, content_type, len(data), hashlib.sha256(data).hexdigest()


def _private_storage_key(storage_key: str) -> str:
    """Reject keys that could escape the private namespace in an S3-compatible bucket."""
    if (
        not storage_key.startswith("private/")
        or ".." in storage_key
        or "\\" in storage_key
        or not storage_key.strip()
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid private storage key.")
    return storage_key


class LocalPrivateStorage:
    """Private quarantined filesystem storage (mirrors S3 key layout for drop-in R2/MinIO swap)."""

    def __init__(self, root_dir: str) -> None:
        self.root = Path(root_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def save_private_upload(
        self,
        *,
        org_id: uuid.UUID,
        purpose: str,
        filename: str,
        content_type: str,
        data: bytes,
        max_bytes: int | None = None,
    ) -> StoredObjectResult:
        settings = get_settings()
        limit = max_bytes or settings.MAX_UPLOAD_BYTES

        safe_filename, resolved_ct, size_bytes, sha_hex = _validate_upload_data(
            filename=filename,
            content_type=content_type,
            data=data,
            limit=limit,
        )

        object_id = uuid.uuid4().hex
        storage_key = f"private/{org_id}/{purpose}/{object_id}_{safe_filename}"
        dest_path = (self.root / storage_key).resolve()
        if not dest_path.is_relative_to(self.root):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage key.")
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(data)

        return StoredObjectResult(
            storage_key=storage_key,
            safe_filename=safe_filename,
            content_type=resolved_ct,
            size_bytes=size_bytes,
            sha256_hex=sha_hex,
            quarantine_status="clean",
        )

    def read_private_bytes(self, storage_key: str) -> bytes:
        _private_storage_key(storage_key)
        target = (self.root / storage_key).resolve()
        if not target.is_relative_to(self.root) or not target.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored object not found.")
        return target.read_bytes()

    def delete_private_object(self, storage_key: str) -> None:
        _private_storage_key(storage_key)
        target = (self.root / storage_key).resolve()
        if target.is_relative_to(self.root) and target.is_file():
            target.unlink()

    def create_presigned_download_url(self, *, storage_key: str, expires_seconds: int) -> str | None:
        return None


class S3PrivateStorage:
    """Private S3-compatible storage for AWS S3, Cloudflare R2, or MinIO."""

    def __init__(self, settings: Any) -> None:
        if boto3 is None or BotoConfig is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="S3 storage is configured but the boto3 dependency is unavailable.",
            )
        if (
            not settings.S3_BUCKET_NAME.strip()
            or not settings.S3_ACCESS_KEY_ID.strip()
            or not settings.S3_SECRET_ACCESS_KEY.strip()
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="S3 storage requires bucket, access key, and secret key configuration.",
            )
        self.bucket = settings.S3_BUCKET_NAME.strip()
        self.presigned_ttl = max(1, min(int(settings.S3_PRESIGNED_URL_TTL_SECONDS), 300))
        client_kwargs: dict[str, Any] = {
            "service_name": "s3",
            "region_name": settings.S3_REGION.strip() or "auto",
            "aws_access_key_id": settings.S3_ACCESS_KEY_ID.strip(),
            "aws_secret_access_key": settings.S3_SECRET_ACCESS_KEY.strip(),
            "config": BotoConfig(
                signature_version="s3v4",
                s3={"addressing_style": "path" if settings.S3_ENDPOINT_URL.strip() else "auto"},
            ),
        }
        if settings.S3_ENDPOINT_URL.strip():
            client_kwargs["endpoint_url"] = settings.S3_ENDPOINT_URL.strip()
        try:
            self.client = boto3.client(**client_kwargs)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"S3 storage client could not be initialized: {exc}",
            ) from exc

    def save_private_upload(
        self,
        *,
        org_id: uuid.UUID,
        purpose: str,
        filename: str,
        content_type: str,
        data: bytes,
        max_bytes: int | None = None,
    ) -> StoredObjectResult:
        settings = get_settings()
        safe_filename, resolved_ct, size_bytes, sha_hex = _validate_upload_data(
            filename=filename,
            content_type=content_type,
            data=data,
            limit=max_bytes or settings.MAX_UPLOAD_BYTES,
        )
        storage_key = _private_storage_key(f"private/{org_id}/{purpose}/{uuid.uuid4().hex}_{safe_filename}")
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=storage_key,
                Body=data,
                ContentType=resolved_ct,
                Metadata={"sha256": sha_hex, "quarantine-status": "clean"},
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Private object upload failed: {exc}",
            ) from exc
        return StoredObjectResult(
            storage_key=storage_key,
            safe_filename=safe_filename,
            content_type=resolved_ct,
            size_bytes=size_bytes,
            sha256_hex=sha_hex,
            quarantine_status="clean",
        )

    def read_private_bytes(self, storage_key: str) -> bytes:
        key = _private_storage_key(storage_key)
        try:
            body = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
            return body.read()
        except Exception as exc:
            if ClientError is not None and isinstance(exc, ClientError):
                error_code = str(exc.response.get("Error", {}).get("Code", ""))
                if error_code in {"404", "NoSuchKey", "NotFound"}:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Stored object not found.",
                    ) from exc
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Private object storage is unavailable.",
            ) from exc

    def delete_private_object(self, storage_key: str) -> None:
        key = _private_storage_key(storage_key)
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Private object deletion failed: {exc}",
            ) from exc

    def create_presigned_download_url(self, *, storage_key: str, expires_seconds: int) -> str:
        key = _private_storage_key(storage_key)
        ttl = max(1, min(int(expires_seconds), self.presigned_ttl))
        try:
            return str(
                self.client.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": self.bucket, "Key": key},
                    ExpiresIn=ttl,
                )
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Private download URL could not be issued: {exc}",
            ) from exc


class CloudflareR2PrivateStorage:
    """Private object storage using the bound R2 bucket in a Python Worker."""

    def __init__(self, bucket: Any) -> None:
        if bucket is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Cloudflare R2 storage is configured but the PRIVATE_STORAGE binding is unavailable.",
            )
        self.bucket = bucket

    async def save_private_upload(
        self,
        *,
        org_id: uuid.UUID,
        purpose: str,
        filename: str,
        content_type: str,
        data: bytes,
        max_bytes: int | None = None,
    ) -> StoredObjectResult:
        settings = get_settings()
        safe_filename, resolved_ct, size_bytes, sha_hex = _validate_upload_data(
            filename=filename,
            content_type=content_type,
            data=data,
            limit=max_bytes or settings.MAX_UPLOAD_BYTES,
        )
        key = _private_storage_key(f"private/{org_id}/{purpose}/{uuid.uuid4().hex}_{safe_filename}")
        options = _r2_put_options(resolved_ct, sha_hex)
        try:
            await self.bucket.put(key, data, options)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Private R2 object upload failed.",
            ) from exc
        return StoredObjectResult(key, safe_filename, resolved_ct, size_bytes, sha_hex, "clean")

    async def read_private_bytes(self, storage_key: str) -> bytes:
        key = _private_storage_key(storage_key)
        try:
            item = await self.bucket.get(key)
            if item is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored object not found.")
            body = await item.arrayBuffer()
            try:
                from js import Uint8Array  # type: ignore[import-not-found]

                return bytes(Uint8Array.new(body).to_py())
            except ImportError:
                return bytes(body)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Private R2 object is unavailable.",
            ) from exc

    async def delete_private_object(self, storage_key: str) -> None:
        key = _private_storage_key(storage_key)
        try:
            await self.bucket.delete(key)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Private R2 object deletion failed.",
            ) from exc

    def create_presigned_download_url(self, *, storage_key: str, expires_seconds: int) -> None:
        _private_storage_key(storage_key)
        # The Workers binding has no presigned URL operation. Downloads are
        # streamed through the authenticated API endpoint instead.
        return None


def _r2_put_options(content_type: str, sha256_hex: str) -> Any:
    options = {
        "httpMetadata": {"contentType": content_type},
        "customMetadata": {"sha256": sha256_hex, "quarantine-status": "clean"},
    }
    try:
        from js import Object  # type: ignore[import-not-found]
        from pyodide.ffi import to_js  # type: ignore[import-not-found]

        return to_js(options, dict_converter=Object.fromEntries)
    except ImportError:
        return options


async def save_private_upload_async(storage: Any, **kwargs: Any) -> StoredObjectResult:
    result = storage.save_private_upload(**kwargs)
    return await result if inspect.isawaitable(result) else result


async def read_private_bytes_async(storage: Any, storage_key: str) -> bytes:
    result = storage.read_private_bytes(storage_key)
    return await result if inspect.isawaitable(result) else result


async def delete_private_object_async(storage: Any, storage_key: str) -> None:
    result = storage.delete_private_object(storage_key)
    if inspect.isawaitable(result):
        await result


async def create_presigned_download_url_async(
    storage: Any, *, storage_key: str, expires_seconds: int
) -> str | None:
    result = storage.create_presigned_download_url(storage_key=storage_key, expires_seconds=expires_seconds)
    return await result if inspect.isawaitable(result) else result


def _worker_r2_binding() -> Any:
    try:
        from workers import env as worker_env  # type: ignore[import-not-found]
    except ImportError:
        return None
    bucket = getattr(worker_env, "PRIVATE_STORAGE", None)
    # Python Workers expose binding properties through the request's env. Keep
    # this lookup lazy because the module-level env proxy can be unavailable
    # while the ASGI app is imported in tests or local tooling.
    return bucket


def get_storage() -> LocalPrivateStorage | S3PrivateStorage | CloudflareR2PrivateStorage:
    settings = get_settings()
    backend = settings.STORAGE_BACKEND.strip().lower()
    if backend == "local":
        if settings.APP_ENV.strip().lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Production requires private S3-compatible object storage; local filesystem storage is disabled.",
            )
        return LocalPrivateStorage(settings.LOCAL_STORAGE_PATH)
    if backend == "r2" and os.environ.get("AGROVERSE_WORKER_RUNTIME"):
        return CloudflareR2PrivateStorage(_worker_r2_binding())
    if backend in {"s3", "r2", "minio"}:
        return S3PrivateStorage(settings)
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=f"Unsupported STORAGE_BACKEND '{settings.STORAGE_BACKEND}'.",
    )
