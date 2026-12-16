import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_enterprise_workspace import register

from app.api.v1.localization import ConversionRequest, PostalAddress, RegionalPreferences
from app.main import app
from app.services.country_codes import COUNTRY_CODES
from app.services.localization import (
    commodity_terms,
    configured_rate,
    localize_notification,
    validation_message,
)
from app.trade_ai.ask import DeterministicASKPlanner, detect_language_hint


def test_localized_commodities_and_planning():
    for query in ("बासमती चावल", "أرز بسمتي", "riz", "arroz"):
        assert "rice" in commodity_terms(query)
    assert commodity_terms("हल्दी") == ["turmeric"]
    assert detect_language_hint("أرز بسمتي") == "ar"
    assert detect_language_hint("चावल") == "hi"
    plan = DeterministicASKPlanner.parse_goal("अधिक चावल खरीदार खोजें")
    assert plan["commodity"] == "rice"
    assert len(COUNTRY_CODES) == 249


def test_validation_and_notification_templates():
    assert validation_message("ar", "missing", "Field required") == "هذا الحقل مطلوب."
    assert validation_message("xx", "missing", "Field required") == "Field required"
    title, body, translated = localize_notification("RFQ published: Basmati 1006", "Your RFQ is open for review.", "hi")
    assert translated and title.endswith("Basmati 1006") and body != "Your RFQ is open for review."
    assert localize_notification("User title", "Private text", "ar") == ("User title", "Private text", False)
    for data in ({"locale": "xx", "currency": "USD", "time_zone": "UTC"},
                 {"locale": "en", "currency": "XXX", "time_zone": "UTC"},
                 {"locale": "en", "currency": "USD", "time_zone": "../../etc"}):
        with pytest.raises(ValidationError):
            RegionalPreferences(**data)
    with pytest.raises(ValidationError):
        PostalAddress(country="ZZ")
    with pytest.raises(ValidationError):
        ConversionRequest(amount="NaN", base="USD", quote="INR")


def test_verified_rates_only(monkeypatch):
    now = datetime.now(UTC)
    row = {"base": "USD", "quote": "EUR", "rate": "0.9", "source_url": "https://www.ecb.europa.eu/rate",
           "observed_at": now.isoformat()}
    monkeypatch.setenv("AGROVERSE_FX_RATES_JSON", json.dumps([row]))
    assert str(configured_rate("USD", "EUR", now)["rate"]) == "0.9"
    assert configured_rate("EUR", "USD", now) is None
    for invalid in ({"source_url": "https://ecb.europa.eu.evil.example/rate"},
                    {"observed_at": (now - timedelta(days=8)).isoformat()},
                    {"observed_at": (now + timedelta(days=1)).isoformat()}, {"rate": "NaN"}):
        monkeypatch.setenv("AGROVERSE_FX_RATES_JSON", json.dumps([{**row, **invalid}]))
        assert configured_rate("USD", "EUR", now) is None


def test_preferences_and_document_metadata_are_private():
    app.state.security_runtime.rate_limiter.reset()
    with TestClient(app) as client:
        first, _, _ = register(client)
        second, _, _ = register(client)
        root = "/api/v1/regional"
        prefs = {"locale": "ar", "currency": "AED", "time_zone": "Asia/Dubai"}
        assert client.put(root + "/preferences", headers=first, json=prefs).status_code == 200
        assert client.get(root + "/preferences", headers=first).json()["preferences"] == prefs
        assert client.get(root + "/preferences", headers=second).json()["preferences"] is None
        assert client.put(root + "/preferences", headers=first, json={**prefs, "locale": "xx"}).status_code == 422
        address = {"country": "IN", "locality": "Mumbai", "postal_code": "400001"}
        assert client.put(root + "/organization-address", headers=first, json=address).status_code == 200
        assert client.get(root + "/organization-address", headers=second).json()["address"] is None
        upload = client.post("/api/ask/documents", headers=first,
                             files={"file": ("rice.txt", "Indian basmati rice. كمية 100 طن.".encode(), "text/plain")})
        assert upload.status_code == 201, upload.text
        doc_id = upload.json()["id"]
        path = f"/api/ask/documents/{doc_id}/locale"
        data = {"locale": "hi", "title": "बासमती चावल", "language_hint": "ar"}
        assert client.patch(path, headers=first, json=data).status_code == 200
        assert client.patch(path, headers=second, json=data).status_code == 404
        assert client.get(f"/api/ask/documents/{doc_id}/download", headers=second).status_code == 404
