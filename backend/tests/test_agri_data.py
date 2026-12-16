"""Synthetic, isolated PostgreSQL tests for the agricultural data workspace."""
import os
import secrets
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.main import app
from app.models.agri_data import MarketPrice, PriceAlertEvent, PriceRevision
from app.services.agri_data import (
    PriceInput,
    ask_market_evidence,
    evaluate_price_alerts,
    ingest_faostat_matrix,
    ingest_prices,
    run_data_tick,
)


def register(client, role):
    tag = secrets.token_hex(5)
    response = client.post("/api/v1/auth/register", json={"email": f"{tag}@agri.example",
        "password": "SyntheticPassword#2026", "full_name": "Synthetic Tester", "org_name": f"Synthetic {tag}",
        "org_type": role, "country_code": "IN"})
    assert response.status_code == 201
    data = response.json()
    return {"Authorization": "Bearer " + data["access_token"]}, data


def admin(client):
    response = client.post("/api/v1/auth/login", json={"email": "admin.demo@agroverse.example",
        "password": os.environ["DEMO_SEED_PASSWORD"]})
    assert response.status_code == 200
    data = response.json()
    return {"Authorization": "Bearer " + data["access_token"]}, data


def test_price_import_review_alerts_and_isolation():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        staff, staff_data = admin(client)
        buyer, buyer_data = register(client, "buyer")
        base = "/api/v1/agri-data"
        catalog = client.get(base + "/catalog", params={"q": "basmati-rice"}).json()
        assert catalog["items"][0]["classification_status"] == "review"
        assert client.get(base + "/sources").status_code == 200
        today = date.today()
        record = {"commodity_slug": "basmati-rice", "country": "IN", "market": "Synthetic market",
            "observed_on": str(today), "price": "120", "currency": "INR", "unit": "quintal", "kind": "reported",
            "source_id": "synthetic", "dataset_id": "synthetic-test", "source_url": "https://example.invalid/fixture",
            "license_terms": "Synthetic fixture", "is_demo": True, "export_allowed": True}
        payload = {"records": [record], "private": True, "rights_reviewed": True}
        assert client.post(base + "/admin/imports", headers=buyer, json=payload).status_code == 403
        assert client.post(base + "/admin/imports", headers=staff, json={**payload, "rights_reviewed": False}).status_code == 422
        assert client.post(base + "/admin/imports", headers=staff, json={**payload, "records": [{**record, "is_demo": False}]}).status_code == 422
        assert client.post(base + "/admin/imports", headers=staff, json=payload).status_code == 202
        assert run_data_tick()
        assert client.get(base + "/prices", headers=buyer, params={"demo": True}).json()["total"] == 0
        assert client.get(base + "/prices", headers=staff).json()["total"] == 0
        data = client.get(base + "/prices", headers=staff, params={"demo": True}).json()
        assert data["total"] == 1
        price_id = data["items"][0]["id"]
        assert client.post(base + "/admin/imports", headers=staff, json={**payload, "records": [{**record, "price": "125"}]}).status_code == 202
        assert run_data_tick()
        assert len(client.get(base + "/admin/prices/" + price_id + "/revisions", headers=staff).json()) == 1
        assert "125" in client.get(base + "/prices/export", headers=staff, params={"demo": True}).text
        saved = client.post("/api/v1/market-workspace/entries", headers=staff, json={"kind": "report", "title": "Synthetic evidence",
            "price_commodity": "basmati-rice", "scope": {"commodity": "", "hs": "100630", "origin": "IN", "destination": "AE", "include_demo": True}})
        assert saved.status_code == 201, saved.text
        report_id = saved.json()["id"]
        assert "125" in client.get("/api/v1/market-workspace/entries/" + report_id + "/export?format=csv", headers=staff).text
        assert client.get("/api/v1/market-workspace/entries/" + report_id + "/export?format=csv", headers=buyer).status_code == 404
        assert client.post(base + "/alerts", headers=buyer, json={"commodity_slug": "basmati-rice", "threshold": "10"}).status_code == 201
        assert client.get(base + "/alerts", headers=staff).json()["rules"] == []
        with SessionLocal() as db:
            set_rls_context(db, user_id=buyer_data["user"]["id"], org_id=buyer_data["org"]["id"], role="buyer")
            assert db.query(MarketPrice).count() == 0
            assert db.query(PriceRevision).count() == 0
        with SessionLocal() as db:
            set_rls_context(db, user_id=staff_data["user"]["id"], org_id=staff_data["org"]["id"], role="admin", bypass=True)
            assert ask_market_evidence(db, uuid.UUID(staff_data["org"]["id"]), "Summarize basmati rice prices") == []
            evaluate_price_alerts(db)
            db.rollback()


def test_public_comtrade_adapter_and_ask(monkeypatch):
    app.state.security_runtime.rate_limiter.reset()
    monkeypatch.setattr("app.services.market_workspace.fetch_public_preview", lambda **kw: [{
        "hs_code": kw["hs"], "reporter": kw["origin"], "partner": kw["destination"], "flow": kw["flow"],
        "year": kw["year"], "quantity": 100, "unit": "kg", "value_usd": 250,
        "source_url": "https://comtradeapi.un.org/public/v1/preview/C/A/HS", "license": "Synthetic mock terms"}])
    with TestClient(app) as client:
        staff, data = admin(client)
        base = "/api/v1/agri-data"
        request = {"commodity_slug": "basmati-rice", "reporter": "IN", "partner": "AE", "year": 2024,
                   "flow": "export", "rights_reviewed": True}
        assert client.post(base + "/admin/comtrade", headers=staff, json=request).status_code == 422
        approved = {**request, "broad_code_acknowledged": True, "export_allowed": True}
        assert client.post(base + "/admin/comtrade", headers=staff, json=approved).status_code == 202
        assert run_data_tick()
        rows = client.get(base + "/trade", headers=staff, params={"commodity": "basmati-rice", "origin": "IN", "destination": "AE", "year_from": 2024, "year_to": 2024}).json()["items"]
        assert rows and rows[0]["value_usd"] == 250 and rows[0]["unit"] == "kg"
        assert rows[0]["export_allowed"] is True
        saved = client.post("/api/v1/market-workspace/entries", headers=staff, json={"kind": "report", "title": "Synthetic trade",
            "scope": {"commodity": "", "hs": "100630", "origin": "IN", "destination": "AE"}})
        assert saved.status_code == 201
        export_url = "/api/v1/market-workspace/entries/" + saved.json()["id"] + "/export?format=csv"
        assert "250" in client.get(export_url, headers=staff).text
        assert client.post(base + "/admin/comtrade", headers=staff, json={**approved, "export_allowed": False}).status_code == 202
        assert run_data_tick()
        assert "250" not in client.get(export_url, headers=staff).text
        with SessionLocal() as db:
            set_rls_context(db, user_id=data["user"]["id"], org_id=data["org"]["id"], role="admin")
            assert any(r["type"] == "trade" for r in ask_market_evidence(db, uuid.UUID(data["org"]["id"]), "India UAE basmati rice trade"))


def test_faostat_mapping_and_alert_deduplication():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        staff, data = admin(client)
        base = "/api/v1/agri-data"
        records = [{"Item Code": "27", "Reporter Countries": "India", "Partner Countries": "United Arab Emirates",
            "Year": 2023, "Element": "Export Quantity", "Unit": "tonnes", "Value": 10},
            {"Item Code": "27", "Reporter Countries": "India", "Partner Countries": "United Arab Emirates",
             "Year": 2023, "Element": "Export Value", "Unit": "1000 USD", "Value": 2}]
        config = {"commodity_slug": "milled-rice", "item_code": "27", "is_demo": True}
        with get_admin_session() as db:
            with pytest.raises(ValueError):
                ingest_faostat_matrix(db, config, [{**records[0], "Unit": "USD"}])
            db.rollback()
        assert client.post(base + "/admin/faostat-matrix", headers=staff, json={**config, "records": records,
            "rights_reviewed": True, "mapping_reviewed": True}).status_code == 202
        assert run_data_tick()
        rows = client.get(base + "/trade", headers=staff, params={"commodity": "milled-rice", "demo": True,
            "origin": "IN", "destination": "AE"}).json()["items"]
        row = next(r for r in rows if r["dataset_id"] == "FAOSTAT:TM:demo:27")
        assert row["value_usd"] == 2000 and row["quantity"] == 10 and row["is_demo"]
        assert client.post(base + "/alerts", headers=staff, json={"commodity_slug": "basmati-rice", "threshold": 10}).status_code == 201
        with get_admin_session() as db:
            common = dict(commodity_slug="basmati-rice", country="IN", market="Synthetic alert market", currency="INR",
                unit="quintal", source_id="synthetic", dataset_id="alert-fixture", source_url="https://example.invalid/test",
                license_terms="Synthetic fixture", is_demo=True)
            ingest_prices(db, [PriceInput(**common, observed_on=date.today() - timedelta(days=1), price=100),
                               PriceInput(**common, observed_on=date.today(), price=120)], uuid.UUID(data["org"]["id"]))
            evaluate_price_alerts(db)
            assert db.query(PriceAlertEvent).count() == 0  # Demo observations never trigger alerts.
            # Simulate a reported series only inside this rolled-back test transaction.
            db.query(MarketPrice).filter_by(dataset_id="alert-fixture").update({MarketPrice.is_demo: False})
            evaluate_price_alerts(db)
            db.flush()
            evaluate_price_alerts(db)
            db.flush()
            assert db.query(PriceAlertEvent).count() == 1
            db.rollback()
