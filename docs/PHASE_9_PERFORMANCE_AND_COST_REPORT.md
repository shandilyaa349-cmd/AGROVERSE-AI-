# Phase 9 — Performance, Latency & Cost Report

| Endpoint | HTTP | Latency (ms) |
|---|---:|---:|
| `GET /api/v1/company-intelligence/providers/status` | `200` | 1243.53 |
| `GET /api/v1/company-intelligence/stats/overview` | `200` | 1217.3 |
| `GET /api/v1/company-intelligence/companies?limit=25` | `200` | 1534.18 |
| `GET /api/v1/company-intelligence/companies?has_email=true&limit=25` | `200` | 1488.1 |
| `POST /api/v1/company-intelligence/match-supply-demand` | `200` | 152.88 |
| `GET /api/v1/company-intelligence/demand?limit=25` | `200` | 22.79 |
| `GET /api/v1/company-intelligence/acquisition/channels` | `200` | 8.88 |

## Cost Breakdown
- **External data subscription cost:** **`$0/month`** (Overture Maps `CDLA-Permissive-2.0`, GLEIF `CC0`, SEC EDGAR, UK OCDS `OGL v3.0`, EU TED v3, UN Comtrade Preview, World Bank `CC BY 4.0`).
- **Recommended self-hosted staging VPS:** ~$10–25/month (hosting, RAM, disk, bandwidth).

