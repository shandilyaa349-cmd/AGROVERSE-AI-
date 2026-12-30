# Phase 7 — Overture Maps Places Integration Report

Executed: `2026-12-30T07:10:35.102863+00:00` · Release: **`2026-12-16.0`** · Elapsed: `717.38s`

Uses selective DuckDB `httpfs` bbox pushdown over `s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*` — **no full-world download**.

| Hub | Country | Rows | With Website | With Email | With Phone |
|---|---|---:|---:|---:|---:|
| Dubai / Sharjah Food & Wholesale Hub (pilot) | `AE` | 50 | 36 | 24 | 49 |
| Rotterdam / Westland Agri Produce Hub | `NL` | 120 | 83 | 22 | 110 (76.7s) |
| London / Greater London Food Wholesale | `GB` | 120 | 93 | 11 | 108 (85.2s) |
| Riyadh Food & Fruit Distribution Hub | `SA` | 120 | 71 | 32 | 105 (132.8s) |
| Delhi NCR / Azadpur Agri & Rice Hub | `IN` | 120 | 66 | 56 | 111 (103.5s) |
| Mumbai / APMC Vashi Agri Export Hub | `IN` | 120 | 63 | 51 | 113 (118.1s) |

- **Total Overture records fetched:** `650`
- **License:** `CDLA-Permissive-2.0` (attribution preserved in `intel_evidence`)

