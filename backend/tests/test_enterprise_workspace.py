"""Synthetic workspace acceptance and isolation checks. Use the disposable DB runner."""
import asyncio
import secrets
import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.database import get_admin_session
from app.core.security import create_email_verification_token
from app.main import app
from app.models.compliance import StoredFile
from app.models.integrations import (
    IntegrationCatalog,
    IntegrationGrant,
    IntegrationInstance,
    IntegrationToolRegistry,
)
from app.services.storage import get_storage, save_private_upload_async

BASE = "/api/v1"


def register(client, verify=True):
    tag = secrets.token_hex(6)
    email = f"{tag}@workspace.example"
    response = client.post(BASE + "/auth/register", json={"email": email, "password": "SyntheticWorkspace#2026",
        "full_name": "Synthetic " + tag, "org_name": "Trade " + tag, "org_type": "buyer", "country_code": "IN"})
    assert response.status_code == 201, response.text
    data = response.json()
    if verify:
        verify_email(client, data, email)
    return {"Authorization": "Bearer " + data["access_token"]}, data, email


def verify_email(client, data, email):
    token, _, _ = create_email_verification_token(user_id=uuid.UUID(data["user"]["id"]), email=email)
    assert client.post(BASE + "/auth/verify-email/confirm", json={"token": token}).status_code == 200


def call(client, headers, method, path, body=None):
    return client.request(method, BASE + path, headers={**headers, "Idempotency-Key": str(uuid.uuid4())}, json=body)


def test_enterprise_acceptance_and_isolation():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, org, _ = register(client)
        member, member_data, email = register(client, verify=False)
        outsider, _, _ = register(client)
        assert call(client, owner, "POST", "/billing/subscription/plan", {"plan": "pro_buyer"}).status_code == 200
        invite = call(client, owner, "POST", "/workspace/invitations", {"email": email, "role": "team_member", "trade_role": "buyer"})
        assert invite.status_code == 201, invite.text
        token = invite.json()["token"]
        assert call(client, member, "POST", "/workspace/invitations/accept", {"token": token}).status_code == 403
        verify_email(client, member_data, email)
        accepted = call(client, member, "POST", "/workspace/invitations/accept", {"token": token})
        assert accepted.status_code == 200, accepted.text
        shared = {"Authorization": "Bearer " + accepted.json()["access_token"]}
        assert call(client, member, "POST", "/workspace/invitations/accept", {"token": token}).status_code == 409
        assert call(client, shared, "POST", "/workspace/invitations", {"email": "x@example.com", "role": "owner", "trade_role": "buyer"}).status_code == 403
        assert call(client, shared, "POST", "/rfq-drafts", {"title": "Basmati rice"}).status_code == 403
        team = client.get(BASE + "/workspace/team", headers=owner).json()["items"]
        seat = next(m for m in team if not m["primary"])
        assert call(client, owner, "PATCH", "/workspace/team/" + seat["id"], {"role": "procurement_manager"}).status_code == 200
        assert call(client, owner, "PATCH", "/workspace/team/" + next(m["id"] for m in team if m["primary"]), {"role": "team_member"}).status_code == 403
        assert client.get(BASE + "/workspace/team", headers=outsider).status_code == 200
        assert call(client, outsider, "PATCH", "/workspace/team/" + seat["id"], {"role": "admin"}).status_code == 404

        lead = call(client, shared, "POST", "/leads", {"target_type": "company", "target_id": str(uuid.uuid4())})
        assert lead.status_code == 201, lead.text
        share = call(client, shared, "POST", "/workspace/shares", {"resource_type": "shortlist", "resource_id": lead.json()["id"],
            "title": "Rice supplier", "confirmed": True})
        assert share.status_code == 201, share.text
        share_id = share.json()["id"]
        assert client.get(BASE + "/workspace/shares/" + share_id, headers=owner).status_code == 200
        assert client.get(BASE + "/workspace/shares/" + share_id, headers=outsider).status_code == 404

        rules = call(client, owner, "PUT", "/workspace/settings/approval-rules", {"rfq_publish": True, "quote_accept": True, "billing_plan": True})
        assert rules.status_code == 200, rules.text
        draft = call(client, shared, "POST", "/rfq-drafts", {"title": "Synthetic basmati rice", "category_slug": "rice",
            "hs_code": "100630", "description": "Synthetic long grain basmati rice", "quantity": "100", "unit": "MT",
            "destination_country": "AE", "origin_country_preference": "IN", "incoterm": "FOB",
            "delivery_date": (date.today() + timedelta(days=60)).isoformat()})
        assert draft.status_code == 201, draft.text
        path = "/rfq-drafts/" + draft.json()["id"] + "/publish"
        assert call(client, shared, "POST", path, {"confirmed": True}).status_code == 409
        review = call(client, shared, "POST", "/workspace/approvals", {"action": "rfq_publish", "target": draft.json()["id"]})
        assert review.status_code == 201, review.text
        r = review.json()
        decision = {"decision": "approved", "digest": r["digest"], "confirmed": True}
        assert call(client, shared, "POST", f"/workspace/approvals/{r['id']}/decision", decision).status_code == 403
        assert call(client, outsider, "POST", f"/workspace/approvals/{r['id']}/decision", decision).status_code == 404
        assert call(client, owner, "POST", f"/workspace/approvals/{r['id']}/decision", decision).status_code == 200
        published = call(client, shared, "POST", path, {"confirmed": True})
        assert published.status_code == 200, published.text
        assert call(client, shared, "POST", "/workspace/approvals", {"action": "billing_plan", "target": "free:monthly:INR"}).status_code == 403
        report = client.get(BASE + "/workspace/report", params={"start": "2020-01-01T00:00:00Z", "end": "2020-02-01T00:00:00Z", "format": "csv"}, headers=owner)
        assert report.status_code == 200, report.text
        audit = client.get(BASE + "/workspace/audit", headers=owner)
        assert audit.status_code == 200 and audit.json()["total"] > 0, audit.text
        assert client.get(BASE + "/workspace", headers=outsider).json()["id"] != org["org"]["id"]
        assert call(client, owner, "PATCH", "/workspace/team/" + seat["id"], {"role": "admin"}).status_code == 200
        assert call(client, owner, "POST", "/billing/subscription/cancel").status_code == 409
        cancel_review = call(client, owner, "POST", "/workspace/approvals", {"action": "billing_cancel", "target": "renewal"})
        assert cancel_review.status_code == 201, cancel_review.text
        cr = cancel_review.json()
        assert call(client, owner, "POST", f"/workspace/approvals/{cr['id']}/decision", {
            "decision": "approved", "digest": cr["digest"], "confirmed": True}).status_code == 409
        assert call(client, shared, "POST", f"/workspace/approvals/{cr['id']}/decision", {
            "decision": "approved", "digest": cr["digest"], "confirmed": True}).status_code == 200
        assert call(client, owner, "POST", "/billing/subscription/cancel").status_code == 200
        assert call(client, owner, "PATCH", "/workspace/team/" + seat["id"], {"role": "finance_viewer"}).status_code == 200
        assert client.get(BASE + "/billing/invoices", headers=shared).status_code == 200
        assert call(client, shared, "POST", "/billing/subscription/plan", {"plan": "free"}).status_code == 403


def test_document_sharing_and_invitation_revocation():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, owner_data, _ = register(client)
        member, _, email = register(client)
        call(client, owner, "POST", "/billing/subscription/plan", {"plan": "pro_buyer"})
        invite = call(client, owner, "POST", "/workspace/invitations", {"email": email, "role": "research_analyst", "trade_role": "buyer"}).json()
        assert call(client, owner, "POST", f"/workspace/invitations/{invite['id']}/revoke").status_code == 200
        assert call(client, member, "POST", "/workspace/invitations/accept", {"token": invite["token"]}).status_code == 409
        invite = call(client, owner, "POST", "/workspace/invitations", {"email": email, "role": "research_analyst", "trade_role": "buyer"}).json()
        accepted = call(client, member, "POST", "/workspace/invitations/accept", {"token": invite["token"]})
        shared = {"Authorization": "Bearer " + accepted.json()["access_token"]}
        conversation = client.post("/api/ask/conversations", headers=owner, json={"title": "Private rice research"})
        assert conversation.status_code == 201, conversation.text
        conv_id = conversation.json()["id"]
        assert client.get(f"/api/ask/conversations/{conv_id}/messages", headers=shared).status_code == 404
        assert client.delete(f"/api/ask/conversations/{conv_id}", headers=shared).status_code == 404
        doc = client.post("/api/ask/documents", headers=owner, files={"file": ("rice.txt", b"Synthetic basmati rice shipment specification.", "text/plain")})
        assert doc.status_code == 201, doc.text
        doc_id = doc.json()["id"]
        download = f"/api/ask/documents/{doc_id}/download"
        assert client.get(download, headers=shared).status_code == 404
        s = call(client, owner, "POST", "/workspace/shares", {"resource_type": "document", "resource_id": doc_id,
            "title": "Rice specification", "collection": "Rice", "confirmed": True})
        assert s.status_code == 201, s.text
        assert client.get(download, headers=shared).status_code == 200
        assert call(client, owner, "PUT", "/workspace/settings/ai", {"shared_knowledge_enabled": False}).status_code == 200
        assert client.get(download, headers=shared).status_code == 404
        assert client.get(download, headers=owner).status_code == 200
        org_id = uuid.UUID(owner_data["org"]["id"])
        pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
        stored = asyncio.run(save_private_upload_async(get_storage(), org_id=org_id, purpose="trade_document",
            filename="rice.pdf", content_type="application/pdf", data=pdf))
        with get_admin_session() as db:
            row = StoredFile(organization_id=org_id, uploaded_by_user_id=uuid.UUID(owner_data["user"]["id"]),
                purpose="trade_document", original_filename=stored.safe_filename, content_type=stored.content_type,
                size_bytes=stored.size_bytes, sha256_hex=stored.sha256_hex, storage_key=stored.storage_key,
                quarantine_status="clean", is_private=True)
            db.add(row)
            db.flush()
            file_id = str(row.id)
            db.commit()
        trade_share = call(client, owner, "POST", "/workspace/shares", {"resource_type": "trade_document",
            "resource_id": file_id, "title": "Rice certificate", "confirmed": True})
        assert trade_share.status_code == 201, trade_share.text
        url = BASE + "/workspace/shares/" + trade_share.json()["id"] + "/download"
        assert client.get(url, headers=shared).content == pdf
        assert call(client, shared, "DELETE", "/workspace/shares/" + trade_share.json()["id"]).status_code == 404


def test_integration_scope_can_only_be_narrowed_by_workspace():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        owner, org, _ = register(client)
        outsider, _, _ = register(client)
        org_id = uuid.UUID(org["org"]["id"])
        with get_admin_session() as db:
            catalog = IntegrationCatalog(slug="fixture-" + secrets.token_hex(5), name="Synthetic connector",
                                         publisher="Test", integration_type="mcp_remote")
            db.add(catalog)
            db.flush()
            instance = IntegrationInstance(organization_id=org_id, catalog_id=catalog.id, display_name="Synthetic MCP",
                                           status="connected", is_enabled=True)
            db.add(instance)
            db.flush()
            instance_id = str(instance.id)
            db.add(IntegrationGrant(organization_id=org_id, instance_id=instance.id,
                                   granted_by_user_id=uuid.UUID(org["user"]["id"]), allowed_tools_json=["search"]))
            db.add(IntegrationToolRegistry(organization_id=org_id, instance_id=instance.id,
                namespaced_tool_name="mcp.fixture.search", execution_policy="read_only", is_enabled=True))
            db.commit()
        path = "/workspace/integrations/" + instance_id
        assert client.get(BASE + path + "/tools", headers=outsider).status_code == 404
        assert client.get(BASE + path + "/tools", headers=owner).json()[0]["granted"] is True
        assert call(client, owner, "POST", path + "/tools/revoke", {"tool_name": "mcp.fixture.search"}).status_code == 422
        assert call(client, owner, "POST", path + "/tools/revoke", {
            "tool_name": "mcp.fixture.search", "confirmed": True}).status_code == 200
        tool = client.get(BASE + path + "/tools", headers=owner).json()[0]
        assert tool["granted"] is False and tool["enabled"] is False
