"""Regression tests for rate-limit coverage, client env var hygiene, and secret redaction."""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.security.rate_limit import DEFAULT_ROUTE_RULES, route_bucket_for_path
from app.services import ai_providers, developer

REPO_ROOT = Path(__file__).resolve().parents[2]
APPROVED_PUBLIC_ENV_VARS = frozenset({
    "NEXT_PUBLIC_API_URL",
    "NEXT_PUBLIC_DEPLOYMENT_ENV",
    "NEXT_PUBLIC_SEARCH_INDEXING",
    "NEXT_PUBLIC_SENTRY_DSN",
    "NEXT_PUBLIC_SITE_URL",
    "NEXT_PUBLIC_TURNSTILE_SITE_KEY",
    "NEXT_PUBLIC_WHATSAPP_NUMBER",
    "EXPO_PUBLIC_API_ORIGIN",
})
FORBIDDEN_PUBLIC_SUBSTRINGS = (
    "SECRET",
    "PRIVATE",
    "SERVICE_ROLE",
    "API_KEY",
    "PASSWORD",
    "WEBHOOK_SECRET",
    "ACCESS_TOKEN",
    "MASTER_KEY",
)


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    sec = getattr(app.state, "security_runtime", None)
    if sec is not None:
        sec.rate_limiter.reset()
        sec.turnstile.clear_replay_cache()


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("method", "path", "expected_bucket"),
    [
        # Billing: checkout strictly limited; Stripe webhooks stay on default for retries
        ("POST", "/api/v1/billing/checkout", "billing_checkout"),
        ("POST", "/api/v1/billing/webhooks/stripe", "default"),
        # Unauthenticated support assistant & sample order creation
        ("POST", "/api/v1/support/assistant", "support_assistant"),
        ("POST", "/api/v1/samples", "samples"),
        # Uploads / document ingestion (must not fall into broad search/default buckets)
        ("POST", "/api/v1/products/123e4567-e89b-12d3-a456-426614174000/media", "upload"),
        ("POST", "/api/v1/support/requests/123e4567-e89b-12d3-a456-426614174000/attachments", "upload"),
        ("POST", "/api/ask/documents", "upload"),
        ("POST", "/api/ask/drive/import", "upload"),
        ("POST", "/api/ask/documents/123e4567-e89b-12d3-a456-426614174000/reindex", "upload"),
        # Sensitive vault secret creation
        ("POST", "/api/ask/vault", "sensitive"),
        # Outbound LLM / provider test / AI workspace / routing / ASK execution
        ("POST", "/api/v1/ai-providers/openai/test", "ai_job"),
        ("POST", "/api/v1/ai-providers/rfq-draft", "ai_job"),
        ("POST", "/api/v1/ai-workspace/runs", "ai_job"),
        ("POST", "/api/v1/ai-workspace/runs/123e4567-e89b-12d3-a456-426614174000/retry", "ai_job"),
        ("POST", "/api/v1/ai-workspace/runs/123e4567-e89b-12d3-a456-426614174000/cancel", "default"),
        ("POST", "/api/v1/ai-workspace/runs/123e4567-e89b-12d3-a456-426614174000/save-report", "default"),
        ("POST", "/api/v1/ai-routing/preview", "ai_job"),
        ("POST", "/api/v1/ai-routing/comparisons/preview", "ai_job"),
        ("POST", "/api/ask/jobs", "ai_job"),
        ("POST", "/api/ask/jobs/123e4567-e89b-12d3-a456-426614174000/retry", "ai_job"),
        ("POST", "/api/ask/conversations/123e4567-e89b-12d3-a456-426614174000/messages", "ai_job"),
        ("POST", "/api/ask/browser/sessions", "ai_job"),
        ("POST", "/api/ask/browser/sessions/123e4567-e89b-12d3-a456-426614174000/action", "ai_job"),
        ("POST", "/api/ask/monitors/123e4567-e89b-12d3-a456-426614174000/run", "ai_job"),
        ("POST", "/api/ask/providers/tinyfish/test-connection", "ai_job"),
        # Negative / preserve-existing checks
        ("GET", "/api/v1/products", "search"),
        ("PATCH", "/api/ask/conversations/123e4567-e89b-12d3-a456-426614174000", "default"),
    ],
)
def test_route_bucket_mappings_cover_sensitive_and_expensive_routes(
    method: str,
    path: str,
    expected_bucket: str,
) -> None:
    assert route_bucket_for_path(path, method) == expected_bucket
    assert expected_bucket in DEFAULT_ROUTE_RULES


def test_support_assistant_enforces_429_rate_limit(client: TestClient) -> None:
    limit = DEFAULT_ROUTE_RULES["support_assistant"].limit
    for _ in range(limit):
        resp = client.post("/api/v1/support/assistant", json={"question": "How do I post an RFQ?"})
        assert resp.status_code == 200
    blocked = client.post("/api/v1/support/assistant", json={"question": "How do I post an RFQ?"})
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After")
    assert blocked.json()["code"] == "rate_limit_exceeded"


def test_billing_checkout_enforces_429_rate_limit(client: TestClient) -> None:
    limit = DEFAULT_ROUTE_RULES["billing_checkout"].limit
    for _ in range(limit):
        resp = client.post("/api/v1/billing/checkout", json={"plan": "pro"})
        # Pre-auth middleware allows the request to reach route auth (401/403/422), not 429.
        assert resp.status_code != 429
    blocked = client.post("/api/v1/billing/checkout", json={"plan": "pro"})
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After")
    assert blocked.json()["code"] == "rate_limit_exceeded"


def test_client_public_env_vars_match_allowlist_and_contain_no_secrets() -> None:
    pattern = re.compile(r"\b(?:NEXT_PUBLIC|EXPO_PUBLIC|VITE)_[A-Z0-9_]+\b")
    found: set[str] = set()
    scan_dirs = [REPO_ROOT / "frontend" / "src", REPO_ROOT / "mobile"]
    extensions = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json"}
    skip_dirs = {"node_modules", ".next", "dist", "build", ".expo", ".git"}

    for base in scan_dirs:
        if not base.exists():
            continue
        for root, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            for filename in filenames:
                file_path = Path(root) / filename
                if file_path.suffix not in extensions:
                    continue
                text = file_path.read_text(encoding="utf-8", errors="ignore")
                found.update(pattern.findall(text))

    assert found <= APPROVED_PUBLIC_ENV_VARS, f"Unexpected client env vars: {sorted(found - APPROVED_PUBLIC_ENV_VARS)}"
    for name in found:
        assert not any(bad in name for bad in FORBIDDEN_PUBLIC_SUBSTRINGS), f"Secret-like public env var: {name}"


def test_ai_provider_errors_never_leak_api_key_or_body() -> None:
    synthetic_key = "unit" + "_synthetic_key_9f8e7d6c5b4a"
    upstream_body = f'{{"error": "bad key {synthetic_key}"}}'
    fake_resp = httpx.Response(
        status_code=401,
        request=httpx.Request("GET", "https://api.example.invalid/models"),
        text=upstream_body,
    )
    with pytest.raises(ai_providers.ProviderError) as exc_info:
        ai_providers.safe_status(fake_resp)
    assert str(exc_info.value) == "invalid_credentials"
    assert synthetic_key not in str(exc_info.value)

    with patch("app.services.ai_providers.httpx.Client") as mock_client:
        mock_client.return_value.__enter__.return_value.request.side_effect = httpx.ConnectError(
            f"failed sending Authorization Bearer {synthetic_key}"
        )
        with pytest.raises(ai_providers.ProviderError) as net_exc:
            ai_providers.request("GET", "https://api.example.invalid/models", synthetic_key)
    assert str(net_exc.value) == "network_error"
    assert synthetic_key not in str(net_exc.value)


def test_developer_make_secret_hashes_at_rest() -> None:
    org_id = uuid.uuid4()
    prefix, raw, hashed = developer.make_secret(org_id, "sandbox")
    assert raw.startswith(f"agv_sbx_{org_id.hex}_{prefix}_")
    assert raw != hashed
    assert hashed == hashlib.sha256(raw.encode()).hexdigest()
    assert raw not in hashed
