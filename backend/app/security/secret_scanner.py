"""Static secret scanner for source trees, git diffs, and built frontend bundles."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_EXCLUDE_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".local-pgdata",
        ".venv-workers",
        ".venv-workers-local",
        ".worker-build",
        ".worker-build2",
        ".worker-build3",
        ".wrangler",
        "python_modules",
        "python_modules_slim",
        ".cloudflare",
    }
)

TEXT_EXTENSIONS = frozenset(
    {
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".json",
        ".yml",
        ".yaml",
        ".env",
        ".example",
        ".ps1",
        ".sh",
        ".md",
        ".txt",
        ".toml",
        ".ini",
        ".html",
        ".css",
    }
)

_PLACEHOLDER_MARKERS = (
    "example",
    "placeholder",
    "changeme",
    "replace-with",
    "replace_me",
    "your_",
    "your-",
    "dummy",
    "fake",
    "test-only",
    "local-dev",
    "redacted",
    "<",
    "***",
)

_SECRET_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_pat", re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b")),
    # Google AI Studio / Gemini API keys use the long-lived AIza prefix.
    ("gemini_api_key", re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b")),
    # Groq API keys use the gsk_ prefix and are deliberately high-entropy.
    ("groq_api_key", re.compile(r"\bgsk_[A-Za-z0-9]{40,}\b")),
    ("resend_api_key", re.compile(r"\bre_[A-Za-z0-9_]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b")),
    (
        "hardcoded_secret_assignment",
        re.compile(
            r"(?i)\b(?:TURNSTILE_SECRET_KEY|JWT_SECRET_KEY|RESEND_API_KEY|OPENAI_API_KEY|"
            r"GEMINI_API_KEY|GROQ_API_KEY|"
            r"COMTRADE_SUBSCRIPTION_KEY|DATABASE_PASSWORD)\s*[:=]\s*['\"]([A-Za-z0-9_\-./+=]{16,})['\"]"
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class SecretFinding:
    """Single potential leaked secret discovered in a file or diff."""

    file_path: str
    line_number: int
    rule_name: str
    redacted_preview: str


def _is_placeholder(matched: str) -> bool:
    lowered = matched.lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


def _redact_preview(line: str, matched: str) -> str:
    prefix = matched[:4] if len(matched) > 6 else "***"
    masked = line.replace(matched, f"{prefix}***[REDACTED]")
    return masked.strip()[:160]


def scan_text_for_secrets(text: str, source_name: str = "<memory>") -> list[SecretFinding]:
    """Scan a text buffer line by line for high-confidence leaked secret patterns."""
    findings: list[SecretFinding] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        for rule_name, pattern in _SECRET_RULES:
            for match in pattern.finditer(line):
                token = match.group(1) if match.lastindex else match.group(0)
                if _is_placeholder(token):
                    continue
                findings.append(
                    SecretFinding(
                        file_path=source_name,
                        line_number=idx,
                        rule_name=rule_name,
                        redacted_preview=_redact_preview(line, token),
                    )
                )
    return findings


def scan_directory_for_secrets(
    root_dir: str | Path,
    *,
    exclude_dirs: frozenset[str] = DEFAULT_EXCLUDE_DIRS,
    max_file_bytes: int = 2 * 1024 * 1024,
) -> list[SecretFinding]:
    """Recursively scan source or build bundle directories for leaked secrets."""
    root = Path(root_dir)
    if not root.exists():
        return []

    findings: list[SecretFinding] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in exclude_dirs]
        for fname in filenames:
            fpath = Path(dirpath) / fname
            ext = fpath.suffix.lower()
            if ext and ext not in TEXT_EXTENSIONS and not fname.startswith(".env"):
                continue
            try:
                if fpath.stat().st_size > max_file_bytes:
                    continue
                content = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            findings.extend(scan_text_for_secrets(content, str(fpath)))
    return findings
