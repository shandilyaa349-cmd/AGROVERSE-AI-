# Phase 4 Database Growth & 10k/Day Throughput Benchmark

Executed: `2026-12-30T06:13:27.847801+00:00`

- **Raw records fetched:** `737` in `61.24s`
- **Observed ingest rate:** `12.04` records/sec (rate-limited single worker, `batch_size=50`)
- **Projected time for 10,000 candidates/day:** ~`13.8` min/day (well within 24h capacity, subject to upstream rate limits & terms)
- **PostgreSQL `intel_companies`:** `220` → `860`
- **PostgreSQL `intel_evidence`:** `251` → `934`

