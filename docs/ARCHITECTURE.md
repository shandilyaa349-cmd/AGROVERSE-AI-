# AGROVERSE AI — Architecture, Data Model, RBAC & REST API Contract

**Version:** 1.0 Baseline Contract | **Date:** 2026-12-09 | **Owner:** Role 1 (Research & Product)
**Consumers:** `@backend`, `@trade-ai`, `@frontend`, `@security`, `@qa`

---

## 1. High-Level Architecture & Component Topology

AGROVERSE AI is an independent, international **agriculture-only B2B bulk trade marketplace** (India-first suppliers, global buyers) built with strict separation of public approved projections and private tenant/compliance/research data.

```
+-------------------------------------------------------------------+
| Frontend Web / Installable PWA (Next.js + TypeScript)             |
| Origin: http://127.0.0.1:3001                                   |
| Palette: #f7f6f1 canvas | #fffefa paper | #254b35 primary | #c18328 accent |
| - Public Catalog, Buyer/Supplier Finders, Product Search, CSV     |
| - Auth, RFQ/Quotes/Messaging, Order & Shipment Milestones         |
| - Dashboards, Trade Intelligence, Verification Upload, Moderation |
+---------------------------------+---------------------------------+
                                  | HTTPS / HTTP REST (JSON + Multipart)
                                  | Bearer JWT + Request-ID + Turnstile token
                                  v
+-------------------------------------------------------------------+
| Trusted Backend API (FastAPI + Python 3.12)                       |
| Base URL: http://127.0.0.1:8001/api/v1                           |
| +-------------------+  +-------------------+  +-----------------+ |
| | Core Marketplace  |  | @trade-ai Module  |  | @security Module| |
| | Auth, Catalog,    |  | /api/v1/trade-ai/ |  | Rate Limit, RLS | |
| | RFQ, Quotes, Chat,|  | Adapters, Match,  |  | Turnstile, PII  | |
| | Orders, Verify    |  | Jobs, Outreach    |  | Redaction, Quota| |
| +---------+---------+  +---------+---------+  +--------+--------+ |
+-----------|----------------------|---------------------|----------+
            |                      |                     |
            v                      v                     v
+--------------------+  +--------------------+  +-------------------+
| PostgreSQL 16      |  | Private Object     |  | External Adapters |
| - Primary Store    |  | Storage (Local     |  | - UN Comtrade v1  |
| - Alembic Migrated |  | S3-compat /        |  | - FAOSTAT Bulk    |
| - Tenant RLS       |  | Quarantined Dir)   |  | - APEDA / DGFT    |
| - Audit Logs       |  | - Signed Tokens    |  | - Ollama / OpenAI |
+--------------------+  +--------------------+  | - Local/Resend    |
                                                +-------------------+
```

### Non-Goals & Explicit Scope Disclaimers (Must Be Surfaced in UI & API)
- **No live payments or escrow:** Order records (`orders`) track agreed trade terms only; payment/escrow is explicitly marked `not_implemented`.
- **No live customs/freight APIs:** Shipment/document records (`shipment_statuses`) track manual milestone updates and uploaded trade documents only.
- **Trade execution integrations are disabled:** Payment, escrow/trade finance, freight booking, customs/document filing, cargo insurance, and carrier tracking are exposed only as read-only readiness descriptors at `GET /api/v1/orders/integrations` until provider onboarding and legal review are complete.
- **No automated outbound calls or unsolicited mass emails:** Outreach drafts require explicit per-draft human approval (`approved_by`, `approved_at`) before any manual export or approved single send.
- **Demo data isolation:** Demo records MUST carry `is_demo = true`, display a visible `DEMO` badge in UI/API, and be filterable/isolatable from production/staging records.

---

## 2. Strict Agriculture-Only Category Taxonomy & HS Code Mapping

All product listings, RFQs, and trade observations MUST map to one of the 10 canonical agricultural categories below. **Server-side enforcement** rejects non-agricultural categories or disallowed HS chapters with HTTP `422` (`error.code = "NON_AGRICULTURAL_CATEGORY_NOT_ALLOWED"`).

| Category Slug | Display Name | Allowed HS 2-Digit Chapters / Prefixes | Canonical Example HS Codes | Allowed Bulk Units |
|---|---|---|---|---|
| `grains` | Grains & Cereals | `10` (excluding `1006`) | `1001` (Wheat), `1003` (Barley), `1005` (Maize), `1007` (Sorghum), `1008` (Millets) | `kg`, `mt`, `quintal`, `bag_50kg` |
| `rice` | Rice (Basmati & Non-Basmati) | `1006` | `100610` (Paddy), `100620` (Husked), `100630` (Semi/Wholly Milled, Basmati), `100640` (Broken) | `kg`, `mt`, `quintal`, `bag_25kg`, `bag_50kg` |
| `pulses` | Pulses & Legumes | `0713` | `071320` (Chickpeas), `071331` (Mung/Urad), `071340` (Lentils), `071360` (Pigeon Peas/Tur) | `kg`, `mt`, `quintal`, `bag_50kg` |
| `spices` | Spices & Culinary Herbs | `09` (`0904`–`0910`) | `0904` (Pepper/Chillies), `0908` (Cardamom/Nutmeg), `0909` (Cumin/Coriander/Fennel), `0910` (Turmeric/Ginger/Fenugreek) | `kg`, `mt`, `bag_25kg`, `carton` |
| `fruits` | Fresh & Dried Fruits | `08` (excluding `0801`, `0802`) | `0803` (Bananas), `0804` (Mangoes/Dates/Figs), `0805` (Citrus), `0806` (Grapes), `0810` (Pomegranates) | `kg`, `mt`, `crate`, `carton` |
| `vegetables` | Fresh & Preserved Vegetables | `07` (excluding `0713`) | `0701` (Potatoes), `0702` (Tomatoes), `0703` (Onions/Garlic), `0709` (Okra/Fresh Veg), `0710` (Frozen Veg) | `kg`, `mt`, `crate`, `bag_50kg` |
| `oilseeds` | Oilseeds & Oleaginous Fruits | `12` (`1201`–`1208`) | `1201` (Soybeans), `1202` (Groundnuts/Peanuts), `1205` (Rapeseed), `1206` (Sunflower), `1207` (Sesame/Mustard/Castor) | `kg`, `mt`, `quintal`, `bag_50kg` |
| `nuts` | Tree Nuts & Edible Kernels | `0801`, `0802` | `080111` (Desiccated Coconut), `080131`/`080132` (Cashew Nuts), `080211` (Almonds), `080231` (Walnuts) | `kg`, `mt`, `carton`, `tin` |
| `seeds` | Planting Seeds & Sowing Material | `1209` | `120921` (Forage Seeds), `120991` (Vegetable Seeds), `120999` (Other Sowing Seeds) | `kg`, `packet`, `bag_25kg` |
| `other_agricultural_produce` | Other Lawful Agricultural Produce | `06`, `0901`–`0903`, `11`, `1211`, `1301`–`1302`, `1404`, `1701`, `1801`, `5201` | `0901` (Coffee), `0902` (Tea), `1101`–`1106` (Flours/Milling), `1211` (Botanicals), `130232` (Guar Gum), `1701` (Raw Cane Sugar/Jaggery), `5201` (Raw Cotton) | `kg`, `mt`, `bale`, `carton`, `drum` |

### Server-Side Validation Rules
1. `category_slug` MUST exist in the 10-category allowlist.
2. `hs_code` (4–8 digits, normalized digits only) MUST start with an allowed prefix for `category_slug`.
3. Disallowed HS chapters (e.g., `25`–`49`, `61`–`99`, `2203`–`2208` alcoholic beverages, `93` arms, `30` pharmaceuticals, etc.) and prohibited/non-agricultural terms in category fields are rejected server-side (`422`).
4. Cross-check: If a user supplies `hs_code = "847130"` (laptops) under `category_slug = "grains"`, the backend MUST reject the write.

---

## 3. Role-Based Access Control (RBAC) & Tenant Isolation Matrix

### Roles
- `anonymous`: Unauthenticated visitor.
- `buyer`: Organization member acting as agricultural importer/buyer.
- `supplier`: Organization member acting as agricultural exporter/producer/supplier.
- `moderator`: Platform compliance & catalog reviewer.
- `admin`: Platform administrator (full moderation + system/quota/privacy governance).

### Permission Matrix

| Resource / Action | `anonymous` | `buyer` (own org) | `supplier` (own org) | `moderator` | `admin` |
|---|---|---|---|---|---|
| Browse approved public companies & products | Allow (public fields only) | Allow | Allow | Allow (all statuses) | Allow (all statuses) |
| Export public product CSV shortlist | Allow (rate-limited) | Allow | Allow | Allow | Allow |
| Browse aggregate trade observations (macro stats) | Allow (aggregates only) | Allow | Allow | Allow | Allow |
| Manage own organization & company profile | Deny (401) | Allow (own org) | Allow (own org) | Read all | Allow |
| Create/update/delete product listings | Deny (401) | Deny (403) | Allow (own org) | Moderate status | Allow |
| Create/edit RFQs | Deny (401) | Allow (own org) | Deny (403) | Read only | Allow |
| View matched RFQs & submit quotes | Deny (401) | View quotes on own RFQs | Submit/edit own quotes | Read only | Allow |
| Accept/reject/counter quote & create agreed order | Deny (401) | Accept/reject/counter own RFQ quotes | Counter/withdraw own quotes | Read only | Allow |
| Update order & shipment/document status | Deny (401) | Confirm receipt/docs on own orders | Update shipment/doc milestones on own orders | Read only | Allow |
| Inquiries & private messaging | Deny (401) | Participant orgs only | Participant orgs only | Deny (private unless flagged abuse) | Audit metadata only |
| Upload verification records & private evidence | Deny (401) | Allow (own org) | Allow (own org) | Read & verify | Allow |
| Download private verification evidence | Deny (401) | Own org (short-lived token) | Own org (short-lived token) | Allow (short-lived token) | Allow (short-lived token) |
| Saved leads, research jobs, outreach drafts | Deny (401) | Own org only | Own org only | Deny (private) | Audit/quota oversight |
| Approve company/product/verification status | Deny (401) | Deny (403) | Deny (403) | Allow | Allow |
| View audit logs, manage org quotas, process deletion | Deny (401) | Deny (403) | Deny (403) | Audit logs read (limited) | Allow |

### Public vs Private Field Projection Rules
- **Public Company Projection (`CompanyPublicOut`):** `id`, `name`, `slug`, `company_type`, `country_code`, `state_region`, `city`, `primary_categories`, `summary`, `website_url`, `verification_status`, `verified_badges`, `approval_status`, `is_demo`, `created_at`. **NEVER** exposes private personal emails, personal phone numbers, raw IEC/GSTIN/RCMC document bytes, internal moderation notes, or private research leads unless explicit public contact opt-in (`public_contact_opt_in = true`) is enabled for business inquiry email.
- **PostgreSQL Row-Level Security (RLS):** Enabled on tenant-scoped tables (`rfqs`, `quotes`, `inquiries`, `messages`, `orders`, `shipment_statuses`, `saved_leads`, `verification_records`, `verification_evidence`, `research_jobs`, `outreach_drafts`, `notifications`, `privacy_requests`). Backend sets `SET LOCAL app.current_org_id = '<uuid>'` and `SET LOCAL app.current_role = '<role>'` inside each DB transaction, paired with explicit FastAPI dependency checks (`org_id` + role).

---

## 4. PostgreSQL Relational Data Model (18 Core Tables)

All primary keys are `UUID` (`uuid4`). All timestamps are `TIMESTAMPTZ` (UTC).

1. **`organizations`**: `id`, `name`, `slug` (unique), `org_type` (`buyer|supplier|both`), `country_code` (ISO-3166 alpha-2), `is_demo` (bool, default false), `created_at`, `updated_at`.
2. **`users`**: `id`, `email` (unique, citext/lower), `password_hash` (Argon2/bcrypt), `full_name`, `is_active`, `email_verified`, `global_role` (`user|moderator|admin`), `created_at`, `updated_at`.
3. **`memberships`**: `id`, `user_id` (FK `users`), `org_id` (FK `organizations`), `role` (`buyer|supplier|moderator|admin`), `is_default`, `created_at`. Unique `(user_id, org_id)`.
4. **`refresh_tokens`**: `id`, `user_id` (FK `users`), `jti` (unique), `family_id`, `expires_at`, `revoked_at`, `replaced_by_jti`, `created_at`.
5. **`recovery_tokens`**: `id`, `user_id` (FK `users`), `token_hash` (SHA-256), `expires_at`, `used_at`, `created_at`.
6. **`companies`**: `id`, `org_id` (FK `organizations`, unique), `name`, `slug` (unique), `company_type` (`buyer|supplier|both`), `country_code`, `state_region`, `city`, `summary`, `website_url`, `primary_categories` (JSONB/ARRAY), `public_contact_opt_in` (bool, default false), `public_contact_email` (nullable), `approval_status` (`pending|approved|rejected|suspended`), `verification_status` (`unverified|pending|verified|rejected`), `is_demo` (bool), `created_at`, `updated_at`. Indexes: `(approval_status, company_type, country_code)`, `(verification_status)`.
7. **`products`**: `id`, `company_id` (FK `companies`), `org_id` (FK `organizations`), `title`, `slug`, `category_slug` (FK/CHECK in 10 ag categories), `hs_code` (varchar 10), `origin_country` (char 2), `destination_countries` (JSONB array of ISO-2 or `["GLOBAL"]`), `description`, `moq_quantity` (numeric), `moq_unit` (varchar 32), `price_min_usd` (numeric nullable), `price_max_usd` (numeric nullable), `availability_status` (`in_stock|seasonal|made_to_order|out_of_stock`), `packaging_specs`, `certifications` (JSONB array), `approval_status` (`pending|approved|rejected`), `is_demo` (bool), `created_at`, `updated_at`. Indexes: `(category_slug, origin_country, availability_status, approval_status)`, `(hs_code)`, GIN index on `title`/`description`.
8. **`rfqs`**: `id`, `buyer_org_id` (FK `organizations`), `created_by_user_id` (FK `users`), `title`, `category_slug`, `hs_code`, `origin_country_preferred` (nullable char 2), `destination_country` (char 2), `quantity` (numeric), `unit` (varchar 32), `target_price_usd` (numeric nullable), `incoterm` (e.g. `FOB|CIF|EXW|FCA`), `delivery_window`, `specifications`, `status` (`open|quoted|negotiating|awarded|closed|cancelled`), `is_demo` (bool), `expires_at`, `created_at`, `updated_at`.
9. **`quotes`**: `id`, `rfq_id` (FK `rfqs`), `supplier_org_id` (FK `organizations`), `product_id` (FK `products` nullable), `created_by_user_id` (FK `users`), `unit_price_usd` (numeric), `currency` (default `'USD'`), `moq_quantity` (numeric), `unit` (varchar 32), `incoterm`, `lead_time_days` (int), `validity_until` (TIMESTAMPTZ), `notes`, `status` (`submitted|countered|accepted|rejected|withdrawn`), `created_at`, `updated_at`.
10. **`inquiries`**: `id`, `buyer_org_id` (FK `organizations`), `supplier_org_id` (FK `organizations`), `rfq_id` (FK `rfqs` nullable), `product_id` (FK `products` nullable), `subject`, `status` (`open|closed`), `created_at`, `updated_at`.
11. **`messages`**: `id`, `inquiry_id` (FK `inquiries`), `sender_org_id` (FK `organizations`), `sender_user_id` (FK `users`), `body` (text), `created_at`.
12. **`orders`**: `id`, `order_number` (unique human-readable e.g. `AGV-2026-0001`), `rfq_id` (FK `rfqs`), `quote_id` (FK `quotes`, unique), `buyer_org_id` (FK `organizations`), `supplier_org_id` (FK `organizations`), `agreed_quantity` (numeric), `unit` (varchar 32), `agreed_unit_price_usd` (numeric), `total_value_usd` (numeric), `incoterm`, `payment_mode_note` (varchar, explicitly off-platform/manual), `status` (`agreed|in_preparation|dispatched|delivered|completed|cancelled`), `created_at`, `updated_at`.
13. **`shipment_statuses`**: `id`, `order_id` (FK `orders`), `updated_by_org_id` (FK `organizations`), `milestone` (`order_confirmed|inspection_ready|phytosanitary_issued|packed|dispatched|arrived_port|delivered`), `tracking_reference` (nullable), `document_refs` (JSONB array of private storage file IDs), `notes`, `occurred_at`, `created_at`.
14. **`saved_leads`**: `id`, `org_id` (FK `organizations`), `user_id` (FK `users`), `target_company_id` (FK `companies` nullable), `target_rfq_id` (FK `rfqs` nullable), `source_type` (`marketplace|opt_in_directory|manual_import`), `notes`, `tags` (JSONB), `created_at`.
15. **`verification_records`**: `id`, `company_id` (FK `companies`), `org_id` (FK `organizations`), `registry_type` (`IEC_DGFT|GSTIN|APEDA_RCMC|FSSAI|COMPANY_REGISTRY|OTHER`), `registration_number_masked` (varchar — full number encrypted/stored safely or masked in public), `issuing_authority`, `source_url`, `verification_method` (`manual_review|official_api`), `scope`, `status` (`pending|verified|rejected|expired`), `reviewer_user_id` (FK `users` nullable), `reviewer_notes`, `verified_at`, `expires_at`, `created_at`, `updated_at`.
16. **`verification_evidence`**: `id`, `verification_id` (FK `verification_records`), `org_id` (FK `organizations`), `storage_key` (unique private object path), `original_filename`, `content_type`, `size_bytes`, `sha256`, `quarantine_status` (`clean|quarantined|rejected`), `uploaded_by_user_id` (FK `users`), `created_at`.
17. **`trade_observations`**: `id`, `source_name` (`UN_COMTRADE|FAOSTAT|APEDA|DGFT|MANUAL_IMPORT`), `source_license`, `hs_code`, `category_slug`, `reporter_country` (ISO-2/3), `partner_country` (ISO-2/3), `flow` (`export|import`), `period_year` (int), `quantity_kg` (numeric nullable), `value_usd` (numeric nullable), `provenance_url`, `retrieved_at`, `is_aggregate` (bool, default true), `created_at`. Index: `(hs_code, reporter_country, partner_country, period_year)`.
18. **`research_jobs`**: `id`, `org_id` (FK `organizations`), `created_by_user_id` (FK `users`), `job_type` (`buyer_discovery|supplier_discovery|trade_flow_analysis|hs_enrichment`), `query_params` (JSONB), `status` (`queued|running|completed|failed`), `provider_used` (`deterministic|ollama|openai_compatible`), `result_summary` (JSONB), `error_message`, `created_at`, `completed_at`.
19. **`outreach_drafts`**: `id`, `org_id` (FK `organizations`), `created_by_user_id` (FK `users`), `target_company_id` (FK `companies` nullable), `rfq_id` (FK `rfqs` nullable), `recipient_label`, `channel` (`email|in_app`), `subject`, `body`, `approval_status` (`draft|approved|rejected|sent_manual`), `approved_by_user_id` (FK `users` nullable), `approved_at` (TIMESTAMPTZ nullable), `created_at`, `updated_at`.
20. **`notifications`**: `id`, `user_id` (FK `users`), `org_id` (FK `organizations`), `event_type`, `title`, `body`, `link_path`, `is_read` (bool, default false), `created_at`.
21. **`analytics_events`**: `id`, `event_name` (`search_executed|shortlist_exported|rfq_created|quote_submitted|order_agreed`), `category_slug` (nullable), `country_code` (nullable), `consent_granted` (bool), `session_hash` (non-PII salted hash), `metadata` (JSONB — strictly zero PII), `created_at`.
22. **`privacy_requests`**: `id`, `user_id` (FK `users`), `org_id` (FK `organizations`), `request_type` (`export|deletion`), `status` (`pending|in_review|completed|retained_partial`), `retention_note`, `completed_at`, `created_at`.
23. **`audit_logs`**: `id`, `request_id`, `actor_user_id` (nullable), `actor_org_id` (nullable), `actor_role`, `action`, `resource_type`, `resource_id`, `outcome` (`allow|deny|error`), `metadata` (JSONB redacted), `created_at`.
24. **`org_quotas`**: `id`, `org_id` (FK `organizations`, unique), `daily_ai_jobs_limit` (int, default 20), `daily_ai_jobs_used` (int, default 0), `storage_bytes_limit` (bigint, default 52428800), `storage_bytes_used` (bigint, default 0), `daily_rfqs_limit` (int, default 25), `alert_threshold_pct` (int, default 80), `quota_reset_at`, `updated_at`.

---

## 5. Exact REST API Contract (`/api/v1`)

### Conventions
- **Base URL:** `http://localhost:8000/api/v1` (Health: `GET /health`, Readiness: `GET /ready`)
- **Pagination:** `?page=1&page_size=20` (max `100`) -> `{"items": [...], "total": 42, "page": 1, "page_size": 20}`
- **Standard Error Envelope:**
```json
{
  "error": {
    "code": "STRING_ERROR_CODE",
    "message": "Human-readable explanation",
    "details": {},
    "request_id": "req-uuid"
  }
}
```
- **Headers:** `X-Request-ID` echoed on every response; `Authorization: Bearer <access_token>` for authenticated routes.

### Endpoint Catalog

#### A. Auth & Session (`/api/v1/auth`)
- `POST /auth/register`: `{email, password, full_name, org_name, org_type: "buyer"|"supplier", country_code, turnstile_token?}` -> `201` `{user, org, membership, access_token, refresh_token, token_type: "bearer"}`
- `POST /auth/login`: `{email, password, turnstile_token?}` -> `200` `{user, org, membership, access_token, refresh_token, token_type: "bearer"}`
- `POST /auth/refresh`: `{refresh_token}` -> `200` `{access_token, refresh_token, token_type: "bearer"}` (rotates & revokes old refresh token; reused revoked token invalidates token family -> `401`)
- `POST /auth/logout`: `{refresh_token?}` (with Bearer token) -> `200` `{"status": "logged_out"}`
- `GET /auth/me`: Bearer required -> `200` `{user, org, membership, quota}`
- `POST /auth/recovery/request`: `{email}` -> `202` `{"message": "If an account exists, recovery instructions were dispatched."}` (dispatches to local test inbox / Resend adapter)
- `POST /auth/recovery/confirm`: `{token, new_password}` -> `200` `{"status": "password_reset"}`

#### B. Public Catalog, Taxonomy & Search (`/api/v1`)
- `GET /categories`: Public -> `200` list of 10 canonical agricultural categories with HS prefixes & allowed units.
- `GET /products`: Public (approved only for non-admin/non-owner). Query params: `q`, `category`, `origin_country`, `destination_country`, `hs_code`, `min_moq`, `max_moq`, `unit`, `availability`, `verification_status`, `include_demo` (default `true`), `sort` (`newest|moq_asc|moq_desc`), `page`, `page_size`.
- `GET /products/export`: Public (rate-limited). Same filter params as `GET /products`. Returns `text/csv; charset=utf-8` with `Content-Disposition: attachment; filename="agroverse-shortlist.csv"`, formula-injection escaped (`'`, `=`, `+`, `-`, `@`, `\t`, `\r`).
- `GET /products/{id}`: Public (if approved; else owner/moderator/admin only -> `404`/`403`).
- `POST /products`: `supplier` (own org) or `admin`. Enforces agriculture-only category & HS prefix (`422` otherwise).
- `PATCH /products/{id}` / `DELETE /products/{id}`: `supplier` (own org) or `admin`.
- `GET /companies`: Public (approved only). Query params: `q`, `company_type` (`buyer|supplier|both`), `country_code`, `category`, `verification_status`, `include_demo`, `page`, `page_size`.
- `GET /companies/{id}`: Public returns `CompanyPublicOut` only (approved fields + `is_demo`).
- `POST /companies` / `PATCH /companies/{id}`: Owner org or `admin`.

#### C. RFQs, Quotations, Inquiries & Orders (`/api/v1`)
- `GET /rfqs`: `buyer` sees own RFQs; `supplier` sees `open|quoted|negotiating` RFQs (plus any RFQ they quoted); `moderator`/`admin` sees all. Filters: `category`, `destination_country`, `hs_code`, `status`.
- `POST /rfqs`: `buyer` (or `admin`). Enforces agriculture category & HS code (`422`).
- `GET /rfqs/{id}`, `PATCH /rfqs/{id}`: Buyer owner or allowed viewer (`403` cross-tenant).
- `GET /rfqs/{id}/matches`: Buyer owner -> calls `@trade-ai` matching service for ranked supplier/product matches.
- `GET /rfqs/{id}/quotes`: Buyer RFQ owner sees all quotes on RFQ; `supplier` sees ONLY their own quote(s) on that RFQ.
- `POST /rfqs/{id}/quotes`: `supplier` only (`403` for buyer).
- `PATCH /quotes/{id}`: `buyer` (owner of RFQ) can `accepted`/`rejected`/`countered`; `supplier` (owner of quote) can `countered`/`withdrawn`.
- `GET /inquiries`, `POST /inquiries`: Participant orgs only.
- `GET /inquiries/{id}/messages`, `POST /inquiries/{id}/messages`: Participant orgs only (`403` for third-party orgs).
- `GET /orders`, `POST /orders` (created from `accepted` quote), `GET /orders/{id}`, `PATCH /orders/{id}/status`, `POST /orders/{id}/shipments` (adds `shipment_statuses` milestone). Response includes `disclaimer: "AGROVERSE AI tracks agreed order records and manual document/shipment milestones only. Live payments, escrow, customs, and freight APIs are not active."`

#### D. Verification & Private Object Storage (`/api/v1`)
- `GET /verifications`: Own org (`buyer`/`supplier`) or `moderator`/`admin`.
- `POST /verifications`: `{registry_type, registration_number, issuing_authority, source_url?, scope?}` (masks registration number in public views).
- `POST /verifications/{id}/evidence`: Multipart file upload (`.pdf`, `.png`, `.jpg`, `.jpeg`, `.webp`; max 5 MB; magic-byte check; stored in quarantined private storage; updates `org_quotas.storage_bytes_used`).
- `GET /verifications/{id}/evidence/{doc_id}/download-token`: Own org or `moderator`/`admin` -> `200` `{"download_token": "...", "expires_in_seconds": 120, "download_url": "/api/v1/files/download/..."}`.
- `GET /files/download/{token}`: Validates HMAC/JWT short-lived token + requester org/role -> streams file bytes (`403` on cross-tenant access).

#### E. Trade Intelligence & AI (`/api/v1/trade-ai` — Owned by `@trade-ai`)
- `GET /trade-ai/sources`: Lists APEDA, DGFT, UN Comtrade, FAOSTAT, Opt-In Directory with URL, license, mode (`live_public_preview|bulk_import|manual_review`), rate limit, and `is_contact_source` flag (`false` for aggregate stats).
- `GET /trade-ai/observations`: Aggregate trade flows filtered by `hs_code`, `category`, `reporter_country`, `partner_country`, `period_year`, `source`.
- `POST /trade-ai/observations/import`: `moderator`/`admin` or authorized org -> imports UN Comtrade preview fetch or validated CSV/JSON bulk dataset.
- `POST /trade-ai/match`: `{rfq_id? | category_slug, hs_code?, origin_country?, destination_country?, quantity?, unit?}` -> deterministic + optional AI-assisted match scoring with provenance explanation.
- `GET /trade-ai/research-jobs`, `POST /trade-ai/research-jobs`, `GET /trade-ai/research-jobs/{id}`: Enforces `org_quotas.daily_ai_jobs_limit` (`429` when exceeded). Works with zero API keys via deterministic fallback; uses Ollama or OpenAI-compatible provider if configured.
- `GET /trade-ai/outreach-drafts`, `POST /trade-ai/outreach-drafts`, `POST /trade-ai/outreach-drafts/{id}/approve`: Creates draft with `approval_status = "draft"`; `/approve` requires explicit human action (`action: "approve"|"reject"`) and records `approved_by_user_id` + `approved_at`. **Never auto-sends bulk/unsolicited emails.**
- `GET /leads`, `POST /leads`, `DELETE /leads/{id}`: Org-private saved leads.

#### F. Moderation, Admin, Notifications, Analytics & Privacy (`/api/v1`)
- `GET /admin/moderation/queue`: `moderator` | `admin` only (`403` for `buyer`/`supplier`, `401` for `anonymous`).
- `POST /admin/moderation/companies/{id}`: `{status: "approved"|"rejected"|"suspended", notes}`
- `POST /admin/moderation/products/{id}`: `{status: "approved"|"rejected", notes}`
- `POST /admin/moderation/verifications/{id}`: `{status: "verified"|"rejected", scope, source_url, notes}`
- `GET /admin/audit-logs`: `moderator` (limited) / `admin` (`403` for others).
- `GET /admin/quotas`, `PATCH /admin/quotas/{org_id}`: `admin` only.
- `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/read-all`: Authenticated user's own notifications.
- `POST /analytics/events`: `{event_name, category_slug?, country_code?, consent_granted, metadata?}` -> `202` (stores only if `consent_granted == true`; rejects/strips PII keys like `email`, `phone`, `name`, `ip`).
- `GET /privacy/requests`, `POST /privacy/requests` (`{request_type: "export"|"deletion"}`), `GET /privacy/export`: Authenticated user's own data export/deletion request with lawful trade-record retention notice.

---

## 6. Router Mount & Extension Contract (For `@backend`, `@trade-ai`, `@security`)

1. **`backend/app/main.py`** (`@backend`):
   - Creates FastAPI app, registers CORS (`http://localhost:3000`), mounts `@security` middleware (request ID, structured redacted logging, rate limiter) and mounts:
     - Core routers under `/api/v1`
     - `from app.trade_ai.router import router as trade_ai_router` at prefix `/api/v1/trade-ai`
     - `from app.security.router import router as security_router` (if security exposes diagnostics/Turnstile/quota endpoints under `/api/v1/security`)
2. **`backend/app/trade_ai/`** (`@trade-ai`):
   - Exposes `router` (`APIRouter`) and `matching_service.match_for_rfq(db, rfq)` so `/api/v1/rfqs/{id}/matches` can call `@trade-ai` cleanly.
3. **`backend/app/security/`** (`@security`):
   - Exposes `RequestContextMiddleware`, `RateLimiter`, `TurnstileVerifier`, `QuotaEnforcer`, `sanitize_csv_cell(val)`, `validate_upload(...)`, and `redact_log_dict(...)`.

The [Business Intelligence workspace](BUSINESS_INTELLIGENCE.md) documents tenant-scoped aggregates, exports, ASK handoffs and scheduled local summaries.
