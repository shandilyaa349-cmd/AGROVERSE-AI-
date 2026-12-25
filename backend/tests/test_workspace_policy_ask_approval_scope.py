"""Synthetic regression cases for ASK and approval workspace permissions."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services.workspace_policy import endpoint_permission, enforce_endpoint


def member(role):
    return SimpleNamespace(role="buyer", workspace_role=role, is_primary=False)


@pytest.mark.parametrize("path,method", [
    ("/api/ask/drive/files", "GET"),
    ("/api/ask/drive/import", "POST"),
    ("/api/ask/contracts/00000000-0000-4000-8000-000000000001/confirm-asana", "POST"),
    ("/api/ask/support-escalations/00000000-0000-4000-8000-000000000001/confirm-slack", "POST"),
    ("/api/ask/vault", "GET"),
])
def test_integration_routes_require_integration_management(path, method):
    assert endpoint_permission(path, method) == "integrations.manage"
    with pytest.raises(HTTPException) as exc:
        enforce_endpoint(member("research_analyst"), path, method)
    assert exc.value.status_code == 403
    enforce_endpoint(member("admin"), path, method)


def test_ask_document_import_and_mutations_require_document_write():
    procurement = member("procurement_manager")
    enforce_endpoint(procurement, "/api/ask/documents", "GET")
    for path, method in [("/api/ask/documents", "POST"),
                         ("/api/ask/documents/00000000-0000-4000-8000-000000000001/reindex", "POST"),
                         ("/api/ask/documents/00000000-0000-4000-8000-000000000001", "DELETE")]:
        with pytest.raises(HTTPException) as exc:
            enforce_endpoint(procurement, path, method)
        assert exc.value.status_code == 403
        enforce_endpoint(member("research_analyst"), path, method)


@pytest.mark.parametrize("role", ["research_analyst", "admin", "owner"])
@pytest.mark.parametrize("path,method", [
    ("/api/ask/jobs/00000000-0000-4000-8000-000000000001/new-action", "POST"),
    ("/api/ask/jobs/export-all", "GET"),
    ("/api/ask/documents-extra", "POST"),
    ("/api/ask/jobs", "DELETE"),
    ("/api/v1/workspace/approvals/00000000-0000-4000-8000-000000000001/new-action", "POST"),
    ("/api/v1/agent-approvals/00000000-0000-4000-8000-000000000001/new-action", "POST"),
])
def test_unknown_scoped_routes_fail_closed(role, path, method):
    with pytest.raises(HTTPException) as exc:
        enforce_endpoint(member(role), path, method)
    assert exc.value.status_code == 403


def test_approval_requests_and_decisions_are_separate():
    requester = member("research_analyst")
    enforce_endpoint(requester, "/api/v1/workspace/approvals", "POST")
    for path, method in [("/api/v1/workspace/approvals", "GET"),
                         ("/api/v1/workspace/approvals/00000000-0000-4000-8000-000000000001/decision", "POST"),
                         ("/api/v1/agent-approvals/00000000-0000-4000-8000-000000000001/decision", "POST"),
                         ("/api/ask/datasets/00000000-0000-4000-8000-000000000001/rows/00000000-0000-4000-8000-000000000001/review", "POST")]:
        with pytest.raises(HTTPException) as exc:
            enforce_endpoint(requester, path, method)
        assert exc.value.status_code == 403
        enforce_endpoint(member("admin"), path, method)


def test_existing_research_routes_remain_available():
    analyst = member("research_analyst")
    enforce_endpoint(analyst, "/api/ask/jobs", "POST")
    enforce_endpoint(analyst, "/api/ask/jobs/00000000-0000-4000-8000-000000000001/events", "GET")
    enforce_endpoint(analyst, "/api/ask/datasets/00000000-0000-4000-8000-000000000001/rows/00000000-0000-4000-8000-000000000001/approve", "POST")


def test_requirement_shortlist_permission_accepts_only_sha256_ids():
    prefix = "/api/ask/jobs/00000000-0000-4000-8000-000000000001/requirements/"
    valid = prefix + "a" * 64 + "/shortlist"
    assert endpoint_permission(valid, "POST") == "research.run"
    enforce_endpoint(member("research_analyst"), valid, "POST")
    for invalid in ("a" * 63, "g" * 64, "00000000-0000-4000-8000-000000000001"):
        assert endpoint_permission(prefix + invalid + "/shortlist", "POST") is None
