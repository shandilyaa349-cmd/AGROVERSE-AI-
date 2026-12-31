# AGROVERSE AI — ASK AI Security Report

**Date:** 2027-01-01  
**Independent Auditor:** `eaeb49ef` (`security-reviewer`)  
**Security & Reliability Pytest Suite:** **`147 passed in 96.25s`** (`0` failed, `0` skipped)  
**Secret Hygiene Scan (`scripts/check_secret_hygiene.py`):** **`0` potential credentials**

## 1. Control-by-Control Status

| # | Control | Status | Verification Evidence |
|---|---|---|---|
| 1 | Tenant isolation | `VERIFIED` | `organization_id == auth.org_id` + `user_id == auth.user_id` on ASK conversations/jobs; Python double-check in `ask_documents.py` |
| 2 | Authentication & authorization | `VERIFIED` | JWT claim checks, active `RefreshToken` session check, DB membership role binding, `enforce_endpoint()` allowlist (`workspace_policy.py`) |
| 3 | PostgreSQL RLS | `VERIFIED` | Migration `m7a8b9c0d1e2` applied `FORCE ROW LEVEL SECURITY` on `intel_provider_runs` and `intel_demand_signals` |
| 4 | Credential vault | `VERIFIED` | PBKDF2-HMAC-SHA256 (200k iter) + `MultiFernet`, fail-closed in staging/prod, masked `"***"` previews |
| 5 | SSRF protection | `VERIFIED` | `validate_public_url()` + `_PinnedConnection` / `PinnedHTTPTransport`, per-hop redirect & scope validation, cross-origin `referer`/`origin` stripping, `registration_id` regex validation on UK Companies House |
| 6 | Prompt injection protection | `VERIFIED` | `wrap_untrusted_content()`, fake-boundary stripping, secret redaction, safe React node rendering (no `dangerouslySetInnerHTML`) |
| 7 | File validation | `VERIFIED` | Extension/MIME/magic-byte/size checks, `MAX_IMAGE_PIXELS = 40M`, `MAX_OCR_IMAGE_BYTES = 10 MB`, `DecompressionBombWarning` escalated to error |
| 8 | Rate limiting | `VERIFIED` | `POST /api/ask/conversations/{id}/stream` mapped to strict `ai_job` bucket (`rate_limit.py:316`), fail-closed `503` on DB limiter error |
| 9 | Resource limits | `VERIFIED` | Model Router RAM guard, `32` checkpoints / `128 KB` limit, PDF OCR capped at `20` pages / `4` images per page, bounded `gzip`/`deflate` decompression |
| 10 | Tool permissions | `VERIFIED` | Default-deny `ASK_ROUTES`, `native_router.py` `Draft202012Validator` (`additionalProperties: False` on tool/envelope objects) |
| 11 | Human approvals | `VERIFIED` | SHA-256 content-hash binding, expiry check, single-use `consume()` before external MCP calls |
| 12 | Cancellation & recovery | `VERIFIED` | `ask_dispatch.py` lease tokens, `MAX_ATTEMPTS = 3`, exponential backoff, `claim_recovery`, `GeneratorExit` clean disconnect handling |

## 2. Hardening Backlog (Lower Severity — Tracked Honestly)
- Stream-cap response reads in `mcp_client.py:85` and `tinyfish_client.py:139`.
- Pin remaining optional registry HTTP calls in `providers.py:1105,1253,1290`.
- Move `company_intelligence.py` public notice refresh out of user-request `bypass=True`.
- Add `defusedxml` defense-in-depth for DOCX XML parsing and a subprocess timeout around RapidOCR.
- Add creator self-approval blocks on `outreach_draft` / `mcp_call` / `review_dataset_row`.
