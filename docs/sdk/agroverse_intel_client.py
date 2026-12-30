"""Standalone Python SDK for the AGROVERSE AI Company Intelligence API.

Requires only `httpx`.
"""

from __future__ import annotations

from typing import Any

import httpx


class AgroverseIntelClient:
    """Typed HTTP client for `/api/v1/company-intelligence/*`."""

    def __init__(self, base_url: str, access_token: str, timeout: float = 15.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {access_token}",
        }
        self._timeout = timeout

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.get(f"{self._base_url}{path}", params=params, headers=self._headers)
            resp.raise_for_status()
            return resp.json()

    def _post(self, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(f"{self._base_url}{path}", json=payload or {}, headers=self._headers)
            resp.raise_for_status()
            return resp.json()

    def providers_status(self) -> dict[str, Any]:
        return self._get("/api/v1/company-intelligence/providers/status")

    def stats_overview(self) -> dict[str, Any]:
        return self._get("/api/v1/company-intelligence/stats/overview")

    def list_companies(
        self,
        *,
        q: str | None = None,
        country: str | None = None,
        product: str | None = None,
        role: str = "all",
        has_website: bool | None = None,
        has_email: bool | None = None,
        has_phone: bool | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        params = {
            k: v
            for k, v in {
                "q": q,
                "country": country,
                "product": product,
                "role": role,
                "has_website": has_website,
                "has_email": has_email,
                "has_phone": has_phone,
                "limit": limit,
                "offset": offset,
            }.items()
            if v is not None
        }
        return self._get("/api/v1/company-intelligence/companies", params=params)

    def discover(self, query: str, *, country: str | None = None, limit: int = 10, persist: bool = True) -> dict[str, Any]:
        return self._post(
            "/api/v1/company-intelligence/discover",
            {"query": query, "country": country, "limit": limit, "persist": persist},
        )

    def match_supply_to_buyers(
        self,
        product: str,
        *,
        destination_country: str = "",
        hs_code: str = "",
        quantity_mt: float | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        return self._post(
            "/api/v1/company-intelligence/match-supply-demand",
            {
                "product": product,
                "destination_country": destination_country,
                "hs_code": hs_code,
                "quantity_mt": quantity_mt,
                "limit": limit,
            },
        )

    def list_demand(self, *, product: str | None = None, destination_country: str | None = None, limit: int = 30) -> dict[str, Any]:
        params = {k: v for k, v in {"product": product, "destination_country": destination_country, "limit": limit}.items() if v is not None}
        return self._get("/api/v1/company-intelligence/demand", params=params)

    def refresh_demand(self) -> dict[str, Any]:
        return self._post("/api/v1/company-intelligence/demand/refresh")

    def validate_email(self, email: str, *, check_dns: bool = True) -> dict[str, Any]:
        return self._post("/api/v1/company-intelligence/contacts/validate-email", {"email": email, "check_dns": check_dns})

    def validate_phone(self, phone: str) -> dict[str, Any]:
        return self._post("/api/v1/company-intelligence/contacts/validate-phone", {"phone": phone})

    def save_to_crm(self, company_id: str) -> dict[str, Any]:
        return self._post(f"/api/v1/company-intelligence/companies/{company_id}/save-to-crm")
