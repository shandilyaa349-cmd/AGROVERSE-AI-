"""Read-only HTTP cutover verifier for AGROVERSE API and frontend deployments.

Never prints secret values or mutates remote state. Exits 0 only when all checks pass.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass

USER_AGENT = "AGROVERSE-Cutover-Verifier/1.0"


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str


def _fetch(url: str, *, timeout: float = 10.0) -> tuple[int, dict[str, str], str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, headers, resp.read(65536).decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as exc:
        headers = {k.lower(): v for k, v in exc.headers.items()}
        body = exc.read(16384).decode("utf-8", errors="ignore") if exc.fp else ""
        return exc.code, headers, body


def verify_api(base_url: str, *, fetcher=_fetch) -> list[CheckResult]:
    base = base_url.rstrip("/")
    results: list[CheckResult] = []

    status, _, body = fetcher(f"{base}/health")
    try:
        data = json.loads(body) if body else {}
    except json.JSONDecodeError:
        data = {}
    env = str(data.get("environment", "")).lower()
    results.append(
        CheckResult(
            name="health_production_env",
            passed=(status == 200 and env == "production"),
            detail=f"status={status} environment={env or 'missing'}",
        )
    )

    status, _, body = fetcher(f"{base}/ready")
    try:
        ready_data = json.loads(body) if body else {}
    except json.JSONDecodeError:
        ready_data = {}
    results.append(
        CheckResult(
            name="ready_check",
            passed=(status == 200 and ready_data.get("status") == "ready"),
            detail=f"status={status} body_status={ready_data.get('status', 'missing')}",
        )
    )

    for doc_path in ("/docs", "/openapi.json"):
        status, _, _ = fetcher(f"{base}{doc_path}")
        results.append(
            CheckResult(
                name=f"docs_hidden:{doc_path}",
                passed=(status == 404),
                detail=f"status={status} (expected 404)",
            )
        )

    status, _, body = fetcher(f"{base}/api/v1/status")
    results.append(
        CheckResult(
            name="public_status_endpoint",
            passed=(status == 200),
            detail=f"status={status}",
        )
    )

    status, _, _ = fetcher(f"{base}/api/v1/verifications/connectors/status")
    results.append(
        CheckResult(
            name="current_build_route_present",
            passed=(status != 404 and status < 500),
            detail=f"status={status} (expected non-404, <500)",
        )
    )
    return results


def verify_frontend(frontend_url: str, *, expect_noindex: bool = False, fetcher=_fetch) -> list[CheckResult]:
    base = frontend_url.rstrip("/")
    status, headers, _ = fetcher(base)
    results = [
        CheckResult(
            name="frontend_reachable",
            passed=(200 <= status < 400),
            detail=f"status={status}",
        )
    ]
    if expect_noindex:
        x_robots = headers.get("x-robots-tag", "")
        results.append(
            CheckResult(
                name="frontend_noindex_header",
                passed=("noindex" in x_robots.lower()),
                detail=f"x-robots-tag={x_robots or 'missing'}",
            )
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify production/cutover HTTP posture (read-only).")
    parser.add_argument("--api-url", required=True, help="Target API base URL (e.g. https://api.example.com)")
    parser.add_argument("--frontend-url", default="", help="Optional frontend base URL")
    parser.add_argument("--expect-noindex", action="store_true", help="Require X-Robots-Tag: noindex on frontend")
    args = parser.parse_args(argv)

    checks = verify_api(args.api_url)
    if args.frontend_url:
        checks.extend(verify_frontend(args.frontend_url, expect_noindex=args.expect_noindex))

    failed = 0
    for c in checks:
        label = "PASS" if c.passed else "FAIL"
        if not c.passed:
            failed += 1
        print(f"[{label}] {c.name}: {c.detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
