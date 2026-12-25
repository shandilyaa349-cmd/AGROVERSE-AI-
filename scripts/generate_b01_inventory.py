"""Refresh the B01 mounted-route inventory without starting external services.

Run from the repository root with backend/.venv/Scripts/python.exe. --check compares
the committed manifests to the current working tree without writing files.
"""

from __future__ import annotations

import argparse
import csv
import inspect
import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "inventory"
os.environ["APP_ENV"] = "test"
sys.path.insert(0, str(ROOT / "backend"))

# These are accountable engineering roles and existing test references. A reference
# identifies the nearest suite; it does not assert every method has a dedicated test.
API_FAMILIES = {
    "account_workspace": ("Backend", "test_account_workspace.py"),
    "admin": ("Backend", "test_backend_security_synthetic.py"),
    "admin_operations": ("Backend", "test_admin_operations.py"),
    "agent_approvals": ("Security", "test_agent_approval_controls.py"),
    "agent_memory": ("AI", "test_agent_memory.py"),
    "agri_data": ("Data", "test_agri_data.py"),
    "ai_providers": ("AI", "test_ai_providers.py"),
    "ai_routing": ("AI", "test_ai_routing.py"),
    "ai_workspace": ("AI", "test_ai_workspace.py"),
    "ask": ("AI", "test_ask_api.py"),
    "auth": ("Security", "test_backend_security_synthetic.py"),
    "billing": ("Backend", "test_billing_workspace.py"),
    "business_intelligence": ("Data", "test_business_intelligence.py"),
    "catalog": ("Backend", "test_catalog_search_regression.py"),
    "developer": ("Backend", "test_developer_portal.py"),
    "document_intelligence": ("Backend", "test_document_intelligence.py"),
    "email": ("Backend", "test_email_delivery.py"),
    "enterprise": ("Backend", "test_enterprise_workspace.py"),
    "health": ("Backend", "test_admin_database_health.py"),
    "integrations": ("Security", "test_integration_mcp_routes.py"),
    "leads": ("Backend", "test_backend_api.py"),
    "localization": ("Frontend", "test_localization.py"),
    "market_workspace": ("Data", "test_market_workspace.py"),
    "messaging": ("Backend", "test_backend_api.py"),
    "orders": ("Backend", "test_trade_workspace.py"),
    "outreach": ("Backend", "test_outreach_email.py"),
    "platform": ("Backend", "test_backend_api.py"),
    "research_reports": ("AI", "test_research_reports.py"),
    "rfqs": ("Backend", "test_backend_api.py"),
    "sourcing": ("Data", "test_sourcing.py"),
    "support": ("Backend", "test_support_workspace.py"),
    "trade_operations": ("Backend", "test_trade_operations.py"),
    "trade_opportunities": ("Data", "test_trade_opportunities.py"),
    "verification": ("Security", "test_backend_security_synthetic.py"),
}
SPECIAL_API = {
    "app.trade_ai.router": ("AI", "test_trade_ai.py"),
    "app.crm_campaigns.router": ("Backend", "test_outreach_crm_slice.py"),
    "app.outreach_crm.research_router": ("AI", "test_outreach_research.py"),
    "app.security.router": ("Security", "test_security_controls.py"),
}
WEB_TESTS = {
    "admin": "11-admin-release.spec.ts",
    "approvals": "09-ask-integrations-security.spec.ts",
    "ask": "08-ask-workspace.spec.ts",
    "auth": "01-auth-and-onboarding.spec.ts",
    "buyers": "02-discovery-search-csv.spec.ts",
    "companies": "12-supplier-journey.spec.ts",
    "document-intelligence": "10-release-acceptance.spec.ts",
    "inquiries": "03-trade-workflow.spec.ts",
    "onboarding": "01-auth-and-onboarding.spec.ts",
    "orders": "03-trade-workflow.spec.ts",
    "products": "02-discovery-search-csv.spec.ts",
    "research-reports": "08-ask-workspace.spec.ts",
    "rfqs": "03-trade-workflow.spec.ts",
    "shortlist": "02-discovery-search-csv.spec.ts",
    "sourcing": "trade-recovery.spec.ts",
    "suppliers": "12-supplier-journey.spec.ts",
    "trade-intelligence": "trade-opportunities.spec.ts",
    "trade-operations": "03-trade-workflow.spec.ts",
    "verification": "04-rbac-verification-privacy.spec.ts",
    "ai-workspace": "ai-workspace.spec.ts",
}


def relative(path: Path) -> str:
    return path.resolve().relative_to(ROOT).as_posix()


def api_rows() -> list[dict[str, str]]:
    from app.main import app

    rows = []
    for mounted in app.routes:
        if not hasattr(mounted, "effective_route_contexts"):
            if not hasattr(mounted, "path") or not hasattr(mounted, "methods"):
                continue
            for method in sorted(mounted.methods or []):
                rows.append({"method": method, "path": mounted.path, "owner_role": "Backend",
                             "source": "backend/app/main.py",
                             "test_reference": "backend/tests/test_backend_api.py",
                             "test_scope": "framework route, development/test only; assertion unverified"})
            continue
        for route in mounted.effective_route_contexts():
            module = route.endpoint.__module__
            if module in SPECIAL_API:
                owner, test = SPECIAL_API[module]
            elif module.startswith("app.api.v1.") or module == "app.api.ask":
                family = module.rsplit(".", 1)[-1]
                if family not in API_FAMILIES:
                    raise ValueError(f"Unmapped API module: {module}")
                owner, test = API_FAMILIES[family]
            else:
                raise ValueError(f"Unmapped API module: {module}")
            source = inspect.getsourcefile(route.endpoint)
            if not source:
                raise ValueError(f"No source for {route.path}: {module}")
            test_path = f"backend/tests/{test}"
            if not (ROOT / test_path).is_file():
                raise ValueError(f"Missing test reference: {test_path}")
            for method in sorted(route.methods or []):
                rows.append({"method": method, "path": route.path, "owner_role": owner,
                             "source": relative(Path(source)), "test_reference": test_path,
                             "test_scope": "module suite; method assertion unverified"})
    keys = [(row["method"], row["path"]) for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate mounted HTTP method/path detected")
    return sorted(rows, key=lambda row: (row["path"], row["method"], row["source"]))


def file_routes(base: Path, mobile: bool = False) -> list[dict[str, str]]:
    rows = []
    for source in sorted(base.rglob("*.tsx")):
        if (source.name != "page.tsx" if not mobile else source.name.startswith("_")):
            continue
        parts = list(source.relative_to(base).parts[:-1] if not mobile else source.relative_to(base).with_suffix("").parts)
        parts = [part for part in parts if not (part.startswith("(") and part.endswith(")"))]
        if parts and parts[-1] == "index":
            parts.pop()
        url = "/" + "/".join(parts)
        if mobile:
            test = "mobile/tests/contracts.test.mjs"
            owner = "Mobile"
            scope = "API contract suite; screen navigation unverified"
        else:
            family = parts[0] if parts else "public"
            test_name = WEB_TESTS.get(family, "13-release-route-audit.spec.ts")
            test = f"tests/e2e/specs/{test_name}"
            owner = "Frontend"
            scope = ("route-audit target; page assertion unverified" if family not in WEB_TESTS
                     else "journey suite; page assertion unverified")
        if not (ROOT / test).is_file():
            raise ValueError(f"Missing test reference: {test}")
        rows.append({"path": url, "owner_role": owner, "source": relative(source),
                     "test_reference": test, "test_scope": scope})
    return sorted(rows, key=lambda row: (row["path"], row["source"]))


def render_csv(rows: list[dict[str, str]]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = {
        "api-endpoints.csv": api_rows(),
        "web-routes.csv": file_routes(ROOT / "frontend" / "src" / "app"),
        "mobile-routes.csv": file_routes(ROOT / "mobile" / "app", mobile=True),
    }
    OUT.mkdir(exist_ok=True)
    stale = []
    for name, rows in files.items():
        content = render_csv(rows)
        target = OUT / name
        if args.check:
            if not target.is_file() or target.read_text(encoding="utf-8") != content:
                stale.append(name)
        else:
            target.write_text(content, encoding="utf-8", newline="")
        print(f"{name}: {len(rows)} rows")
    if stale:
        print("Stale inventories: " + ", ".join(stale))
    return int(bool(stale))


if __name__ == "__main__":
    raise SystemExit(main())
