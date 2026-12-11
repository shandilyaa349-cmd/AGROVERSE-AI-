# Performance and reliability report — 2026-12-12

- Next production build completed successfully; 23 application routes were generated.
- Browser E2E completed 20 tests in approximately 1.3 minutes on one worker.
- API and frontend routes rendered without uncaught page errors in the authenticated workspace check.
- Upload/fetch limits are enforced with streaming regression coverage.
- ASK background execution is durable/lease-based, but end-to-end latency depends on the scheduler interval and worker availability.

No production traffic, load test, external provider latency, or Cloudflare CPU/memory profile was measured. A real load test requires staging isolation and explicit limits.
