# AGROVERSE AI architecture audit — 2026-12-12

### 2026-12-15 QA checkpoint

Retained the existing marketplace UI and API/storage architecture. The browser supplies explicit buyer-request visibility and commercial fields. Other API clients retain the existing default, so this is not a global privacy-policy migration. See [buyer request coverage](RFQ_AUDIENCE_QA.md).

---

### 2026-12-14 verification

ASK now passes structured evidence from the existing job-and-organization scope to the PDF renderer. The report labels and links product evidence, registry checks and observed contacts separately from the model narrative. No UI redesign, new service, or schema migration was required.

---

### 2026-12-13: ASK → Outreach boundary

ASK lead discovery now links to the existing Trade Intelligence review form rather than writing a draft. No recipient or commodity is transferred in the URL, and all form fields start blank. The operator must enter product, HS code and consent evidence and confirm opt-in. The existing API and separate send approval are unchanged.

---

## System map

```text
Next.js App Router / Vinext frontend
        ↓ authenticated JSON/SSE
FastAPI API (local 8001; intended Worker bridge)
  ├─ PostgreSQL / Neon + RLS
  ├─ marketplace, RFQ, quote, order, verification, privacy
  ├─ ASK conversations, durable research jobs, document RAG
  ├─ trade intelligence and deterministic fallback
  ├─ outreach CRM, evidence, approvals, replies, reports
  ├─ Resend/local email adapters
  ├─ Ollama/OpenAI-compatible/TinyFish/MCP adapters
  └─ local/ S3-compatible evidence storage
```

Frontend routes are catalogued in `docs/FEATURE_MATRIX.md`. Backend routers are mounted in `backend/app/main.py`; the Cloudflare entrypoint is `backend/worker.py`.

## Strong boundaries verified locally

- JWT issuer/audience/expiry/type validation and database-backed membership roles.
- Tenant-scoped queries and PostgreSQL RLS configuration.
- Agriculture-only category and HS-code enforcement.
- Evidence-first outreach with explicit approval, suppression, and verified opt-in checks.
- Durable ASK state transitions and lease-based worker claims.
- Local plaintext PostgreSQL is allowed only for loopback development/test; non-local direct PostgreSQL requires verified TLS.

## Architectural risks

1. The current worktree contains substantial untracked outreach/state-machine/migration work. A clean checkout will not match this audited tree until the intended files are committed together.
2. ASK `worker_cron` jobs require a long-running `ask_worker.py` or equivalent scheduled runtime. The Worker source does not yet prove a deployed scheduler.
3. `/outreach` and `/outreach-crm` are overlapping APIs with different send semantics; the product should select one canonical surface.
4. Production Worker bindings, Neon migration revision, and secret values were not read or changed in this audit.
5. RAG currently uses tenant-scoped lexical retrieval; no embedding/vector index was verified.
