# External Blockers

## 2026-12-16 final integration gates

The [final integration audit](FINAL_INTEGRATION_AUDIT_2026-12-16.md) lists staging infrastructure, release approvals and live acceptance still required. Both release decisions remain NO-GO.

## Production launch approval

Production remains **NO-GO**. The [launch plan](PRODUCTION_LAUNCH_PLAN.md) lists required business, legal, support and operational approvals. A verified staging environment, private storage, database recovery exercise, monitoring and incident ownership remain necessary. Public indexing requires an approved HTTPS origin and explicit production opt-in. No production resources were changed.

## 2026-12-16 staging preparation

Staging still requires an authorized isolated Neon branch, distinct runtime and admin Hyperdrive configurations, a private R2 bucket, staging Worker origins, Turnstile and independent JWT/vault secrets. GitHub environment reviewers and a separate deployment authorization are required. See the [staging runbook](STAGING_DEPLOYMENT_RUNBOOK.md). No cloud resources were queried or changed in this pass. Earlier account observations below are historical.

## 2026-12-15 audit

No staging or production resources were changed or queried. The [current audit](RELEASE_READINESS_AUDIT_2026-12-15.md) lists the infrastructure and live verification needed before release. Entries below are historical observations from the prior audit.

Updated: 2026-12-12. Resource names only; no secret values are recorded here.

| Priority | External action | Exact resource/configuration needed | Verification after access |
|---|---|---|---|
| P0 | Neon staging branch | Confirm or create isolated branch `agroverse-staging-20261212` (current existence/expiry unverified). Provide separate runtime and admin connection paths; TLS required. Do not use production branch. | Read branch expiry, schema head, TLS, role grants; apply/rollback migrations only on isolated branch; run two-tenant RLS and privilege tests. Local migration `f4b5c6d7e8f9` rollback/re-upgrade passed; Neon still needs its own verification. |
| P1 | MCP and ASK grants migrations | Verify/apply required revisions through `f4b5c6d7e8f9` only after the isolated Neon branch is confirmed. This includes persisted MCP output schemas and runtime ASK document/vector grants. | Upgrade and rollback on isolated branch; confirm `integration_tool_registry.output_schema_json`, ASK table grants, and vector type access. |
| P0 | Cloudflare Hyperdrive | Create separate staging configs for runtime and admin DB roles; replace placeholder IDs in `backend/wrangler.staging.jsonc`. | Configuration preview; confirm each binding points to isolated staging branch and intended role. |
| P0 | Cloudflare R2 | Enable R2 in Cloudflare dashboard for this account, then create private bucket `agroverse-private-staging`. Native Python Worker R2 adapter is implemented; account currently returns 403 code 10042 until enabled. | Verify private access and Worker binding; no public bucket policy. |
| P0 | Cloudflare Worker | Create/authorize `agroverse-api-staging` and staging secrets by name (including `JWT_SECRET_KEY`, `DATABASE_URL` only if required alongside Hyperdrive, `DATABASE_ADMIN_URL` only if required, `OPENAI_COMPAT_API_KEY`, `RESEND_API_KEY`, `EMAIL_WEBHOOK_SECRET`, `TURNSTILE_SECRET_KEY`, `VAULT_MASTER_KEY`, and other validated configuration). | Clean staging dry run, package-size evidence, then request deployment approval before actual deploy. |
| P0 | Cloudflare frontend | Use Worker `frontend-staging` with Vinext config, `NEXT_PUBLIC_API_URL` targeting the staging API; do not route to production. Existing Pages `.next` project is not the compatible artifact. | Build and compatibility check; request approval before deploy. |
| P1 | Gmail | Authorize the tenant-scoped Gmail OAuth app for an isolated test mailbox; the code's draft route requires review confirmation and the adapter has no send method. | Create and inspect test drafts; verify OAuth scope, tenant isolation and approved reply-fixture ingestion. |
| P1 | Sellbird | Provide an authorized staging MCP endpoint and tenant-scoped credential through the app's encrypted integration setup after applying migration `f3a4b5c6d7e8` on isolated Neon. Use the Integration UI to review schemas and grant only approved read/draft tools. Keep campaign activation/autopilot disabled. | Verify live tool schemas and safe draft creation using isolated test records only; never send. |
| P1 | TinyFish | Explicit approval for a bounded live staging research call; retain the remaining $2 until deployed ASK pipeline is ready. | Record real provider response/source URLs and balance before/after; no guessed contacts. |
| P1 | Staging embeddings | Configure an authorized reachable 768-dimensional embedding endpoint and the `ASK_EMBEDDING_PROVIDER`, `ASK_EMBEDDING_BASE_URL`, `ASK_EMBEDDING_MODEL`, and (for OpenAI-compatible auth) `ASK_EMBEDDING_API_KEY` bindings. The local Ollama URL is loopback-only, and the declared Workers AI binding is not currently used by the Python embedding adapter. | Make an authorized staging embedding request, index a synthetic tenant-owned document, and verify the vector and cited retrieval without using production data. |
| P1 | Docker Desktop | Repair WSL/service startup from an administrator session if Docker-based reproduction is required. Native PostgreSQL on local port 5439 currently supports the full backend suite. | Confirm Docker engine readiness without deleting or recreating existing volumes. |

No external deployment, DNS mutation, paid research call, or outbound email is authorized by this document.
