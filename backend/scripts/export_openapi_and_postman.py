"""Export live FastAPI OpenAPI JSON and a matching Postman v2.1 collection.

Run from repo root:
    backend/.venv/Scripts/python.exe backend/scripts/export_openapi_and_postman.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

OUT_OPENAPI = REPO_ROOT / "docs" / "openapi.json"
OUT_POSTMAN = REPO_ROOT / "docs" / "postman_collection.json"


def _openapi_to_postman(spec: dict[str, Any]) -> dict[str, Any]:
    folders: dict[str, list[dict[str, Any]]] = {}
    for path, methods in sorted((spec.get("paths") or {}).items()):
        for method, op in methods.items():
            if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                continue
            tags = op.get("tags") or ["default"]
            tag = str(tags[0])
            req_url_raw = "{{baseUrl}}" + path
            item: dict[str, Any] = {
                "name": op.get("summary") or f"{method.upper()} {path}",
                "request": {
                    "method": method.upper(),
                    "header": [
                        {"key": "Accept", "value": "application/json"},
                        {"key": "Authorization", "value": "Bearer {{accessToken}}"},
                    ],
                    "url": {
                        "raw": req_url_raw,
                        "host": ["{{baseUrl}}"],
                        "path": [p for p in path.split("/") if p],
                    },
                },
            }
            if method.lower() in {"post", "put", "patch"}:
                item["request"]["header"].append({"key": "Content-Type", "value": "application/json"})
                item["request"]["body"] = {"mode": "raw", "raw": "{}"}
            folders.setdefault(tag, []).append(item)

    return {
        "info": {
            "name": f"{spec.get('info', {}).get('title', 'AGROVERSE AI')} API",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
            "description": spec.get("info", {}).get("description", ""),
        },
        "variable": [
            {"key": "baseUrl", "value": "http://127.0.0.1:8001"},
            {"key": "accessToken", "value": ""},
        ],
        "item": [
            {"name": tag, "item": items}
            for tag, items in sorted(folders.items())
        ],
    }


def main() -> None:
    from app.main import app

    spec = app.openapi()
    OUT_OPENAPI.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    postman = _openapi_to_postman(spec)
    OUT_POSTMAN.write_text(json.dumps(postman, indent=2), encoding="utf-8")
    print(f"Exported {OUT_OPENAPI} ({len(spec.get('paths', {}))} paths) and {OUT_POSTMAN}")


if __name__ == "__main__":
    main()
