"""Check staging templates locally. --release rejects unresolved deployment placeholders."""

import argparse
import ipaddress
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]


def public_https(value: str) -> bool:
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        return False
    if host == "localhost" or host in {"example.com", "example.org", "example.net"} or host.endswith(
        (".invalid", ".example", ".test", ".localhost", ".example.com", ".example.org", ".example.net")
    ):
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return "." in host


def check(release: bool = False) -> list[str]:
    api = json.loads((ROOT / "backend/wrangler.staging.jsonc").read_text(encoding="utf-8"))
    web = json.loads((ROOT / "frontend/wrangler.staging.jsonc").read_text(encoding="utf-8"))
    errors = []
    for config in (api, web):
        if "staging" not in config.get("name", "") or "production" in config.get("name", ""):
            errors.append("Worker names must be staging-only")
    settings = api["vars"]
    required = {
        "APP_ENV": "staging", "DEBUG": "false", "STAGING_OFFLINE_PROVIDERS": "true",
        "EMAIL_BACKEND": "disabled", "AI_PROVIDER": "deterministic", "AGROVERSE_AI_PROVIDER": "deterministic",
        "AGROVERSE_DISABLE_OLLAMA": "true", "ASK_ALLOW_PAID_PROVIDERS": "false",
        "OUTREACH_DELIVERY_ENABLED": "false", "TURNSTILE_ENFORCE": "true",
        "TURNSTILE_FAIL_CLOSED": "true", "AI_ALLOW_DETERMINISTIC_FALLBACK": "false",
        "STORAGE_BACKEND": "r2", "AGROVERSE_SKIP_DEMO_SEED": "true",
        "ASK_OPTIONAL_INTEGRATIONS_ENABLED": "false", "TINYFISH_ENABLED": "false",
    }
    for key, value in required.items():
        if settings.get(key) != value:
            errors.append(f"Invalid staging control {key}")
    origin = settings.get("FRONTEND_URL", "")
    parsed = urlparse(origin)
    if parsed.scheme != "https" or not parsed.netloc or settings.get("CORS_ORIGINS") != origin:
        errors.append("Frontend origin and CORS must match one explicit HTTPS origin")
    bindings = {item["binding"]: item["id"] for item in api.get("hyperdrive", [])}
    if set(bindings) != {"HYPERDRIVE", "HYPERDRIVE_ADMIN"} or len(set(bindings.values())) != 2:
        errors.append("Distinct runtime and admin Hyperdrive bindings are required")
    if any(not re.fullmatch(r"[0-9a-fA-F]{32}", value) for value in bindings.values()):
        errors.append("Hyperdrive IDs must be 32 hexadecimal characters")
    if not any(item.get("binding") == "PRIVATE_STORAGE" and "staging" in item.get("bucket_name", "")
               for item in api.get("r2_buckets", [])):
        errors.append("Private staging R2 binding is required")
    if not api.get("triggers", {}).get("crons"):
        errors.append("Staging Cron trigger is required")
    if release:
        api_url = os.getenv("NEXT_PUBLIC_API_URL", "")
        api_parsed = urlparse(api_url)
        if (not public_https(origin) or not public_https(api_url) or parsed.path or parsed.query or parsed.fragment
                or api_parsed.path != "/api/v1" or api_parsed.query or api_parsed.fragment):
            errors.append("Replace staging origin and public API URL placeholders")
        if any(int(value, 16) < 256 for value in bindings.values() if re.fullmatch(r"[0-9a-fA-F]{32}", value)):
            errors.append("Replace Hyperdrive placeholder IDs")
        if not os.getenv("NEXT_PUBLIC_TURNSTILE_SITE_KEY", "").strip() or os.getenv(
            "NEXT_PUBLIC_TURNSTILE_SITE_KEY", ""
        ) == "staging-placeholder":
            errors.append("Configure the public staging Turnstile site key")
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", action="store_true")
    args = parser.parse_args()
    problems = check(args.release)
    if problems:
        raise SystemExit("Staging configuration blocked\n" + "\n".join(problems))
    print("Staging configuration checks passed" + (" for release inputs" if args.release else " for templates"))
