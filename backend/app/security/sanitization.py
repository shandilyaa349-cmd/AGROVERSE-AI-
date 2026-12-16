"""Safe CSV export sanitization and upload validation/quarantine scanning."""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
from dataclasses import dataclass
from typing import Iterable, Sequence

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")

_DANGEROUS_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"MZ", "executable_pe"),
    (b"\x7fELF", "executable_elf"),
    (b"\xca\xfe\xba\xbe", "executable_macho"),
    (b"#!/", "shell_script"),
    (b"<?php", "php_script"),
    (b"<script", "embedded_script"),
    (b"javascript:", "javascript_uri"),
)

_MAGIC_HEADERS: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF-",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".docx": (b"PK\x03\x04",),
    ".xlsx": (b"PK\x03\x04",),
}

_EXTENSION_MIMES: dict[str, frozenset[str]] = {
    ".pdf": frozenset({"application/pdf"}),
    ".docx": frozenset({"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
    ".xlsx": frozenset({"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}),
    ".png": frozenset({"image/png"}),
    ".jpg": frozenset({"image/jpeg"}),
    ".jpeg": frozenset({"image/jpeg"}),
    ".webp": frozenset({"image/webp"}),
    ".csv": frozenset({"text/csv", "application/csv", "text/plain"}),
    ".txt": frozenset({"text/plain"}),
}


class UploadValidationError(Exception):
    """Raised when an uploaded file fails size, type, magic-byte, or quarantine checks."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class AllowedUploadPolicy:
    """Policy governing permitted document/image uploads."""

    max_bytes: int = 10 * 1024 * 1024
    allowed_extensions: frozenset[str] = frozenset(
        {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp", ".csv", ".txt", ".xlsx"}
    )
    allowed_mime_types: frozenset[str] = frozenset(
        {
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "image/png",
            "image/jpeg",
            "image/webp",
            "text/csv",
            "text/plain",
            "application/csv",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }
    )


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    """Result of validating and hashing an uploaded file."""

    safe_filename: str
    extension: str
    content_type: str
    size_bytes: int
    sha256: str


def sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection and strip unsafe control characters."""
    if value is None:
        return ""
    text = _CONTROL_CHARS_RE.sub("", str(value))
    stripped = text.lstrip(" ")
    if stripped.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def sanitize_csv_rows(rows: Iterable[Sequence[object]]) -> list[list[str]]:
    """Sanitize a table of rows for safe CSV serialization."""
    return [[sanitize_csv_cell(cell) for cell in row] for row in rows]


def render_safe_csv(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    """Render headers and rows into an injection-safe RFC 4180 CSV string."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow([sanitize_csv_cell(h) for h in headers])
    for row in rows:
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
    return buf.getvalue()


def sanitize_filename(filename: str) -> str:
    """Strip directory traversal, null bytes, and unsafe characters from a filename."""
    cleaned = filename.replace("\x00", "").replace("\\", "/")
    base = os.path.basename(cleaned).strip().lstrip(".")
    if not base:
        raise UploadValidationError("invalid_filename", "Filename cannot be empty.")

    stem, ext = os.path.splitext(base)
    safe_stem = _SAFE_FILENAME_RE.sub("_", stem).strip("._-") or "file"
    safe_ext = ext.lower()
    if safe_ext and not re.fullmatch(r"\.[a-z0-9]{1,10}", safe_ext):
        raise UploadValidationError("disallowed_extension", f"Invalid extension: {safe_ext}")

    max_stem = 80
    return f"{safe_stem[:max_stem]}{safe_ext}"


def scan_upload_bytes(data: bytes, extension: str) -> None:
    """Inspect file bytes for dangerous payloads and verify magic bytes for binary types."""
    head = data[:512]
    head_lower = head.lower()

    for sig, label in _DANGEROUS_SIGNATURES:
        if sig in (b"<script", b"<?php", b"javascript:"):
            if sig in head_lower:
                raise UploadValidationError(
                    "quarantined_payload",
                    f"Upload rejected by content scan ({label}).",
                )
        elif head.startswith(sig):
            raise UploadValidationError(
                "quarantined_payload",
                f"Upload rejected by binary signature scan ({label}).",
            )

    if extension == ".webp":
        if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            raise UploadValidationError(
                "magic_mismatch",
                "File content does not match WEBP header.",
            )
    elif extension in _MAGIC_HEADERS:
        prefixes = _MAGIC_HEADERS[extension]
        if not any(data.startswith(prefix) for prefix in prefixes):
            raise UploadValidationError(
                "magic_mismatch",
                f"File content does not match expected {extension} signature.",
            )
    elif extension in {".csv", ".txt"}:
        if b"\x00" in data:
            raise UploadValidationError(
                "quarantined_payload",
                "Text/CSV upload contains unexpected binary null bytes.",
            )


def validate_upload(
    *,
    filename: str,
    content_type: str,
    data: bytes,
    policy: AllowedUploadPolicy | None = None,
) -> ValidatedUpload:
    """Validate upload filename, MIME type, byte size, magic header, and payload safety."""
    active_policy = policy or AllowedUploadPolicy()
    if not data:
        raise UploadValidationError("empty_file", "Uploaded file is empty.")

    if len(data) > active_policy.max_bytes:
        raise UploadValidationError(
            "oversize_upload",
            f"Upload size {len(data)} bytes exceeds limit of {active_policy.max_bytes} bytes.",
        )

    safe_name = sanitize_filename(filename)
    _, ext = os.path.splitext(safe_name)
    ext = ext.lower()
    if ext not in active_policy.allowed_extensions:
        raise UploadValidationError(
            "disallowed_extension",
            f"File extension '{ext}' is not permitted.",
        )

    normalized_mime = (content_type or "").split(";")[0].strip().lower()
    if normalized_mime not in active_policy.allowed_mime_types or normalized_mime not in _EXTENSION_MIMES.get(ext, ()):
        raise UploadValidationError(
            "disallowed_mime",
            f"MIME type '{normalized_mime}' is not permitted.",
        )

    scan_upload_bytes(data, ext)
    digest = hashlib.sha256(data).hexdigest()
    return ValidatedUpload(
        safe_filename=safe_name,
        extension=ext,
        content_type=normalized_mime,
        size_bytes=len(data),
        sha256=digest,
    )
