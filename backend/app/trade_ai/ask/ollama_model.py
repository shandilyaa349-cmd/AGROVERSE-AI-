"""Offline GGUF preparation and read-only local Ollama model inspection.

This module never creates, pulls, deletes, or selects a model.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .ollama_client import DEFAULT_OLLAMA_URL

_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_LOCAL_NAME = re.compile(r"[a-z0-9][a-z0-9._-]*(?::[a-z0-9][a-z0-9._-]*)?")


class ModelCheckError(ValueError):
    """A safe, user-facing validation error."""


def validate_local_name(name: str) -> str:
    """Require a named local tag, excluding namespaces and cloud tags."""
    if not _LOCAL_NAME.fullmatch(name) or ':' not in name:
        raise ModelCheckError("Use an explicit local name:tag without a registry or namespace")
    if 'cloud' in name.split(':', 1)[1] or name.endswith('-cloud'):
        raise ModelCheckError("Cloud model tags are not supported")
    return name


def validate_loopback_url(url: str) -> str:
    """Allow only direct HTTP connections to loopback addresses."""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ''
        loopback = host.lower() == 'localhost' or ipaddress.ip_address(host).is_loopback
        port = parsed.port
    except ValueError as exc:
        raise ModelCheckError("Invalid loopback URL") from exc
    if (not loopback or parsed.scheme != 'http' or parsed.username is not None
            or parsed.password is not None or parsed.path not in ('', '/')
            or parsed.query or parsed.fragment or port == 0):
        raise ModelCheckError("Use a plain HTTP loopback URL")
    return url.rstrip('/')


def prepare_gguf(path: Path, expected_sha256: str) -> str:
    """Return a Modelfile for a single, already merged GGUF after checking its hash."""
    if not _SHA256.fullmatch(expected_sha256):
        raise ModelCheckError("Expected a 64-character SHA-256")
    path = path.resolve(strict=True)
    if not path.is_file() or path.suffix.lower() != '.gguf':
        raise ModelCheckError("Expected a single GGUF file")
    if re.search(r"-\d{5}-of-\d{5}\.gguf$", path.name, re.I):
        raise ModelCheckError("Split GGUF files are not supported")
    # Modelfile paths must not introduce additional instructions or quoting.
    source = path.as_posix()
    if source.startswith('//') or any(c in source for c in ('"', '\\', '*', '?', '[', ']')) or not source.isprintable():
        raise ModelCheckError("Path contains unsupported Modelfile characters")
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        header = handle.read(8)
        if len(header) != 8 or header[:4] != b'GGUF' or int.from_bytes(header[4:], 'little') not in (2, 3):
            raise ModelCheckError("Expected a GGUF v2 or v3 header")
        digest.update(header)
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != expected_sha256.lower():
        raise ModelCheckError("GGUF SHA-256 mismatch")
    return f'FROM "{source}"\n'


def inspect_local_model(client: httpx.Client, url: str, name: str, expected_digest: str | None = None) -> dict:
    """Check installed metadata only. A successful result does not prove inference quality."""
    url = validate_loopback_url(url)
    validate_local_name(name)
    if expected_digest is not None and not _SHA256.fullmatch(expected_digest):
        raise ModelCheckError("Expected a 64-character manifest SHA-256")
    response = client.get(f'{url}/api/tags', follow_redirects=False)
    response.raise_for_status()
    data = response.json()
    models = data.get('models') if isinstance(data, dict) else None
    if not isinstance(models, list):
        raise ModelCheckError("Invalid Ollama tags response")
    matches = [m for m in models if isinstance(m, dict) and m.get('name') == name]
    if len(matches) != 1:
        raise ModelCheckError("Requested local tag is missing or ambiguous")
    model = matches[0]
    digest = model.get('digest')
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise ModelCheckError("Missing or invalid Ollama manifest digest")
    if expected_digest and digest.lower() != expected_digest.lower():
        raise ModelCheckError("Ollama manifest digest mismatch")
    response = client.post(f'{url}/api/show', json={'model': name}, follow_redirects=False)
    response.raise_for_status()
    details = response.json()
    if not isinstance(details, dict):
        raise ModelCheckError("Invalid Ollama show response")
    if any(item.get(key) for item in (model, details) for key in ('remote_model', 'remote_host')):
        raise ModelCheckError("Remote-backed models are not supported")
    return {'status': 'installed_metadata_verified', 'model': name, 'manifest_sha256': digest,
            'inference_tested': False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    prepare = commands.add_parser('prepare', help='Print a Modelfile for a merged GGUF')
    prepare.add_argument('--gguf', required=True, type=Path)
    prepare.add_argument('--sha256', required=True)
    health = commands.add_parser('health', help='Inspect local installed metadata without inference')
    health.add_argument('--model', required=True)
    health.add_argument('--url', default=DEFAULT_OLLAMA_URL)
    health.add_argument('--manifest-sha256')
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            sys.stdout.write(prepare_gguf(args.gguf, args.sha256))
        else:
            with httpx.Client(timeout=3.0, trust_env=False, follow_redirects=False) as client:
                result = inspect_local_model(client, args.url, args.model, args.manifest_sha256)
            print(json.dumps(result))
    except ModelCheckError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (ValueError, OSError, httpx.HTTPError) as exc:
        # Avoid printing upstream response bodies or URLs.
        print(f'Model check failed ({type(exc).__name__})', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
