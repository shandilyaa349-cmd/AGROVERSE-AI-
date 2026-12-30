# FINAL API Performance Report (Before vs After Phase 10)

Measured: `2026-12-30T07:51:24.854331+00:00` · 10 warm requests per endpoint on live PostgreSQL `127.0.0.1:5439`

| Endpoint | Phase 9 Baseline | Cold (ms) | **P50 (ms)** | P95 (ms) | P99 (ms) | Speedup |
|---|---:|---:|---:|---:|---:|---:|
| `GET /api/v1/company-intelligence/providers/status` | 1243.5 ms | 684.7 ms | **8.34 ms** | 11.33 ms | 11.33 ms | **149.1×** |
| `GET /api/v1/company-intelligence/stats/overview` | 1217.3 ms | 198.2 ms | **9.38 ms** | 12.05 ms | 12.05 ms | **129.8×** |
| `GET /api/v1/company-intelligence/companies?limit=25` | 1534.2 ms | 55.3 ms | **48.39 ms** | 50.80 ms | 50.80 ms | **31.7×** |
| `GET /api/v1/company-intelligence/companies?has_email=true&limit=25` | 1488.1 ms | 59.9 ms | **56.75 ms** | 61.49 ms | 61.49 ms | **26.2×** |
| `POST /api/v1/company-intelligence/match-supply-demand` | 152.9 ms | 136.1 ms | **137.82 ms** | 192.01 ms | 192.01 ms | **1.1×** |
| `GET /api/v1/company-intelligence/demand?limit=25` | 22.8 ms | 43.5 ms | **32.94 ms** | 123.68 ms | 123.68 ms | **0.7×** |
| `GET /api/v1/company-intelligence/acquisition/channels` | 8.9 ms | 11.4 ms | **9.54 ms** | 40.74 ms | 40.74 ms | **0.9×** |

Optimizations applied: SQL `COUNT(*)` / `GROUP BY` / `LIMIT` / `OFFSET`, SQL JSON non-empty checks, and 30–60s TTL caching on `/providers/status` and `/stats/overview`.

