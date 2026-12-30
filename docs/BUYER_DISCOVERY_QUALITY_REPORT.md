# Phase 3 Buyer Discovery Quality Report

Executed: `2026-12-30T06:03:45.636307+00:00` · Elapsed: `57.93s`

## Benchmark Summary (Real Sourced GLEIF Legal Entities + UN Comtrade Preview)

| Segment | Country | Unique Persisted | Legal Identity Verified | `partially_verified` | `candidate` | UN Comtrade Preview |
|---|---|---:|---:|---:|---:|---|
| UAE banana buyers | `AE` | 17 / 100 | 17 | 17 | 0 | `estimated` (HTTP 200, 3 rows) |
| Netherlands onion buyers | `NL` | 20 / 100 | 14 | 14 | 6 | `estimated` (HTTP 200, 2 rows) |
| UK rice buyers | `GB` | 31 / 100 | 23 | 23 | 8 | `estimated` (HTTP 200, 2 rows) |
| Saudi Arabian fruit distributors | `SA` | 42 / 100 | 42 | 42 | 0 | `estimated` (HTTP 200, 1 rows) |
| Indian agricultural exporters | `IN` | 100 / 100 | 99 | 99 | 1 | `estimated` (HTTP 200, 2 rows) |

- **Total unique real candidates retrieved & persisted:** `210` / `500` target
- **Total with verified legal identity (GLEIF ACTIVE + LEI):** `195`
- **Tier breakdown:** `verified_current_demand=0`, `verified_business_activity=0`, `partially_verified=195`, `candidate=15`

## Honest Data-Quality Limitations
- Keyless global registries (GLEIF) confirm **legal entity identity and LEI**, NOT private customs-manifest buyer/importer volumes or confirmed purchasing emails.
- Zero candidates were fabricated to pad segments below 100.
- `verified_business_activity` and `verified_current_demand` intentionally remain `0` until customs/IEC/APEDA/active-RFQ evidence is attached.
