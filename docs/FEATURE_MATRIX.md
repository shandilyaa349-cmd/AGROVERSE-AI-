# Feature inventory and verification matrix

| Surface | Main capability | Local status | Evidence |
|---|---|---|---|
| Public/auth | home, register, login, refresh, logout, recovery | LIVE locally | E2E specs 01, 02 |
| Marketplace | categories, products, companies, suppliers, buyers, CSV | LIVE locally | E2E specs 03, 04 |
| Commerce | RFQs, quotes, inquiries, orders, shipment disclaimers | LIVE locally | E2E spec 06 |
| Compliance | verification evidence, privacy export/deletion | LIVE locally | E2E specs 06, 07 |
| ASK | conversation, queued jobs, SSE replay, datasets, monitors | LIVE locally with worker scheduler | E2E spec 08 |
| Trade AI | deterministic matching, research jobs, provider status | LIVE locally with zero-key fallback | E2E spec 05 |
| Outreach | prospects, evidence, campaigns, drafts, approval gate, replies | PARTIAL; two overlapping APIs | backend tests and E2E spec 05 |
| Document RAG | extraction, tenant-scoped chunks, lexical citations | IMPLEMENTED locally | backend ASK/RAG tests |
| MCP | client/server construction and guards | NOT LIVE; flags off | `docs/MCP_TEST_REPORT.md` |
| Ollama | local provider adapter | NOT TESTED; no server probe | `docs/OLLAMA_TEST_REPORT.md` |
| TinyFish | async adapter and poll/cancel flow | DISABLED; mocked tests only | `docs/TINYFISH_TEST_REPORT.md` |
| Sellbird | design/integration notes and outreach slice | PARTIAL; not a live upstream integration | `docs/SELLBIRD_TEST_REPORT.md` |
| Email | local inbox and Resend adapter | LOCAL ONLY; no delivery | `docs/AI_AGENT_TEST_REPORT.md` |
| Reports | CSV/XLSX/JSON and PDF code paths | LOCAL code verified where dependencies present | `docs/PERFORMANCE_REPORT.md` |
| Deployment | Docker, Worker, Pages/Vinext configuration | BLOCKED pending clean release/bindings | `docs/DEPLOYMENT_GUIDE.md` |
