"""Workspace permissions supplement existing trade and platform authorization."""
from uuid import UUID

from fastapi import HTTPException

ROLES = {
    "owner": frozenset({"*"}),
    "admin": frozenset({"workspace.read", "workspace.manage", "team.manage", "roles.manage", "marketplace.read", "rfq.read", "rfq.write", "quote.read", "quote.accept", "quote.submit", "order.read", "order.write", "order.documents.write", "messages.read", "messages.write", "company.manage", "research.read", "research.run", "documents.read", "documents.write", "shares.read", "shares.write", "billing.read", "billing.manage", "integrations.manage", "approvals.request", "approvals.decide", "audit.read"}),
    "procurement_manager": frozenset({"workspace.read", "marketplace.read", "rfq.read", "rfq.write", "quote.read", "quote.accept", "order.read", "order.documents.write", "messages.read", "messages.write", "research.read", "research.run", "documents.read", "shares.read", "shares.write", "approvals.request"}),
    "supplier_manager": frozenset({"workspace.read", "marketplace.read", "rfq.read", "quote.read", "quote.submit", "order.read", "order.write", "order.documents.write", "messages.read", "messages.write", "company.manage", "research.read", "research.run", "documents.read", "documents.write", "shares.read", "shares.write", "approvals.request"}),
    "research_analyst": frozenset({"workspace.read", "marketplace.read", "research.read", "research.run", "documents.read", "documents.write", "shares.read", "shares.write", "approvals.request"}),
    "finance_viewer": frozenset({"workspace.read", "marketplace.read", "rfq.read", "quote.read", "order.read", "billing.read", "shares.read"}),
    "team_member": frozenset({"workspace.read", "marketplace.read", "shares.read"}),
}


def role_for(member):
    role = getattr(member, "workspace_role", None)
    if role:
        return role if role in ROLES else "team_member"
    return "owner" if getattr(member, "is_primary", False) else {
        "buyer": "procurement_manager", "supplier": "supplier_manager"
    }.get(getattr(member, "role", None), "team_member")


def permits(member, permission):
    permissions = ROLES[role_for(member)]
    return "*" in permissions or permission in permissions


def require(member, permission):
    if not permits(member, permission):
        raise HTTPException(403, "Your workspace role does not allow this action.")


def grantable(member, target):
    if target not in ROLES:
        return False
    current = ROLES[role_for(member)]
    return "*" in current or (target != "owner" and ROLES[target] <= current)


def _route_matches(path, pattern):
    parts, expected = path.split("/"), pattern.split("/")
    if len(parts) != len(expected):
        return False
    for part, token in zip(parts, expected):
        if token == "{id}":
            try:
                UUID(part)
            except ValueError:
                return False
        elif token == "{hash}":
            if len(part) != 64 or any(char not in "0123456789abcdef" for char in part):
                return False
        elif part != token:
            return False
    return True


# Explicit ASK routes keep new integration or mutation endpoints from inheriting
# the general research permission. Parameter segments are matched individually.
ASK_ROUTES = {
    "research.read": {
        "GET": ("messages/{id}/feedback", "quality/overview", "conversations",
                "conversations/{id}/messages", "jobs", "jobs/{id}", "jobs/{id}/events",
                "jobs/{id}/results", "jobs/{id}/report.pdf", "browser/sessions/{id}",
                "browser/profiles", "monitors", "monitors/{id}/runs", "datasets",
                "datasets/{id}", "datasets/{id}/export", "providers/status"),
    },
    "research.run": {
        "PUT": ("messages/{id}/feedback",),
        "POST": ("conversations", "conversations/{id}/messages", "jobs", "jobs/{id}/cancel",
                 "jobs/{id}/retry", "browser/sessions", "browser/sessions/{id}/action",
                 "browser/sessions/{id}/stop", "browser/profiles", "companies/{id}/shortlist",
                 "jobs/{id}/requirements/{hash}/shortlist", "monitors", "monitors/{id}/run",
                 "datasets", "datasets/{id}/rows/{id}/approve"),
        "PATCH": ("conversations/{id}", "monitors/{id}"),
        "DELETE": ("conversations/{id}", "browser/profiles/{id}", "monitors/{id}", "datasets/{id}"),
    },
    "documents.read": {"GET": ("documents", "documents/{id}/chunks", "documents/{id}/download")},
    "documents.write": {"POST": ("documents", "documents/{id}/reindex"),
                        "PATCH": ("documents/{id}/locale",), "DELETE": ("documents/{id}",)},
    "integrations.manage": {
        "GET": ("drive/files", "contracts", "support-escalations", "vault"),
        "POST": ("drive/import", "contracts/{id}/confirm-asana",
                 "support-escalations/{id}/confirm-slack", "vault", "providers/tinyfish/test-connection"),
        "PATCH": ("support-escalations/{id}",), "DELETE": ("vault/{id}",),
    },
    "approvals.decide": {"POST": ("datasets/{id}/rows/{id}/review",)},
}


def _ask_permission(path, method):
    method = "GET" if method in {"HEAD", "OPTIONS"} else method
    for permission, methods in ASK_ROUTES.items():
        if any(_route_matches(path, pattern) for pattern in methods.get(method, ())):
            return permission
    return None


def _policy_path(path):
    for prefix in ("/api/v1/", "/api/ask/", "/api/"):
        if path.startswith(prefix):
            path = ("ask/" if prefix == "/api/ask/" else "") + path[len(prefix):]
            break
    return path.strip("/")


def endpoint_permission(path, method):
    path = _policy_path(path)
    read = method in {"GET", "HEAD", "OPTIONS"}
    if path.startswith("business-intelligence"):
        return "workspace.read"  # BI endpoints enforce trade, financial and write permissions.
    if path.startswith("research-reports"):
        return "research.read" if read else "research.run"
    if path.startswith("document-intelligence"):
        return "documents.read" if read else "documents.write"
    if path.startswith("ai-workspace/"):
        return "research.read" if read else "research.run"
    if path.startswith("developer/") or path == "developer":
        return "workspace.manage"  # Management endpoints additionally require owner/admin.
    if path.startswith("auth/") or path in {"account-workspace/profile"}:
        return "workspace.read"
    if path == "workspace/approvals":
        if method in {"GET", "HEAD", "OPTIONS"}:
            return "approvals.decide"
        return "approvals.request" if method == "POST" else None
    if _route_matches(path, "workspace/approvals/{id}/decision"):
        return "approvals.decide" if method == "POST" else None
    if path.startswith("workspace/approvals/"):
        return None
    if path.startswith("workspace/") or path == "workspace":
        return "workspace.read"  # Endpoint dependencies enforce the narrower permissions.
    if path.startswith("regional/"):
        if path == "regional/organization-address" and not read:
            return "workspace.manage"
        return "workspace.read"
    if path.startswith("account-workspace/organization"):
        return "workspace.read" if read else "workspace.manage"
    if path.startswith("account-workspace/onboarding"):
        return "workspace.manage"
    if path.startswith("billing/organizations"):
        return "workspace.read"
    if path == "billing/subscription":
        return "billing.read"
    if path.startswith("billing/"):
        return "billing.read" if read else "billing.manage"
    if path.startswith("integrations"):
        return "integrations.manage"
    if path == "agent-approvals" or path.startswith("agent-approvals/"):
        if (path == "agent-approvals" and read or
            path == "agent-approvals/refresh-outreach" and method == "POST" or
            _route_matches(path, "agent-approvals/{id}/decision") and method == "POST"):
            return "approvals.decide"
        return None
    if path.startswith("agent-memory"):
        return "workspace.read"  # Personal memory endpoints enforce user ownership.
    if path.startswith("market-workspace"):
        return "marketplace.read" if read else "research.run"
    if path.startswith("trade-opportunities"):
        return "research.read" if read else "research.run"
    if path.startswith("sourcing/"):
        return "marketplace.read"  # Personal resources also enforce user and organization ownership.
    if path.startswith("trade-operations/"):
        return "order.read"  # Endpoint dependencies enforce narrower write and document permissions.
    if path.startswith("agri-data/alerts"):
        return "research.read" if read else "research.run"
    if path.startswith("trade-ai/"):
        if path.startswith("trade-ai/research-jobs"):
            return "research.read" if read else "research.run"
        if read and path.startswith(("trade-ai/taxonomy", "trade-ai/sources", "trade-ai/adapters/status",
                                     "trade-ai/observations", "trade-ai/trade-flows", "trade-ai/ai/status")):
            return "marketplace.read"
        if path == "trade-ai/match" and method == "POST":
            return "marketplace.read"
        return None
    if path.startswith("ask/"):
        return _ask_permission(path[len("ask/"):], method)
    if path.startswith("rfq-drafts"):
        return "rfq.read" if read else "rfq.write"
    if path.startswith("rfq-assistance"):
        return "rfq.write"
    if path.startswith("quotes/") and not read:
        if path.endswith(("/revision", "/withdraw")):
            return "quote.submit"
        return "quote.read"  # The status handler checks the specific action.
    if path.startswith("quotes"):
        return "quote.read"
    if path.startswith("rfqs"):
        if not read and "/quotes" in path:
            return "quote.submit"
        return "rfq.read" if read else "rfq.write"
    if path.startswith("orders"):
        if "/documents" in path:
            return "documents.read" if read else "order.documents.write"
        return "order.read" if read else "order.write"
    if path.startswith("leads"):
        return "shares.read" if read else "shares.write"
    if path.startswith("inquiries"):
        return "messages.read" if read else "messages.write"
    if path.startswith(("verifications", "companies/me")):
        return "company.manage"
    if path.startswith(("products", "companies", "verification")):
        return "marketplace.read" if read else "company.manage"
    if path.startswith(("categories", "buyers", "suppliers", "trade-intelligence", "agri-data")) and read:
        return "marketplace.read"
    if path.startswith(("notifications", "support/")):
        return "workspace.read"
    return None


def enforce_endpoint(member, path, method):
    if member.role in {"admin", "moderator"}:
        return  # Platform staff remain subject to their existing platform controls.
    permission = endpoint_permission(path, method)
    if permission is None:
        normalized = _policy_path(path)
        if normalized.startswith(("ask/", "workspace/approvals/", "agent-approvals/")) or normalized in {
            "workspace/approvals", "agent-approvals"
        }:
            raise HTTPException(403, "This endpoint is unavailable to your workspace role.")
        if role_for(member) in {"owner", "admin"}:
            return
        raise HTTPException(403, "This endpoint is unavailable to your workspace role.")
    require(member, permission)
