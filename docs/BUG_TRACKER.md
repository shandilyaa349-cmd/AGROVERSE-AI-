# Bug tracker — audit run 2026-12-12

### 2026-12-15 QA checkpoint

Buyer-request form accepted a title alone and silently filled rice, volume, lane and delivery terms while sharing the request. Reproduced on the previous form; fixed in the candidate and covered by the local end-to-end regression. Separately, a clean Playwright workspace lacked its Node/TypeScript declarations; the candidate declares and locks the test-only dependencies.

---

### 2026-12-14 verification

AUD-013: PDF export dropped structured product, registry and contact source links. Reproduced through the authenticated endpoint; fixed and verified with extracted text, link targets and cross-organization access checks. AUD-014: the MCP stdio regression could select system Python; fixed the test fixture path and reran the full backend suite.

---

### 2026-12-13 findings (local changes, not pushed)

| ID | Priority | Finding | Retest |
|---|---|---|---|
| AUD-011 | P1 | ASK treated a public email as opt-in and invented a default rice HS code. The draft form also defaulted opt-in and product. | Reproduced in Chromium; after fix, ASK creates no draft, fields start blank, and confirmed synthetic details produce only one draft request. |
| AUD-012 | P1 | Hosted database acceptance check could pass with incomplete grants or without any readable private fixture. | PostgreSQL 16.16 synthetic checks passed after adding distinct identities, individual grants and positive/negative checks for two private fixture documents. Hosted Neon not tested. |

---

| ID | Priority | Finding | Action/status |
|---|---:|---|---|
| AUD-001 | P1 | Local pg8000 attempted TLS against the documented plaintext loopback cluster | Fixed in `backend/app/core/database.py`; regression tests pass |
| AUD-002 | P1 | Browser E2E clicked before client hydration and submitted `/auth/login?` | Fixed test synchronization and `allowedDevOrigins`; targeted and full E2E pass |
| AUD-003 | P1 | Outreach accepted a source company by global ID without tenant ownership check | Fixed in standard outreach and CRM service; regression tests pass |
| AUD-004 | P1 | Production frontend could silently use `127.0.0.1` when API env was missing | Fixed to fail fast in production builds; build passes with configured local env |
| AUD-005 | P1 | Outreach/state-machine/migration files are untracked in the current checkout | Release blocker; stage intended files together before deployment |
| AUD-006 | P1 | Worker scheduler and separate admin Hyperdrive binding are not verified | Blocked on deployment configuration; no production change made |
| AUD-007 | P1 | Live Neon revision/roles/secrets were not verified | Blocked intentionally; no production database access used |
| AUD-008 | P2 | `/outreach` and `/outreach-crm` overlap | Design consolidation required; no destructive merge made |
| AUD-009 | P2 | Lexical RAG is implemented, but embeddings/vector retrieval are absent | Documented gap; no fabricated semantic capability claimed |
| AUD-010 | P2 | External provider health is configuration-oriented, not live-contract proof | Documented as unverified; no external calls made |
