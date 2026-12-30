"""Reproducible FastAPI route & client API inventory script (Phase 1 audit).

Run from repo root:
    backend/.venv/Scripts/python.exe backend/scripts/audit_api_inventory.py
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
API_DIR = REPO_ROOT / "backend" / "app" / "api"
FRONTEND_LIB = REPO_ROOT / "frontend" / "src" / "lib"
MOBILE_LIB = REPO_ROOT / "mobile" / "src" / "lib"
OUT_JSON = REPO_ROOT / "docs" / "api_inventory.json"
OUT_MD = REPO_ROOT / "docs" / "API_INVENTORY_AND_GAP_REPORT.md"

_ROUTE_RE = re.compile(r'@router\.(get|post|put|patch|delete)\s*\(\s*["\']([^"\']*)["\']')
_CLIENT_PATH_RE = re.compile(r'["\'`](/api/[a-zA-Z0-9_/{}-]+)["\'`]')


def scan_backend_routes() -> list[dict[str, Any]]:
    routes: list[dict[str, Any]] = []
    for path in sorted(API_DIR.rglob("*.py")):
        if "__pycache__" in path.parts or path.name == "__init__.py":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        prefix_match = re.search(r'APIRouter\([^)]*prefix\s*=\s*["\']([^"\']*)["\']', text)
        prefix = prefix_match.group(1) if prefix_match else ""
        tag_match = re.search(r'tags\s*=\s*\[\s*["\']([^"\']+)["\']', text)
        tag = tag_match.group(1) if tag_match else path.stem
        rel = str(path.relative_to(REPO_ROOT)).replace("\\", "/")
        for idx, line in enumerate(text.splitlines(), start=1):
            m = _ROUTE_RE.search(line)
            if not m:
                continue
            method, sub_path = m.group(1).upper(), m.group(2)
            full = f"{prefix}{sub_path}" if sub_path else prefix or "/"
            routes.append(
                {
                    "method": method,
                    "path": full,
                    "tag": tag,
                    "file": rel,
                    "line": idx,
                }
            )
    return routes


def scan_client_paths(directory: Path) -> list[str]:
    found: set[str] = set()
    if not directory.exists():
        return []
    for path in sorted(directory.rglob("*")):
        if path.suffix not in {".ts", ".tsx", ".js", ".mjs"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for m in _CLIENT_PATH_RE.finditer(text):
            found.add(m.group(1))
    return sorted(found)


def detect_duplicates(routes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in routes:
        seen[(r["method"], r["path"])].append(r)
    return [
        {"method": k[0], "path": k[1], "occurrences": v}
        for k, v in sorted(seen.items())
        if len(v) > 1
    ]


def build_gap_matrix(routes: list[dict[str, Any]]) -> list[dict[str, str]]:
    joined = "\n".join(f"{r['file']} {r['path']} {r['tag']}" for r in routes).lower()
    checks = [
        ("GLEIF LEI Lookup", "gleif", "New adapter + /company-intelligence/discover & /verify"),
        ("SEC EDGAR Submissions", "edgar", "New adapter + /company-intelligence/discover & /verify"),
        ("Companies House UK", "companies-house", "New credential-gated adapter"),
        ("OpenCorporates", "opencorporates", "New credential-gated adapter"),
        ("MCA Open Data (India)", "mca", "New adapter via data.gov.in / portal fallback"),
        ("APEDA / DGFT / GSTIN", "apeda", "Existing registry_connectors.py; wrap in unified engine"),
        ("UN Comtrade", "comtrade", "Existing preview in agri_data/market_workspace; unify"),
        ("Company Entity Matching", "entities/match", "New /company-intelligence/entities/match"),
        ("Lead Scoring", "company-intelligence/score", "New deterministic /company-intelligence/score"),
        ("Export Compliance Checklist", "compliance/checklist", "New /company-intelligence/compliance/checklist"),
        ("Public Contact Discovery", "contacts/discover", "New SSRF-guarded JSON-LD/meta extractor"),
        ("Async Research Queue (Ollama)", "research/jobs", "New tenant-isolated /company-intelligence/research/jobs"),
        ("Global RFQ Endpoints", "rfqs", "Existing rfqs.py; add /company-intelligence/rfqs/intelligence"),
    ]
    rows: list[dict[str, str]] = []
    for name, needle, action in checks:
        present = needle in joined
        rows.append(
            {
                "capability": name,
                "status": "present" if present else "gap",
                "action": action,
            }
        )
    return rows


def main() -> None:
    routes = scan_backend_routes()
    frontend_paths = scan_client_paths(FRONTEND_LIB)
    mobile_paths = scan_client_paths(MOBILE_LIB)
    duplicates = detect_duplicates(routes)
    gaps = build_gap_matrix(routes)

    by_file = Counter(r["file"] for r in routes)
    payload = {
        "total_routes": len(routes),
        "router_files": len(by_file),
        "frontend_api_refs": len(frontend_paths),
        "mobile_api_refs": len(mobile_paths),
        "duplicate_count": len(duplicates),
        "routes_by_file": dict(sorted(by_file.items())),
        "gaps": gaps,
        "duplicates": duplicates[:50],
        "frontend_paths": frontend_paths,
        "mobile_paths": mobile_paths,
        "routes": routes,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_lines = [
        "# API Inventory & Gap Report",
        "",
        "Generated automatically by `backend/scripts/audit_api_inventory.py`.",
        "",
        "## Summary",
        "",
        f"- **Total backend `@router` endpoints scanned:** {len(routes)}",
        f"- **Router files scanned:** {len(by_file)}",
        f"- **Frontend API path references (`frontend/src/lib`):** {len(frontend_paths)}",
        f"- **Mobile API path references (`mobile/src/lib`):** {len(mobile_paths)}",
        f"- **Potential duplicate `(METHOD, path)` definitions (across different routers/prefixes):** {len(duplicates)}",
        "",
        "## Capability Gap Matrix (Phases 3–4)",
        "",
        "| Capability | Status | Plan Action |",
        "|---|---|---|",
    ]
    for g in gaps:
        md_lines.append(f"| {g['capability']} | `{g['status']}` | {g['action']} |")

    md_lines.extend(["", "## Route Count by Router File", "", "| Router File | Endpoints |", "|---|---|"])
    for fname, count in sorted(by_file.items()):
        md_lines.append(f"| `{fname}` | {count} |")

    if duplicates:
        md_lines.extend(
            [
                "",
                "## Note on Duplicate Relative Paths",
                "",
                "Entries below share the same relative `(METHOD, path)` across routers (usually mounted under different prefixes in `main.py`). Review before modifying existing routers.",
                "",
            ]
        )
        for d in duplicates[:20]:
            files = ", ".join(f"`{o['file']}:{o['line']}`" for o in d["occurrences"])
            md_lines.append(f"- `{d['method']} {d['path']}` → {files}")

    OUT_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_JSON} ({len(routes)} routes) and {OUT_MD}")


if __name__ == "__main__":
    main()
