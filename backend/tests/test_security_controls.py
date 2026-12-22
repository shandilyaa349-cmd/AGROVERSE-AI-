"""Unit tests for backend.app.security controls (rate limits, Turnstile, quotas, logging, sanitization, secret scanner)."""

from __future__ import annotations

import json
import logging
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.security.logging import (  # noqa: E402
    StructuredLogFormatter,
    redact_sensitive_data,
    redact_text,
    reset_log_context,
    set_log_context,
)
from app.security.quotas import (  # noqa: E402
    OwnerAlertEvent,
    QuotaExceededError,
    QuotaPolicy,
    TenantQuotaManager,
)
from app.security.rate_limit import (  # noqa: E402
    ConcurrencyLimiter,
    ConcurrencyLimitExceededError,
    RateLimitExceededError,
    RateLimitRule,
    SlidingWindowRateLimiter,
    route_bucket_for_path,
)
from app.security.sanitization import (  # noqa: E402
    AllowedUploadPolicy,
    UploadValidationError,
    render_safe_csv,
    sanitize_csv_cell,
    sanitize_filename,
    validate_upload,
)
from app.security.secret_scanner import scan_text_for_secrets  # noqa: E402
from app.security.turnstile import TurnstileVerificationError, TurnstileVerifier  # noqa: E402


class FakeClock:
    """Deterministic clock for sliding-window and TTL tests."""

    def __init__(self, initial: float = 1000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# ---------------------------------------------------------------------------
# 1. Rate limiting & concurrency caps
# ---------------------------------------------------------------------------


def test_sliding_window_rate_limiter_enforces_and_recovers() -> None:
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(
        rules={"login": RateLimitRule(name="login", limit=3, window_seconds=60)},
        clock=clock,
    )

    for expected_remaining in (2, 1, 0):
        decision = limiter.enforce("ip:1.2.3.4", "login")
        assert decision.allowed is True
        assert decision.remaining == expected_remaining

    with pytest.raises(RateLimitExceededError) as exc_info:
        limiter.enforce("ip:1.2.3.4", "login")
    assert exc_info.value.decision.retry_after_seconds >= 1

    # Different client key remains independent
    assert limiter.enforce("ip:9.9.9.9", "login").allowed is True

    # Window expiry restores capacity
    clock.advance(61.0)
    assert limiter.enforce("ip:1.2.3.4", "login").allowed is True


def test_concurrency_limiter_caps_and_releases_on_exception() -> None:
    limiter = ConcurrencyLimiter(default_max_concurrent=2)
    limiter.acquire("tenant:t1")
    limiter.acquire("tenant:t1")

    with pytest.raises(ConcurrencyLimitExceededError):
        limiter.acquire("tenant:t1")

    limiter.release("tenant:t1")
    with pytest.raises(RuntimeError):
        with limiter.slot("tenant:t1"):
            assert limiter.active_count("tenant:t1") == 2
            raise RuntimeError("simulated handler failure")

    # Slot must still be released cleanly
    assert limiter.active_count("tenant:t1") == 1
    limiter.release("tenant:t1")
    assert limiter.active_count("tenant:t1") == 0


def test_route_bucket_mapping() -> None:
    assert route_bucket_for_path("/api/v1/auth/register", "POST") == "signup"
    assert route_bucket_for_path("/api/v1/auth/login", "POST") == "login"
    assert route_bucket_for_path("/api/v1/auth/recover", "POST") == "recovery"
    assert route_bucket_for_path("/api/v1/rfqs", "POST") == "rfq"
    assert route_bucket_for_path("/api/v1/trade-ai/match", "POST") == "ai_job"
    assert route_bucket_for_path("/api/v1/outreach/discover", "POST") == "outreach_discover"
    assert route_bucket_for_path("/api/v1/outreach/prospects", "POST") == "default"
    assert route_bucket_for_path("/api/v1/products/export", "GET") == "export"
    assert route_bucket_for_path("/api/v1/products", "GET") == "search"


def test_security_runtime_dev_headroom_and_bearer_client_identity() -> None:
    import uuid
    from types import SimpleNamespace

    from app.core.security import create_access_token
    from app.security.config import SecuritySettings
    from app.security.middleware import SecurityRuntime, client_identity_from_request

    dev_runtime = SecurityRuntime(SecuritySettings(environment="development"))
    test_runtime = SecurityRuntime(SecuritySettings(environment="test"))
    assert dev_runtime.rate_limiter.get_rule("default").limit == test_runtime.rate_limiter.get_rule("default").limit * 5

    uid = uuid.uuid4()
    oid = uuid.uuid4()
    token, _, _ = create_access_token(user_id=uid, org_id=oid, role="buyer")
    req_with_jwt = SimpleNamespace(
        state=SimpleNamespace(),
        headers={"authorization": f"Bearer {token}"},
        client=SimpleNamespace(host="127.0.0.1"),
    )
    assert client_identity_from_request(req_with_jwt) == f"user:{uid}"

    req_bad_jwt = SimpleNamespace(
        state=SimpleNamespace(),
        headers={"authorization": "Bearer invalid.jwt.value"},
        client=SimpleNamespace(host="127.0.0.1"),
    )
    assert client_identity_from_request(req_bad_jwt) == "ip:127.0.0.1"


# ---------------------------------------------------------------------------
# 2. Cloudflare Turnstile challenge validation, replay, and outage behavior
# ---------------------------------------------------------------------------


def test_turnstile_missing_invalid_replay_and_outage() -> None:
    clock = FakeClock()
    verifier = TurnstileVerifier(mode="local_test", fail_closed=True, replay_ttl_seconds=300, clock=clock)

    # Missing challenge
    missing = verifier.verify("")
    assert missing.success is False
    assert missing.reason == "missing_token"

    # Invalid challenge
    invalid = verifier.verify("invalid-challenge-token-001")
    assert invalid.success is False
    assert invalid.reason == "invalid_challenge"

    # Valid challenge succeeds once, then replay is rejected
    ok = verifier.require("valid-turnstile-token-abc123")
    assert ok.success is True
    assert ok.reason == "verified"

    with pytest.raises(TurnstileVerificationError) as replay_err:
        verifier.require("valid-turnstile-token-abc123")
    assert replay_err.value.status_code == 403
    assert replay_err.value.result.reason == "replayed_challenge"

    # Outage fails closed with 503 when fail_closed=True
    with pytest.raises(TurnstileVerificationError) as outage_err:
        verifier.require("outage-simulated-token")
    assert outage_err.value.status_code == 503
    assert outage_err.value.result.reason == "verifier_outage"

    # After TTL expires, replay cache evicts old token
    clock.advance(301.0)
    assert verifier.verify("valid-turnstile-token-abc123").success is True


def test_turnstile_live_mode_handles_network_outage() -> None:
    def failing_post(_url: str, _data: dict[str, str], _timeout: float) -> dict[str, object]:
        raise TimeoutError("timed out")

    strict = TurnstileVerifier(
        mode="live",
        secret_key="test-secret-key-value",
        fail_closed=True,
        http_post=failing_post,
    )
    res_closed = strict.verify("live-token-0001")
    assert res_closed.success is False
    assert res_closed.reason == "verifier_outage"

    lenient = TurnstileVerifier(
        mode="live",
        secret_key="test-secret-key-value",
        fail_closed=False,
        http_post=failing_post,
    )
    res_open = lenient.verify("live-token-0002")
    assert res_open.success is True
    assert res_open.degraded is True


# ---------------------------------------------------------------------------
# 3. Per-tenant quotas, hard enforcement, owner alert simulation, rollover
# ---------------------------------------------------------------------------


def test_tenant_quota_hard_cap_owner_alerts_and_daily_rollover() -> None:
    current_day = [date(2026, 12, 8)]
    captured_alerts: list[OwnerAlertEvent] = []

    manager = TenantQuotaManager(
        default_policy=QuotaPolicy(
            daily_ai_tokens=100,
            daily_ai_jobs=5,
            storage_bytes=1024,
            alert_threshold_ratio=0.80,
        ),
        date_provider=lambda: current_day[0],
        alert_sink=captured_alerts.append,
    )

    # Below 80% -> no alert
    snap_70 = manager.consume("org-a", "ai_tokens", 70)
    assert snap_70.ai_tokens == 70
    assert len(captured_alerts) == 0

    # Crosses 80% -> warning alert emitted once
    manager.consume("org-a", "ai_tokens", 15)
    assert len(captured_alerts) == 1
    assert captured_alerts[0].severity == "warning"

    # Additional charge still under 100 does not duplicate warning
    manager.consume("org-a", "ai_tokens", 10)
    assert len(captured_alerts) == 1

    # Exceeding hard cap (95 + 10 > 100) raises QuotaExceededError and does NOT charge partial tokens
    with pytest.raises(QuotaExceededError) as exc_info:
        manager.consume("org-a", "ai_tokens", 10)
    assert exc_info.value.used == 95
    assert exc_info.value.cap == 100
    assert len(captured_alerts) == 2
    assert captured_alerts[1].severity == "critical_cap_reached"
    assert manager.get_usage_snapshot("org-a")["usage"]["ai_tokens"] == 95  # type: ignore[index]

    # Storage persists across days, daily AI tokens reset
    manager.consume("org-a", "storage_bytes", 512)
    current_day[0] = current_day[0] + timedelta(days=1)
    next_day = manager.consume("org-a", "ai_tokens", 10)
    assert next_day.ai_tokens == 10
    assert next_day.storage_bytes == 512

    # Release storage on deletion
    assert manager.release_storage("org-a", 256) == 256


# ---------------------------------------------------------------------------
# 4. Structured logging & secret/PII redaction
# ---------------------------------------------------------------------------


def test_structured_logging_includes_request_id_and_redacts_secrets_and_pii() -> None:
    formatter = StructuredLogFormatter(redact_pii=True)
    tokens = set_log_context(request_id="req-xyz-123", tenant_id="org-1", user_id="usr-9")
    try:
        record = logging.LogRecord(
            name="agroverse.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Login failed for alice@example.com with Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig1234567890",
            args=(),
            exc_info=None,
        )
        record.extra_fields = {
            "password": "SuperSecretPassword123!",
            "email": "alice@example.com",
            "db_url": "postgresql://agro:topsecret@localhost:5439/agroverse",
        }
        rendered = formatter.format(record)
        parsed = json.loads(rendered)
    finally:
        reset_log_context(tokens)

    assert parsed["request_id"] == "req-xyz-123"
    assert parsed["tenant_id"] == "org-1"
    assert parsed["user_id"] == "usr-9"
    assert "SuperSecretPassword123!" not in rendered
    assert "topsecret" not in rendered
    assert "eyJhbGciOiJIUzI1NiJ9" not in rendered
    assert "alice@example.com" not in rendered
    assert parsed["fields"]["password"] == "[REDACTED]"
    assert "[REDACTED]" in parsed["fields"]["db_url"]
    assert "[REDACTED_JWT]" in parsed["message"]

    sample_resend = "re_" + "1234567890abcdef1234567890"
    nested = redact_sensitive_data({"resend_api_key": sample_resend, "safe": "ok"})
    assert nested == {"resend_api_key": "[REDACTED]", "safe": "ok"}
    assert "re_1234567890" not in redact_text(f"key={sample_resend}")


# ---------------------------------------------------------------------------
# 5. CSV export & upload sanitization
# ---------------------------------------------------------------------------


def test_csv_formula_injection_neutralization() -> None:
    assert sanitize_csv_cell("=CMD('calc')") == "'=CMD('calc')"
    assert sanitize_csv_cell(" +SUM(A1:A2)") == "' +SUM(A1:A2)"
    assert sanitize_csv_cell("-1+1") == "'-1+1"
    assert sanitize_csv_cell("@SUM(1,1)") == "'@SUM(1,1)"
    assert sanitize_csv_cell("Basmati Rice 1121") == "Basmati Rice 1121"

    rendered = render_safe_csv(["Company", "Note"], [["Agro Exports", "=HYPERLINK(\"http://evil\")"]])
    assert "'=HYPERLINK" in rendered


def test_upload_validation_rejects_oversize_disallowed_and_spoofed_files() -> None:
    policy = AllowedUploadPolicy(max_bytes=1024)

    # Valid PDF passes
    validated = validate_upload(
        filename="../../etc/Cert (2026).pdf",
        content_type="application/pdf",
        data=b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n",
        policy=policy,
    )
    assert validated.safe_filename == "Cert_2026.pdf"
    assert validated.extension == ".pdf"

    # Oversize rejected
    with pytest.raises(UploadValidationError) as over_err:
        validate_upload(
            filename="big.pdf",
            content_type="application/pdf",
            data=b"%PDF-1.7\n" + b"A" * 2048,
            policy=policy,
        )
    assert over_err.value.code == "oversize_upload"

    # Disallowed extension rejected
    with pytest.raises(UploadValidationError) as ext_err:
        validate_upload(
            filename="payload.exe",
            content_type="application/octet-stream",
            data=b"MZ\x90\x00",
            policy=policy,
        )
    assert ext_err.value.code == "disallowed_extension"

    # Executable masquerading as PDF rejected
    with pytest.raises(UploadValidationError) as pe_err:
        validate_upload(
            filename="fake.pdf",
            content_type="application/pdf",
            data=b"MZ\x90\x00\x03\x00",
            policy=policy,
        )
    assert pe_err.value.code == "quarantined_payload"

    # Magic mismatch rejected
    with pytest.raises(UploadValidationError) as magic_err:
        validate_upload(
            filename="not_a_png.png",
            content_type="image/png",
            data=b"plain text pretending to be png",
            policy=policy,
        )
    assert magic_err.value.code == "magic_mismatch"

    # Filename traversal stripped cleanly
    assert sanitize_filename("..\\..\\secret\\iec_cert.pdf") == "iec_cert.pdf"


def test_secret_scanner_detects_real_patterns_and_ignores_placeholders() -> None:
    clean_text = (
        'OPENAI_API_KEY="replace-with-your-key"\n'
        'GEMINI_API_KEY="replace-with-your-gemini-key"\n'
        'GROQ_API_KEY="replace-with-your-groq-key"\n'
        'JWT_SECRET_KEY="local-dev-only-changeme"\n'
    )
    assert scan_text_for_secrets(clean_text, ".env.example") == []

    fake_resend = "re_" + "LiveSecretToken9876543210abcdef"
    fake_aws = "AKIA" + "9876543210ZYXWVU"
    fake_gemini = "AIza" + "G" * 35
    fake_groq = "gsk_" + "R" * 48
    leaked = (
        f'RESEND_API_KEY="{fake_resend}"\n'
        f'AWS="{fake_aws}"\n'
        f'GEMINI_API_KEY="{fake_gemini}"\n'
        f'GROQ_API_KEY="{fake_groq}"\n'
    )
    findings = scan_text_for_secrets(leaked, "leaky.env")
    rules = {f.rule_name for f in findings}
    assert "resend_api_key" in rules
    assert "aws_access_key" in rules
    assert "gemini_api_key" in rules
    assert "groq_api_key" in rules
    previews = "\n".join(finding.redacted_preview for finding in findings)
    assert fake_gemini not in previews
    assert fake_groq not in previews


def test_repo_and_frontend_bundle_have_no_leaked_secrets() -> None:
    from app.security.secret_scanner import DEFAULT_EXCLUDE_DIRS, scan_directory_for_secrets

    repo_root = BACKEND_ROOT.parent
    frontend = repo_root / "frontend"
    generated = {p.name for p in frontend.iterdir() if p.is_dir() and p.name.startswith((".next", ".vinext"))}
    # Scan application source and active bundles separately. Local databases,
    # model artifacts and old build caches are outside the source tree.
    excludes = DEFAULT_EXCLUDE_DIRS | generated | {"tmp", "artifacts", "storage_data", ".ruff_cache", ".turbo"}
    repo_findings = scan_directory_for_secrets(repo_root, exclude_dirs=excludes)
    assert repo_findings == [], f"Unexpected secrets in repo: {repo_findings}"

    for bundle in (".next/static", ".next/server", ".next/dev/static", ".next/dev/server",
                   ".vinext/server", ".vinext/dev/server"):
        bundle_findings = scan_directory_for_secrets(frontend / bundle)
        assert bundle_findings == [], f"Unexpected secrets in {bundle}: {bundle_findings}"
