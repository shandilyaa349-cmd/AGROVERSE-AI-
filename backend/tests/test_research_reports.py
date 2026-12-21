"""Synthetic report builder tests. Run against an isolated local database."""
import secrets
from datetime import UTC, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.core.database import get_admin_session
from app.main import app
from app.models import ResearchJob
from app.models.billing import BillingSubscription
from app.models.organization import Membership
from app.services.research_reports import citation_review, csv_report, pdf_report


@pytest.fixture(autouse=True)
def isolate_report_rate_limits():
    limiter = app.state.security_runtime.rate_limiter
    limiter.reset()
    yield
    limiter.reset()


def register(client):
    tag = secrets.token_hex(8)
    r = client.post("/api/v1/auth/register", json={"email": f"reports_{tag}@agrotest.example",
        "password": "SyntheticTest#2026", "full_name": "Synthetic Reviewer", "org_name": "Synthetic " + tag,
        "org_type": "buyer", "country_code": "IN"})
    assert r.status_code == 201, r.text
    return r.json()


def headers(user):
    return {"Authorization": "Bearer " + user["access_token"]}


def update_body(report, **overrides):
    return {**{k: report[k] for k in ("title", "commodity", "country", "status", "sections", "version")}, **overrides}


def test_report_versions_exports_and_isolation():
    with TestClient(app) as client:
        owner, outsider = register(client), register(client)
        h, other = headers(owner), headers(outsider)
        base = "/api/v1/research-reports"
        assert client.get(base).status_code == 401
        assert len(client.get(base + "/templates", headers=h).json()) == 8
        created = client.post(base, headers=h, json={"title": "India UAE rice", "template": "market",
            "commodity": "Basmati rice", "country": "UAE"})
        assert created.status_code == 201, created.text
        report = created.json()
        url = base + "/" + report["id"]
        assert client.get(url, headers=other).status_code == 404
        assert client.get(url + "/export", headers=other).status_code == 404
        assert client.get(base + "?commodity=rice&status=draft", headers=h).json()["total"] == 1
        sections = report["sections"]
        sections[0]["body"] = "Synthetic summary. [99]"
        sections[1]["body"] = "| Supplier | MOQ |\n| --- | --- |\n| Example | 10 MT |"
        updated = client.put(url, headers=h, json=update_body(report, sections=sections))
        assert updated.status_code == 200, updated.text
        second = updated.json()
        assert second["version"] == 2 and second["citation_review"][0]["unknown"] == ["99"]
        assert client.put(url, headers=h, json=update_body(report)).status_code == 409
        assert client.put(url, headers=h, json=update_body(second, status="finalized")).status_code == 422
        sections[0]["body"] = "Synthetic summary."
        final = client.put(url, headers=h, json=update_body(second, sections=sections, status="finalized", review_confirmed=True))
        assert final.status_code == 200
        assert client.put(url, headers=h, json=update_body(final.json())).status_code == 409
        pdf = client.get(url + "/export?format=pdf", headers=h)
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        assert len(PdfReader(BytesIO(pdf.content)).pages) >= 1
        csv = client.get(url + "/export?format=csv", headers=h)
        assert csv.status_code == 200 and "10 MT" in csv.text
        assert client.get(url + "/export?format=md", headers=h).status_code == 200
        assert len(client.get(url + "/versions", headers=h).json()) == 3
        restored = client.post(url + "/versions/1/restore", headers=h, json={"version": 3})
        assert restored.status_code == 200 and restored.json()["version"] == 4
        assert restored.json()["status"] == "draft"
        template = client.post(url + "/template", headers=h, json={"name": "Rice review"})
        assert template.status_code == 201
        template_id = template.json()["id"]
        assert client.post(base, headers=h, json={"title": "New rice review", "template": template_id}).status_code == 201
        assert client.post(base, headers=other, json={"title": "Foreign template", "template": template_id}).status_code == 404


def test_report_sharing_is_explicit_and_scoped():
    with TestClient(app) as client:
        owner, member, outsider = register(client), register(client), register(client)
        with get_admin_session() as db:
            subscription = db.get(BillingSubscription, UUID(owner["org"]["id"]))
            if subscription is None:
                subscription = BillingSubscription(organization_id=UUID(owner["org"]["id"]),
                    period_end=datetime.now(UTC) + timedelta(days=30), overrides={})
                db.add(subscription)
            subscription.overrides = {**(subscription.overrides or {}), "seats": 2}
            db.flush()
            db.add(Membership(user_id=UUID(member["user"]["id"]), organization_id=UUID(owner["org"]["id"]),
                              role="buyer", workspace_role="research_analyst", is_primary=False))
            db.commit()
        switched = client.post("/api/v1/billing/organizations/" + owner["org"]["id"] + "/switch", headers=headers(member))
        assert switched.status_code == 200, switched.text
        mh = {"Authorization": "Bearer " + switched.json()["access_token"]}
        base = "/api/v1/research-reports"
        report = client.post(base, headers=headers(owner), json={"title": "Private research"}).json()
        url = base + "/" + report["id"]
        assert client.get(url, headers=mh).status_code == 404
        grant = {"user_id": member["user"]["id"], "role": "viewer", "confirm": True}
        assert client.post(url + "/sharing", headers=headers(owner), json=grant).status_code == 200
        assert client.get(url, headers=mh).json()["role"] == "viewer"
        assert client.put(url, headers=mh, json=update_body(report)).status_code == 403
        assert client.get(url, headers=headers(outsider)).status_code == 404
        assert client.post(url + "/sharing", headers=headers(owner),
            json={**grant, "user_id": outsider["user"]["id"]}).status_code == 404
        assert client.post(url + "/sharing", headers=headers(owner), json={**grant, "role": None}).status_code == 200
        assert client.get(url, headers=mh).status_code == 404
        with get_admin_session() as db:
            job = ResearchJob(organization_id=UUID(owner["org"]["id"]), requested_by_user_id=UUID(owner["user"]["id"]),
                job_type="ask_research", status="completed", provider_used="synthetic",
                query_params={"extra_params": {"trade_shipment_id": "synthetic"}},
                result_summary={"answer_markdown": "Private synthetic shipment summary."})
            db.add(job)
            db.commit()
            job_id = str(job.id)
        private = client.post(base, headers=headers(owner), json={"title": "Private shipment",
            "source": {"kind": "ask", "ids": [job_id]}})
        assert private.status_code == 201
        assert client.post(base + "/" + private.json()["id"] + "/sharing",
                           headers=headers(owner), json=grant).status_code == 409


def test_reference_checks_do_not_claim_semantic_verification():
    result = citation_review([{"id": "a", "body": "Claim [1] [9]", "edited": True}], [{"number": 1}])
    assert result == [{"section_id": "a", "unknown": ["9"], "needs_review": True, "has_references": True,
                       "stale_sources": []}]


def test_import_completed_ask_and_reject_foreign_job():
    with TestClient(app) as client:
        owner, outsider = register(client), register(client)
        with get_admin_session() as db:
            job = ResearchJob(organization_id=UUID(owner["org"]["id"]), requested_by_user_id=UUID(owner["user"]["id"]),
                job_type="ask_research", status="completed", provider_used="ollama:synthetic",
                query_params={"goal": "Synthetic rice research"}, result_summary={
                    "answer_markdown": "Synthetic finding [Evidence](https://example.org/rice).",
                    "citations": [{"title": "Synthetic evidence", "url": "https://example.org/rice",
                                   "retrieved_at": "2026-01-01T00:00:00Z"}]})
            db.add(job)
            db.commit()
            job_id = str(job.id)
        body = {"title": "Rice evidence", "template": "market", "source": {"kind": "ask", "ids": [job_id]}}
        base = "/api/v1/research-reports"
        assert client.post(base, headers=headers(outsider), json=body).status_code == 404
        result = client.post(base, headers=headers(owner), json=body)
        assert result.status_code == 201, result.text
        report = result.json()
        assert report["sources"][0]["title"] == "Synthetic evidence"
        assert "[1]" in report["sections"][3]["body"]
        assert report["citation_review"][3]["has_references"] is True


def test_long_table_exports_and_spreadsheet_safety():
    rows = "\n".join(f"| Supplier {i} | {i} MT |" for i in range(200))
    report = SimpleNamespace(title="Synthetic comparison", created_at=datetime.now(UTC), version=1, status="draft",
        sections=[{"title": "Comparison", "body": "| Supplier | MOQ |\n| --- | --- |\n" + rows},
                  {"title": "Formula safety", "body": "| Name | Value |\n| --- | --- |\n| =1+1 | @SUM(A1) |"}],
        sources=[{"number": 1, "title": "Synthetic source", "url": "https://example.org/rice"}])
    pdf = PdfReader(BytesIO(pdf_report(report)))
    assert len(pdf.pages) > 2
    assert "Supplier 199" in "".join(page.extract_text() for page in pdf.pages)
    csv = csv_report(report)
    assert "'=1+1" in csv and "'@SUM(A1)" in csv
