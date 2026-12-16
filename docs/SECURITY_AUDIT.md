# Security audit — 2026-12-12

### 2026-12-15 QA checkpoint

The buyer-request form no longer selects supplier visibility by default. Local tests cover owner-only private listing, denial of access from another buyer or supplier, and denial when signed out. This fix does not rewrite historical records, change API defaults for other clients, or approve production.

---

### 2026-12-14 verification

The PDF regression denies another organization and excludes its evidence, including a fixture referencing the same job. The browser fixture confirms ASK does not write an outreach draft for a published address and that no approval/send occurs during the consent flow. Neither test is proof of independent opt-in or hosted settings.

---

### 2026-12-13: outreach consent and database checks

- Old ASK behavior was reproduced in Chromium: one click set `opt_in_verified=true` for a public address and supplied an unsupported default HS code. The corrected local flow does not submit a draft on review and requires manual consent details before the form submits. This is an operator attestation, not independent verification of consent.
- Local PostgreSQL 16.16 synthetic verification confirmed the stronger staging check rejects a missing operation grant, identical admin/runtime roles and missing private fixtures. This is not evidence of a real hosted leak or a verified Neon configuration.

---

## Verified locally

- JWT issuer, audience, expiry, subject, JTI, and token type checks.
- Membership-derived authorization and tenant-scoped queries.
- RLS configuration and cross-tenant API tests.
- SSRF private/metadata-address rejection, redirect validation, DNS pinning transport, and streaming byte limits.
- Secret scanner patterns for Gemini and Groq formats; tracked-source scan found no findings.
- Turnstile fail-closed production validation.
- Outreach human approval, suppression, verified contact, and explicit opt-in gates.
- Source company references now require the authenticated organization in both outreach implementations.

## Remaining risks

1. Access tokens can remain valid until expiry after logout; refresh tokens are revoked. A denylist/shorter access lifetime is a separate design decision.
2. Production rate limiting uses shared database state and Cloudflare `CF-Connecting-IP`; local development intentionally uses in-memory state.
3. CRM role separation for approval is not enforced as a separate reviewer workflow.
4. Production secrets, Neon privileges, Cloudflare bindings, and external providers were not accessed.

No production data or credentials were exposed or changed.
