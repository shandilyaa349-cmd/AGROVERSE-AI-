# Integration Matrix

The local [Developer Portal](DEVELOPER_PORTAL.md) provides scoped partner
credentials and a synthetic sandbox. Live read keys remain disabled by default.
External webhook delivery is disabled.

## 2026-12-16 verification scope

The [final integration audit](FINAL_INTEGRATION_AUDIT_2026-12-16.md) separates local and mocked checks from live verification. No live provider or cloud resource was tested.

## 2026-12-16 staging templates

The [staging runbook](STAGING_DEPLOYMENT_RUNBOOK.md) describes the Cloudflare and Neon configuration. Worker bundles are checked locally. Neon, Hyperdrive, private R2, Turnstile and Cron remain unverified live. Paid providers and outbound email are disabled in the staging template.

## 2026-12-15 audit scope

The [current audit](RELEASE_READINESS_AUDIT_2026-12-15.md) distinguishes local, mock and live verification. No cloud resources or production services were accessed in this pass. The dated matrix below includes historical observations.

Updated: 2026-12-12. Status labels reflect only evidence collected in the current implementation pass.

| Integration | Status | Evidence / gap |
|---|---|---|
| GitHub CI | LIVE PASSED | Code commit `ea737647526f45913ad6623ec22981a123445686`, run `48948006044` concluded success with PostgreSQL-backed backend tests, frontend, secret scan, Docker validation, and Playwright E2E. |
| PostgreSQL local | BLOCKED | Connection refused at `127.0.0.1:5439`; Docker Desktop engine unavailable. |
| Neon staging | UNVERIFIED | No current read-only Neon session evidence for expiry, TLS, role grants, schema revision, or rollback. |
| Cloudflare API Worker | BLOCKED | `agroverse-api-staging` not present (404). Local staging dry run packages 36,069.11 KiB uncompressed / 9,064.63 KiB gzip; below documented 64 MiB platform limit. |
| Cloudflare Hyperdrive | BLOCKED | Staging config contains placeholder IDs; distinct runtime/admin resources not provisioned. |
| Cloudflare R2 | BLOCKED | Account reports R2 must be enabled in dashboard (403 code 10042); bucket absent/unavailable. |
| Cloudflare Workers AI binding | CONFIGURED LOCALLY / UNVERIFIED LIVE | Binding is declared in staging Worker config; Worker does not exist yet. The current Python `embed_texts` adapter does not call this binding. |
| Cloudflare Cron | CONFIGURED LOCALLY / UNVERIFIED LIVE | Five-minute trigger declared; no deployed Worker to invoke it. |
| Frontend Vinext | LOCAL PASSED | Compatibility check 92% (10 supported, 2 partial); staging build emitted 23 routes. No Worker deployment. |
| Cloudflare Pages `frontend-staging` | BLOCKED | Project exists with `.next` artifact settings; incompatible with this repository's Vinext Worker output. |
| Ollama | LOCAL PASSED | Local qwen3:4b generation/tool-call-shaped response and nomic-embed-text embedding succeeded. Remote Ollama is not configured/tested. |
| Groq-compatible inference | UNVERIFIED | Provider settings exist; no authorized staging inference request was made. |
| TinyFish | BLOCKED | Preserve remaining credit; deployed end-to-end ASK pipeline is unavailable and no paid/live research call was made. |
| Resend webhook | LOCAL PASSED | Svix signature verification and bounded-body regressions pass locally. Staging secret and provider webhook are unverified. |
| Gmail | LOCAL PASSED (draft/OAuth contracts), LIVE UNVERIFIED | Tenant-scoped OAuth token refresh uses encrypted Vault rows; `GmailDraftAdapter` can create drafts and has no send method; outreach route requires review confirmation. Focused Gmail/outreach tests: 23 passed. No authorized mailbox/OAuth live probe was made and no email sent. |
| Sellbird MCP | LOCAL PASSED (API/UI contract), LIVE BLOCKED | Tenant-scoped discovery/grant/invoke routes use encrypted per-instance credentials, pin validated IPs while preserving the original URL for TLS hostname verification, fail closed on empty network allowlists, persist and validate full JSON schemas, and enforce organization grants. Tool calls require explicit per-call admin confirmation and record actor plus argument digest. Endpoint/schema changes revoke grants; remote read-only hints are untrusted. Tools default blocked. The server rejects metadata, argument keys, operation values, and activation states indicating outbound delivery or campaign activation, including snake_case and camelCase forms and numeric truth flags, regardless of the locally selected capability; this metadata-based guard cannot prove a remote server's undisclosed implementation is harmless. The UI shows schemas and confirms exact arguments. Forty-two adapter/route tests pass, including TLS hostname/SNI, schema drift, prohibited action metadata/arguments, approval policy, and schema validation. No live Sellbird workspace or tools were verified; campaigns remain inactive and no tool was executed. |
| Semantic RAG / persistent memory | LOCAL PASSED (implementation/contract), LIVE UNVERIFIED | Real embeddings are supported through Ollama/OpenAI-compatible adapters; upload persists `vector(768)` and ASK retrieves explicit document IDs after organization filtering, then combines lexical and cosine ranking in application code. `AgentMemory` CRUD and ASK context retrieval scope by organization/user. Ten focused tests passed. Staging config currently leaves `ASK_EMBEDDING_PROVIDER` disabled and provides no remote 768-dimensional embedding endpoint. Live pgvector migration, persistence across service restart, and PostgreSQL RLS remain unverified. |
