# AGROVERSE AI — Security, Privacy & Reliability Architecture

**Date Checked:** 2026-12-08  
**Owner:** Role 5 (Security & Reliability)  
**Scope:** Local development, staging (`staging` branch), and production readiness controls (Checks #06, #08, #09, #10, #13, #15, #16, #17, #20, #22, #23)

---

## 1. Threat Model & Security Boundaries

AGROVERSE AI handles multi-tenant agricultural B2B trade workflows (RFQs, quotations, private inquiries, agreed order records) alongside sensitive business verification documents (DGFT IEC, GSTIN, APEDA e-RCMC certificates). The core trust boundaries are:

1. **Public vs. Authenticated & Tenant Boundaries:** Public endpoints return only approved company/product projections (`CompanyPublicOut`, approved products, aggregate macro trade statistics). Private business leads, messages, verification evidence, research jobs, and outreach drafts remain strictly tenant-scoped.
2. **Browser Client vs. Trusted Backend:** Next.js frontend code never holds private provider keys (`JWT_SECRET_KEY`, `TURNSTILE_SECRET_KEY`, `RESEND_API_KEY`, `OPENAI_COMPAT_API_KEY`, `DATABASE_ADMIN_URL`). All authorization, category/HS enforcement, quota checks, and signed download issuance occur server-side in FastAPI.
3. **Database Enforcement Defense-in-Depth:** FastAPI dependency checks (`org_id`, `role`) are paired with PostgreSQL 16 Row-Level Security (`RLS`) policies using transaction-local GUCs (`app.current_org_id`, `app.current_user_id`, `app.current_role`, `app.bypass_rls`) executed under a non-superuser application role.
4. **Private Object Storage Isolation:** Verification documents and trade attachments are never stored in `frontend/public/` or served from unauthenticated static paths. Uploads are validated, quarantined/scanned, hashed (`SHA-256`), and downloaded only via short-lived, role-verified tokens.

---

## 2. Authentication & Session Controls (Check #06)

- **Access Tokens:** Short-lived signed JWTs (`PyJWT`, `HS256` default in local/staging; `RS256` supported via key rotation) containing `sub` (user UUID), `org_id`, `role`, `jti`, `type="access"`, `iss`, `aud`, `iat`, and `exp` (30 minutes default).
  - Server validation rejects missing, tampered, expired, wrong-issuer, wrong-audience, and `type != "access"` tokens with HTTP `401`.
- **Refresh Tokens & Logout Revocation:** Rotating opaque/JWT refresh tokens backed by the `refresh_tokens` table (`jti`, `family_id`, `expires_at`, `revoked_at`, `replaced_by_jti`).
  - `POST /api/v1/auth/logout` revokes the active refresh token family.
  - Presenting a previously rotated/revoked refresh token triggers **token family invalidation** and returns HTTP `401`.
- **Password Hashing:** Argon2 (`argon2-cffi`) with per-user salts; plaintext passwords are never logged or returned.
- **Account Recovery:** `POST /api/v1/auth/recovery/request` returns a constant `202` response regardless of account existence (anti-enumeration). Recovery tokens are stored as `SHA-256` digests in `recovery_tokens` with short TTL and single-use `used_at` enforcement.
- **Phone / SMS Verification Note:** SMS/OTP verification is **not** assumed free or unlimited and is omitted from the initial baseline; email-based recovery uses the abstracted transactional email adapter (`local_inbox` locally, optional Resend when configured).

---

## 3. Authorization, RBAC & PostgreSQL RLS (Checks #03, #08, #16)

| Role | Scope | Denied Actions (Tested Server-Side) |
|---|---|---|
| `anonymous` | Approved public catalog, aggregate trade stats, safe CSV shortlist export | `401` on all private/org/RFQ/order/evidence/admin/privacy routes |
| `buyer` | Own org RFQs, quote acceptance/countering, inquiries/orders, own verification uploads, leads/research/outreach | `403` on creating supplier products, quoting RFQs, cross-org RFQs/messages/files, admin/moderation endpoints |
| `supplier` | Own org products, quoting open RFQs, inquiries/orders, own verification uploads, leads/research/outreach | `403` on creating buyer RFQs, cross-org quotes/messages/files, admin/moderation endpoints |
| `moderator` | Catalog/company/verification review & moderation queue, limited audit logs | `403` on admin quota overrides and cross-tenant private messages unless flagged |
| `admin` | Full moderation, audit logs, org quota adjustments, privacy request completion | All actions audited in `audit_logs` with `request_id` |

- **ID Swapping & Cross-Tenant Protections:** Every tenant-owned resource (`rfqs`, `quotes`, `inquiries`, `messages`, `orders`, `shipment_statuses`, `verification_records`, `verification_evidence`, `saved_leads`, `research_jobs`, `outreach_drafts`, `privacy_requests`) validates `org_id` ownership at both the service layer and PostgreSQL RLS layer (`https://www.postgresql.org/docs/16/ddl-rowsecurity.html`).
- **Server-Side Agricultural Taxonomy Enforcement:** Product listings, RFQs, and trade observations are validated against the 10-category allowlist and allowed HS code prefixes (`422 NON_AGRICULTURAL_CATEGORY_NOT_ALLOWED` for non-agricultural codes such as `847130` or mismatched categories).

---

## 4. Bot, Abuse, Rate-Limit & Concurrency Controls (Checks #09, #17)

Implemented in `backend/app/security/`:

- **Sliding-Window Rate Limiter (`rate_limit.py`):** Per-client/user/IP sliding window buckets with `Retry-After` headers and HTTP `429`:
  - `signup`: 10 / 3600s
  - `login`: 20 / 300s
  - `recovery`: 5 / 900s
  - `search`: 120 / 60s
  - `rfq`: 30 / 600s
  - `upload`: 20 / 600s
  - `messaging`: 60 / 60s
  - `ai_job`: 15 / 600s
  - `export`: 20 / 600s
- **Concurrency Limiter (`ConcurrencyLimiter`):** Bounds simultaneous active requests per client (`MAX_CONCURRENT_REQUESTS_PER_CLIENT=12`) and active AI jobs per tenant (`MAX_CONCURRENT_AI_JOBS_PER_TENANT=3`) using `try/finally` slot release so failed requests never leak capacity.
- **Cloudflare Turnstile Adapter (`turnstile.py`):**
  - Supports `local_test` (deterministic verification for CI/offline tests), `live` (POST `https://challenges.cloudflare.com/turnstile/v0/siteverify`), and `off`.
  - Enforces **single-use replay protection** (`SHA-256` token digest cache with TTL matching Cloudflare's 5-minute single-use window).
  - Fails closed (`503 verifier_outage`) by default when `turnstile_fail_closed=True` and never executes retry storms on outage.
  - Turnstile does **not** replace server-side authentication, RBAC, or quota checks.

---

## 5. Private Object Storage, Upload Quarantine & Export Sanitization (Check #10)

Implemented in `backend/app/security/sanitization.py` and backend storage services:

- **Upload Validation (`validate_upload`):**
  - Rejects empty files (`empty_file`) and files exceeding `MAX_UPLOAD_BYTES` (default 10 MB / 5 MB for verification evidence).
  - Sanitizes filenames (`sanitize_filename`) removing path traversal (`../`, `..\\`), null bytes, and special characters.
  - Enforces strict extension allowlist (`.pdf`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.csv`, `.txt`) and MIME allowlist.
  - Verifies **magic headers** (`%PDF-`, PNG, JPEG, RIFF/WEBP) and blocks executable/script payloads (`MZ` PE, `\x7fELF`, Mach-O, `#!/`, `<?php`, `<script`, `javascript:`).
- **Authorized File Downloads:** Verification evidence is stored in private local storage (`./storage_data`) or private S3/R2 buckets. Downloads require an explicit `/download-token` request authorized for the owning organization or `moderator`/`admin`, returning a short-lived signed token (`120s`–`300s`). Cross-tenant download attempts return `403`.
- **CSV Export Sanitization (`render_safe_csv`, `sanitize_csv_cell`):** Prefixes cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r` (even after leading spaces) with `'` and strips control characters to prevent spreadsheet formula injection.

---

## 6. Structured Logging, Monitoring, HTTPS & Secrets Hygiene (Checks #13, #15, #20)

- **Structured JSON Logging (`logging.py`):**
  - `register_security_middleware` assigns or propagates `X-Request-ID` on every request/response and binds `request_id`, `tenant_id`, and `user_id` via `contextvars`.
  - `StructuredLogFormatter` automatically redacts JWTs (`[REDACTED_JWT]`), database connection passwords, provider keys (`sk-...`, `re_...`, `ghp_...`, `AKIA...`), sensitive dict keys (`password`, `secret`, `token`, `authorization`), and optional PII fields (`email`, `phone`, `gstin`, `iec_number`) in logs.
- **Security Headers:** Every HTTP response sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`, and `X-XSS-Protection: 0`.
- **Harmless Staging Error Probe:** `POST /api/v1/security/monitoring/test-error` (disabled when `ENVIRONMENT=production`) emits a structured error log with `request_id` and verified secret redaction.
- **Secrets Management & Scanning (`secret_scanner.py`):**
  - `.env` is gitignored; `.env.example` contains placeholder values only.
  - `scan_directory_for_secrets` and `scan_text_for_secrets` scan repo source files, git diffs, and built Next.js `.next/` bundles for leaked tokens/private keys.
  - **Key Rotation Procedure:** Rotate `JWT_SECRET_KEY` (invalidating active sessions or supporting dual-key grace window), `TURNSTILE_SECRET_KEY`, `RESEND_API_KEY`, and DB credentials in staging environment secrets, then verify `/ready` and run `pytest tests/test_security_*.py`.
- **HTTPS / TLS Policy (Check #13):**
  - Local development runs over HTTP on `127.0.0.1` (`localhost:3000` -> `localhost:8000`).
  - Public staging/production deployments **MUST** terminate TLS 1.2+ (HTTPS) at the edge/reverse proxy (Cloudflare / managed ingress), redirect `HTTP -> HTTPS` (`301`), serve HSTS (`Strict-Transport-Security`), set `Secure; HttpOnly; SameSite=Lax` on cookies if cookies are used, and disallow mixed HTTP content. Live TLS certificate verification is **BLOCKED** until a public staging domain/host is provisioned.

---

## 7. Privacy, Consent, Retention & Data Subject Requests (Checks #21, #23)

### Data Collection & Lawful Purpose
- **Account & Organization Data:** Name, business email, password hash, organization name, country, role (`buyer|supplier`) — collected solely to operate marketplace authentication, RFQs, quotes, and B2B discovery.
- **Compliance & Verification Data:** IEC/GSTIN/APEDA registration identifiers (masked in public projections) and supporting evidence PDFs/images — collected strictly for trade counterparty verification by moderators/admins.
- **Analytics Events (`analytics_events`):** Consent-gated (`consent_granted == true` required to persist) and stripped of PII (`email`, `phone`, `name`, `ip` rejected/stripped; salted non-reversible `session_hash` only).

### Subprocessors & Data Flows
- **Primary Database:** PostgreSQL 16 (local isolated instance in dev; Supabase/managed PostgreSQL if hosted).
- **Private Object Storage:** Local quarantined filesystem (`./storage_data`) or Cloudflare R2 (when configured).
- **Transactional Email:** Local test inbox (`./storage_data/email_inbox`) by default; optional Resend API when configured.
- **Bot Protection:** Local deterministic mode by default; optional Cloudflare Turnstile `siteverify`.
- **Optional AI:** Local Ollama (`127.0.0.1:11434`) or deterministic zero-key fallback; optional OpenAI-compatible provider only when explicitly configured by operator.

### Retention Schedule & Deletion Workflow
| Data Category | Retention Rule | Deletion / Anonymization Behavior |
|---|---|---|
| User profile & saved leads | Retained while account is active | Deleted or anonymized on verified `deletion` request (`POST /api/v1/privacy/requests`) |
| Refresh & recovery tokens | 7 days (refresh) / 1 hour (recovery) | Immediately revoked & purged on logout/deletion |
| Verification evidence files | While verified + 1 year after expiration/closure unless disputed | Deleted from active object storage when not subject to legal hold; backup snapshots age out per backup retention |
| Agreed trade orders, audit logs & moderation records | **Lawfully retained** (minimum 7 years / statutory commercial & tax audit window under Indian commercial/GST/customs record norms and GDPR Art. 17(3)(b)/(e) legal-obligation exception) | User PII links anonymized where permissible; immutable trade order terms, financial reference metadata, and security `audit_logs` are preserved with `status = "retained_partial"` and explicit `retention_note` |
| Encrypted backups | 7 daily / 4 weekly snapshots (local/staging); 30 days max | Deletion requests do **not** claim instant rewrite of immutable historical snapshots; re-application/anonymization log runs on restore |

---

## 8. Backup, Restore & RPO/RTO Targets (Check #22)

Backup and restore must cover **three separate planes** (Git history is source-only and never a database or file backup):
1. **PostgreSQL Database (`postgres.dump`):** Logical custom-format `pg_dump` including schema, RLS policies, and row data.
2. **Private Object Storage (`object_storage.zip`):** Archived verification evidence and trade documents with per-file `SHA-256` manifest.
3. **Configuration & Identity Secrets:** Stored outside Git in operator secret vault / environment config (`.env` template documented in `.env.example`).

| Metric | Local / Staging Target | Hosted Production Target | Verification Method |
|---|---|---|---|
| **RPO (Recovery Point Objective)** | <= 24 hours (daily automated `backup_restore.ps1`) | <= 15 minutes (managed PITR / WAL archiving) | Timestamped backup manifest + WAL check |
| **RTO (Recovery Time Objective)** | <= 30 minutes (isolated restore) | <= 2 hours (DB + object storage + DNS cutover) | Timed rehearsal via `scripts/backup_restore.ps1 -Action rehearse` |
| **Encryption** | Local OS volume encryption; SHA-256 integrity manifest | AES-256 at rest + TLS 1.2+ in transit | Manifest hash comparison + restore verification |

### Rehearsal Evidence (`2026-12-08T12:53:06Z`)
- **Command:** `powershell -ExecutionPolicy Bypass -File scripts/backup_restore.ps1 -Action rehearse -PgPort 5439 -PgUser agro_admin -SourceDb agroverse_db -RestoreDb agroverse_restore_verify -StorageDir backend\storage_data`
- **Artifacts:** `d:\AGO AI\.local-backups\backup_20261208T125244Z\rehearsal_verification.json` (outside git working tree)
- **PostgreSQL Verification:** All **26 tables** restored to isolated `agroverse_restore_verify` with **0 row-count mismatches** (e.g., `users=107`, `organizations=107`, `companies=106`, `products=11`, `rfqs=17`, `quotes=6`, `order_records=6`, `verification_records=11`, `verification_evidence=8`, `stored_files=8`, `audit_logs=275`).
- **Object Storage Verification:** **33 files / 12,853 bytes** extracted to `d:\AGO AI\.local-backups\restore_verify_storage` with **0 SHA-256 hash mismatches** (`status: PASS`).
- **Observed Duration:** ~24 seconds (well within the 30-minute local RTO target).

---

## 9. Verified Official Reference URLs (Checked 2026-12-08)

- PostgreSQL 16 Row Security Policies: https://www.postgresql.org/docs/16/ddl-rowsecurity.html
- Cloudflare Turnstile Server-Side Validation: https://developers.cloudflare.com/turnstile/get-started/server-side-validation/
- Cloudflare R2 Pricing & Storage Model: https://developers.cloudflare.com/r2/pricing/
- Supabase Backups Guide: https://supabase.com/docs/guides/platform/backups
- Resend API Rate Limits: https://resend.com/docs/api-reference/rate-limit
