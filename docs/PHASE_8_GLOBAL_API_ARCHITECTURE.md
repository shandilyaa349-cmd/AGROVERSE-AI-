# Phase 8 — Global B2B API Architecture

- OpenAPI baseline: `456` paths (`docs/openapi.json` + `docs/postman_collection.json`)
- Primary open-data providers: Overture Maps Places (`2026-12-16.0` via DuckDB), GLEIF, SEC EDGAR, Wikidata, UN Comtrade Preview, World Bank, UK Contracts Finder OCDS, EU TED API v3, UNGM.
- Security: SSRF validation (`validate_public_url`), RLS on `intel_research_jobs`, formula-safe CSV/XLSX exports, opt-in CRM drafts only.
