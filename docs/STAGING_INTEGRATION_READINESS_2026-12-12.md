# AGROVERSE AI — Staging Integration Readiness

Date: 2026-12-12 (Asia/Calcutta)

Repository baseline: `e9dc8d1` on `staging`  
Remote checked: `destination` → `shandilyaa349-cmd/AGROVERSE-AI-`

This report records the staging-only provisioning and integration checks performed after the repository test suite was already green. No production database, production Worker, DNS record, live campaign, or outbound email was changed.

## Executive decision

**Staging: NO-GO for deployment.** The repository package is dry-run ready, but the target staging infrastructure is not provisioned and the required isolated database connection bindings are not available. The Worker was not deployed.

**Production: NO-GO.** Production-equivalent external controls, live AI, R2 storage, a distinct administrative database path, and authenticated end-to-end evidence remain open.

## 1. Neon staging database — PARTIAL

### Evidence

- Created isolated branch `agroverse-staging-20261212` (`br-lingering-brook-amd6k2ud`) from the production parent. The branch has an expiry configured for the next day and was used only for synthetic staging fixtures.
- Applied the repository's pending migration SQL in the Neon SQL editor. The editor reported `Statement executed successfully` for the 39-statement batch.
- `alembic_version` reported `ab12cd34ef56`, matching the repository head at the time of this check.
- The staging schema reported 10 outreach tables and 10 RLS-enabled tables.
- Synthetic Tenant A and Tenant B fixtures each saw one row in their own `outreach_prospects` context. A Tenant B-context insert targeting Tenant A failed with `SQLSTATE 42501: new row violates row-level security policy for table "outreach_prospects"`.
- The `agroverse_runtime` role reported `rolsuper=false` and `rolbypassrls=false`.

### Open items

- A separate staging administrative login/role was not established. A direct `pg_auth_members` check still showed `neondb_owner` as a member of `agroverse_runtime`; the SQL editor owner connection is therefore not valid evidence of least-privilege runtime/admin separation.
- `pg_stat_ssl` for the Neon SQL-editor session reported `ssl=f`. This does not prove the application path is insecure, but it means TLS enforcement was not verified. Staging Hyperdrive must be created with TLS required and then verified through the application connection path.
- No staging Hyperdrive connection was available, so the Worker-to-Neon path and pooled TLS could not be tested.
- The production branch was not migrated or written.

## 2. Cloudflare staging infrastructure — PARTIAL / BLOCKED

### Evidence

- Created Pages project `frontend-staging` with production branch `staging`, root `/frontend`, build command `npm run build`, and destination `.next`. Cloudflare reports `latest_deployment: null` and `canonical_deployment: null`; no Pages deployment occurred.
- The local staging Worker configuration declares `APP_ENV=staging`, explicit HTTPS CORS, R2, Workers AI, two Hyperdrive bindings, Turnstile enforcement, and a five-minute cron.
- The clean staging dry run completed successfully without contacting Cloudflare:
  - 1,972 modules
  - total upload 36,037.67 KiB
  - gzip upload 9,053.63 KiB
  - command exited on `--dry-run`
- `backend/deploy_worker.ps1` now requires an explicit `-Environment` argument. A staging dry run may use placeholder Hyperdrive IDs for packaging, while a real staging deployment still fails closed until actual IDs exist.

### External blockers

- `GET /workers/scripts/agroverse-api-staging/settings` returned HTTP 404 / code 10007: `This Worker does not exist on your account.`
- `GET /workers/scripts/agroverse-api-staging/schedules` returned the same 404 because the Worker is not deployed.
- The account currently exposes only the existing production Hyperdrive `agroverse-db`; no isolated staging runtime/admin Hyperdrives exist.
- R2 access returned HTTP 403 / code 10042: `Please enable R2 through the Cloudflare Dashboard.` The requested `agroverse-private-staging` bucket therefore cannot be created through the connected API yet.
- Turnstile configuration, Workers AI binding, staging secrets, and scheduler execution are not live because the staging Worker has not been deployed.

Required setup before deployment: enable R2, create runtime and admin Hyperdrives connected to the isolated Neon branch with TLS required, add the staging bindings/secrets by name, and approve the external staging deployment. No secret values belong in chat or this report.

## 3. AI inference — BLOCKED

### Evidence

- Local Ollama `0.40.21` is installed.
- Local models listed: `qwen3:4b`, `nomic-embed-text:latest`, `llama3.2:3b`, and `llama3.2:1b`.
- An inference service check did not pass: Ollama repeatedly logged `ollama exited` with `exit status 1`; a request to `http://127.0.0.1:11434/api/tags` failed because the connection was forcibly closed.
- The staging configuration selects the Groq-compatible provider, but the staging Worker and its provider secret are not deployed, so remote inference, structured output, tool calling, streaming, timeout, and provider-failure behavior remain unverified.

Required setup: repair the local Ollama service for development or provide an authorized authenticated remote endpoint; alternatively deploy staging with the configured cloud provider secret and run live inference tests there.

## 4. TinyFish and MCP — BLOCKED

### Evidence

- TinyFish wallet read-only check reported a remaining balance of `$2.00`; deep research is priced at `$2.00` per run.
- No automation runs were present. Four historical completed deep-research reports were discoverable, but none was a current AGROVERSE staging ASK-to-database run.
- The connected TinyFish default profile has no recorded signed-in sites.
- The staging configuration keeps `TINYFISH_ENABLED=false`, `TINYFISH_MODE=off`, and both ASK MCP flags disabled.

No new deep research was started: it would consume the entire remaining balance and would not be connected to a deployed staging application. No research result, contact, source, or AI response is claimed as current staging evidence.

Required setup: provide an authorized staging TinyFish budget/key and MCP server configuration, then deploy the staging Worker and run the real ASK-to-research workflow under the approved usage limit. Missing contact fields must remain missing.

## 5. Sellbird, Gmail, and Resend — PARTIAL / BLOCKED

### Evidence

- Gmail read-only profile check succeeded. Draft count is `0`; one primary send-as identity is configured. No send or draft mutation was performed.
- Resend read-only checks found no verified domains, no webhooks, and no inboxes. One API-key metadata entry exists, but no key value was accessed and its last use is not recorded.
- No Sellbird workspace/tool connection was available through the connected tool inventory, and no campaign, autopilot, prospect import, or outbound action was performed.

Required setup: configure a staging Resend sending domain and webhook, verify the sender requirements, connect the authorized Sellbird workspace/MCP adapter, and expose Gmail staging OAuth/draft endpoints through the deployed application. Keep all outbound paths approval-gated and inactive.

## 6. RAG and memory — PARTIAL / BLOCKED

### Evidence

- The repository contains tenant-scoped lexical ASK document retrieval and citation code.
- Existing audit evidence records no verified pgvector/embedding index or semantic vector persistence.
- The isolated Neon branch was not provisioned with pgvector, and no staging runtime was available to test restart persistence, hybrid retrieval, citation location accuracy, long-term memory, inter-agent messaging, or prompt-injection resistance.

Required setup: decide/provision the approved vector path on the isolated staging branch, add embeddings and persistence only if required by product scope, and run labeled retrieval plus cross-tenant isolation tests before release.

## 7. Authenticated staging end-to-end — BLOCKED

The real staging Worker does not exist, Pages has no deployment, and there is no staging API base URL. Therefore registration/login, ASK, buyer and supplier discovery, research persistence, outreach drafts, verification, report generation, and background scheduler workflows could not be run against staging. Local repository tests were intentionally not repeated because they were already green at the supplied baseline.

## 8. Release supervision

### Repository change applied

- `backend/deploy_worker.ps1`: removed the implicit production default, required explicit environment selection, and preserved a fail-closed check for real staging deployment while allowing a packaging-only staging dry run.

### Evidence and safety boundary

- `git diff --check` passed.
- The clean Worker dry run passed with the package size recorded above.
- No production database migration, production Worker deployment, DNS change, real email, campaign activation, autopilot enablement, or secret value access was performed.
- Generated local build/tool directories remain untracked and were not included in the staging commit.

## Prioritized release blockers

1. Provision isolated staging Hyperdrive runtime/admin paths and verify TLS and role privileges.
2. Enable R2 and create/bind `agroverse-private-staging`.
3. Deploy `agroverse-api-staging` and a Pages staging deployment only after explicit approval.
4. Configure and verify staging Turnstile, provider secrets, Workers AI, scheduler, and production-equivalent fail-closed settings.
5. Repair or replace the reachable AI inference path and run real structured/tool/streaming tests.
6. Connect TinyFish/MCP/Sellbird/Gmail/Resend in staging without sending outbound messages.
7. Provision and verify semantic vector persistence and memory isolation if required by release scope.
8. Run the authenticated two-tenant staging E2E suite and capture sanitized evidence.

Final recommendation: **NO-GO for staging deployment and NO-GO for production.** The code package and deployment guard are ready, but the external staging environment is not provisioned and the required live integration evidence is absent.
