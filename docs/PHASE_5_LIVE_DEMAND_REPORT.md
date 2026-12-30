# Phase 5 — Live Demand Discovery Report

## Architecture Implemented
- **Dedicated Table:** `intel_demand_signals` (migration `k5e6f7a8b9c0`, runtime grants applied on PostgreSQL `127.0.0.1:5439`).
- **Endpoints:**
  - `GET /api/v1/company-intelligence/demand` (filterable by `product` & `destination_country`)
  - `POST /api/v1/company-intelligence/demand/refresh` (ingests real internal open `rfqs` and `public_market_discovery.py` UNGM procurement notices)
- **Strict Separation:** Active purchasing demand (`intel_demand_signals`) is stored and rendered **completely separately** from general registry records (`intel_companies`) and UN Comtrade macro trade flows.

## Honesty Note
- Zero synthetic RFQs or fabricated buying requirements were inserted.
- General country trade statistics (UN Comtrade / World Bank) are never promoted to active buying intent.
