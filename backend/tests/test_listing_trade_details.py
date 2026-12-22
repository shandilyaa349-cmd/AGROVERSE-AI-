"""Validation of supplier-declared listing fields."""
import os
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.v1.catalog import _validate_trade_details
from app.schemas.catalog import ProductCreate, ProductUpdate


def test_trade_details_preserve_zero_and_unknown():
    listing = ProductCreate(title="Synthetic rice", category_slug="rice", hs_code="100630",
                            moq=1, available_quantity="12.500", gst_rate_percent=0,
                            incoterm="FOB", incoterms_edition="2020", named_place="Mumbai",
                            lead_time_days=0, payment_terms="By agreement")
    assert listing.available_quantity == Decimal("12.500")
    assert listing.gst_rate_percent == 0
    assert listing.lead_time_days == 0
    assert ProductUpdate().model_dump(exclude_unset=True) == {}
    assert ProductUpdate(available_quantity=None).model_dump(exclude_unset=True) == {"available_quantity": None}


@pytest.mark.parametrize("values", [
    {"available_quantity": -1}, {"gst_rate_percent": 101}, {"lead_time_days": -1},
    {"incoterm": "INVALID"}, {"incoterms_edition": "2000"},
])
def test_invalid_trade_details(values):
    with pytest.raises(ValidationError):
        ProductUpdate(**values)


def test_dpu_requires_2020_edition():
    with pytest.raises(HTTPException) as error:
        _validate_trade_details("DPU", "2010")
    assert error.value.status_code == 422
    _validate_trade_details("DPU", "2020")


@pytest.mark.skipif(os.environ.get("RUN_LISTING_DB_TESTS") != "1",
                    reason="Requires an explicitly isolated test database")
def test_listing_trade_details_round_trip():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        def register(kind):
            response = client.post("/api/v1/auth/register", json={
                "email": f"listing-{uuid4().hex}@agrotest.example",
                "password": "SyntheticPassword#2026", "full_name": "Synthetic Test",
                "org_name": f"Synthetic {uuid4().hex}", "org_type": kind, "country_code": "IN",
            })
            assert response.status_code == 201
            return {"Authorization": "Bearer " + response.json()["access_token"]}

        owner, other = register("supplier"), register("supplier")
        payload = {"title": "Synthetic Basmati Rice", "category_slug": "rice", "hs_code": "100630",
                   "origin_country": "IN", "moq": 1, "unit": "mt", "available_quantity": "12.500",
                   "gst_rate_percent": 0, "incoterm": "FOB", "incoterms_edition": "2020",
                   "named_place": "Mumbai", "lead_time_days": 5, "payment_terms": "By agreement"}
        response = client.post("/api/v1/products", headers=owner, json=payload)
        assert response.status_code == 201
        listing = response.json()
        assert Decimal(str(listing["available_quantity"])) == Decimal("12.5")
        assert Decimal(str(listing["gst_rate_percent"])) == 0
        assert listing["named_place"] == "Mumbai"
        path = "/api/v1/products/" + listing["id"]
        for params in (
            {"q": "chickpea", "category": "pulses"},
            {"q": "Basmati", "category": "rice"},
            {"q": "Basmati", "certification": "GLOBALG.A.P."},
        ):
            assert client.get("/api/v1/products", headers=owner, params=params).status_code == 200
        assert client.patch(path, headers=other, json={"available_quantity": 99}).status_code in (403, 404)
        updated = client.patch(path, headers=owner, json={"available_quantity": 7})
        assert updated.status_code == 200
        assert Decimal(str(updated.json()["available_quantity"])) == 7
        assert client.patch(path, headers=owner, json={"gst_rate_percent": 101}).status_code == 422
        assert client.patch(path, headers=owner, json={"incoterm": "DPU", "incoterms_edition": "2010"}).status_code == 422
