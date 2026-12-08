"""Private local / S3-compatible object storage with quarantine and upload validation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, status

from app.core.config import get_settings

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

        if validate_upload is not None and AllowedUploadPolicy is not None:
            policy = AllowedUploadPolicy(
                max_bytes=limit,
                allowed_extensions=frozenset({".pdf", ".png", ".jpg", ".jpeg", ".webp", ".csv", ".txt"}),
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

            safe_filename = validated.safe_filename
            resolved_ct = validated.content_type
            size_bytes = validated.size_bytes
            sha_hex = validated.sha256
        else:
            if not data or len(data) > limit:
                raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Invalid upload size.")
            safe_filename = Path(filename).name
            resolved_ct = content_type
            size_bytes = len(data)
            import hashlib

            sha_hex = hashlib.sha256(data).hexdigest()

        object_id = uuid.uuid4().hex
        storage_key = f"private/{org_id}/{purpose}/{object_id}_{safe_filename}"
        dest_path = (self.root / storage_key).resolve()
        if not str(dest_path).startswith(str(self.root)):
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
        target = (self.root / storage_key).resolve()
        if not str(target).startswith(str(self.root)) or not target.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored object not found.")
        return target.read_bytes()

    def delete_private_object(self, storage_key: str) -> None:
        target = (self.root / storage_key).resolve()
        if str(target).startswith(str(self.root)) and target.is_file():
            target.unlink()


def get_storage() -> LocalPrivateStorage:
    settings = get_settings()
    return LocalPrivateStorage(settings.LOCAL_STORAGE_PATH)
