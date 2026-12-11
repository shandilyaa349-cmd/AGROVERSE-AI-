# Security audit — 2026-12-12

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
