# External Blockers

Updated: 2026-12-12. Resource names only; no secret values are recorded here.

| Priority | External action | Exact resource/configuration needed | Verification after access |
|---|---|---|---|
| P0 | Neon staging branch | Confirm or create isolated branch `agroverse-staging-20261212` (older report mentioned it; current existence/expiry is unverified). Provide separate runtime and admin connection paths; TLS required. Do not use production branch. | Read branch expiry, schema head, TLS, role grants; apply/rollback migrations only on isolated branch; run two-tenant RLS and privilege tests. |
| P0 | Cloudflare Hyperdrive | Create separate staging configs for runtime and admin DB roles; replace placeholder IDs in `backend/wrangler.staging.jsonc`. | Configuration preview; confirm each binding points to isolated staging branch and intended role. |
| P0 | Cloudflare R2 | Enable R2 in Cloudflare dashboard for this account, then create private bucket `agroverse-private-staging`. | Verify private access and Worker binding; no public bucket policy. |
| P0 | Cloudflare Worker | Create/authorize `agroverse-api-staging` and staging secrets by name (including `JWT_SECRET_KEY`, `DATABASE_URL` only if required alongside Hyperdrive, `DATABASE_ADMIN_URL` only if required, `OPENAI_COMPAT_API_KEY`, `RESEND_API_KEY`, `EMAIL_WEBHOOK_SECRET`, `TURNSTILE_SECRET_KEY`, `VAULT_MASTER_KEY`, and other validated configuration). | Clean staging dry run, package-size evidence, then request deployment approval before actual deploy. |
| P0 | Cloudflare frontend | Use Worker `frontend-staging` with Vinext config, `NEXT_PUBLIC_API_URL` targeting the staging API; do not route to production. Existing Pages `.next` project is not the compatible artifact. | Build and compatibility check; request approval before deploy. |
| P1 | Gmail | Authorize the tenant-scoped Gmail OAuth app for an isolated test mailbox; the code's draft route requires review confirmation and the adapter has no send method. | Create and inspect test drafts; verify OAuth scope, tenant isolation and approved reply-fixture ingestion. |
| P1 | Sellbird | Wire the existing `SellbirdMCPAdapter` into the tenant integration workspace; then authorize a staging workspace and MCP discovery/read/draft permissions. Keep campaign activation/autopilot disabled. | Verify live tool schemas and safe drafts using isolated test records only; never send. |
| P1 | TinyFish | Explicit approval for a bounded live staging research call; retain the remaining $2 until deployed ASK pipeline is ready. | Record real provider response/source URLs and balance before/after; no guessed contacts. |
| P1 | Staging embeddings | Configure an authorized reachable 768-dimensional embedding endpoint and the `ASK_EMBEDDING_PROVIDER`, `ASK_EMBEDDING_BASE_URL`, `ASK_EMBEDDING_MODEL`, and (for OpenAI-compatible auth) `ASK_EMBEDDING_API_KEY` bindings. The local Ollama URL is loopback-only, and the declared Workers AI binding is not currently used by the Python embedding adapter. | Make an authorized staging embedding request, index a synthetic tenant-owned document, and verify the vector and cited retrieval without using production data. |
| P1 | Local database service | Start PostgreSQL on local port 5439 or restore Docker Desktop engine. | Rerun PostgreSQL integration/full test suite using isolated fixtures, never production. |

No external deployment, DNS mutation, paid research call, or outbound email is authorized by this document.
