# Security hardening review

Local review dated 15 December 2026. All database tests use newly created loopback PostgreSQL databases and synthetic accounts. No production resources, external email delivery or paid providers were used.

## Findings and changes

| Severity | Finding | Resolution |
| --- | --- | --- |
| High | Logout and password reset revoked refresh tokens while previously issued access tokens remained usable until expiry. | Access tokens now reference a server-side session. Logout, password reset and refresh-token reuse revoke the session. Refresh rotation locks the token row and retains the session identifier. |
| High | Account deletion could be triggered with only a bearer token, and the active email remained in the database after deletion. | Deletion requires password confirmation and is rate limited. It deactivates the user, replaces active profile identifiers and revokes sessions even when trade records must be retained. |
| High | The local outreach inbox exposed messages from other organizations and account recovery. | The viewer is limited to development and test, and returns only outreach messages linked to the requesting organization’s drafts. |
| Medium | Privacy request lists were visible to other members of the same organization. | Non-admin lists are restricted to the requesting user and organization. |
| Medium | Request parsing had no uniform body cap, and upload MIME types could disagree with the file extension. | A streaming-aware body cap runs before parsing. Uploads require matching MIME and extension, with existing content checks preserved. |
| Medium | A valid webhook could be replayed within the signature tolerance window. | Signed event IDs are claimed in a durable receipt table in the same transaction as suppression changes. |
| Medium | Verification endpoints lacked a dedicated rate limit and unknown login accounts skipped password hashing. | Verification requests and confirmations have separate limits. Login uses a dummy Argon2 hash for unknown accounts. Account message failures return the same response. |
| Medium | Storage errors could expose provider details, and optional imports could silently remove security enforcement. | Storage errors return generic messages. Security middleware and upload validation are required imports. |
| Medium | Analytics accepted arbitrary nested properties and client-supplied identifiers. | Only bounded aggregate fields and constrained identifiers are stored. |
| Conditional | IPv6 transition addresses and malformed ports were not explicitly handled by URL validation. | Transition and mapped addresses are rejected, and malformed ports fail closed. Existing DNS pinning remains in place. |

## Additional controls

The API restricts CORS methods and headers, disables credentialed CORS for the current bearer-token design, and exposes request IDs and retry headers. Next.js adds framing, MIME-sniffing, permissions and limited CSP headers. Security logs record route templates, status and request IDs for rejected requests without logging request bodies.

The JSON body limit is 2 MiB. Multipart requests allow the configured upload limit plus 64 KiB of form overhead. The existing per-file limit still applies.

## Migration and compatibility

Apply Alembic revision `9c6f2e8b41ad` with the migration role before starting the updated API. Existing refresh rows receive session identifiers. Older access tokens without a session identifier are rejected; clients can refresh or sign in again. Downgrading removes session identifiers and webhook receipts.

## Verification and remaining risks

Tests exercise synthetic tenant isolation, session revocation, upload limits, SSRF guards and signed webhook replay. Source scanning checked 307 text files and the built frontend static assets for known secret patterns and found no matches. It excludes local environment files and Git history.

| Local check | Result |
| --- | --- |
| Full backend pytest | 308 passed, 3 skipped, 10 warnings |
| Ruff | Passed |
| Alembic | Upgrade, downgrade of the new revision and re-upgrade passed on an isolated database |
| Frontend ESLint and TypeScript | Passed |
| Frontend auth tests | 2 passed |
| Next.js production build | Passed |
| Focused security and outreach regressions | 14 passed |

## Changed files

- Authentication and privacy in `backend/app/core/security.py`, `backend/app/api/v1/auth.py`, `platform.py`, `backend/app/schemas/compliance.py` and `backend/app/models/organization.py`.
- API controls in `backend/app/main.py`, `backend/app/security/body_limit.py`, `middleware.py`, `rate_limit.py`, `sanitization.py` and `ask_guards.py`.
- Integration controls in `backend/app/core/resend_webhook.py`, `backend/app/api/v1/email.py`, `outreach.py`, `backend/app/services/email_suppressions.py` and `storage.py`.
- Receipt metadata and migration in `backend/app/models/compliance.py`, `backend/app/models/__init__.py` and `backend/alembic/versions/9c6f2e8b41ad_session_revocation.py`.
- Frontend headers and deletion confirmation in `frontend/next.config.ts` and `frontend/src/app/privacy/page.tsx`.
- Regression tests in `backend/tests/test_security_hardening.py`, `test_security_integration.py`, `test_backend_api.py`, `test_email_delivery.py`, `test_marketplace_upgrades.py` and `test_ask_api.py`. The latter includes an import-order correction.
- Documentation in this file and `docs/SECURITY_AUDIT.md`.

The marketplace regression now expects self-service company-role changes to be denied. The existing administrator-review control remains enforced.

Live staging verification remains a release gate for database role grants, private bucket policies, webhook delivery, proxy body/time limits, TLS and HSTS, CORS origins, and monitoring alerts. The browser still stores bearer tokens in local storage. A full nonce-based script CSP and an HttpOnly-cookie session migration require separate design and CSRF testing. Local rate limits do not replace edge abuse protection. Recovery delivery is synchronous, so response timing can still differ by account existence. Registration still reports duplicate accounts. Gmail OAuth state is signed and expires, but does not have a server-side one-time state receipt or browser binding. Retention schedules, backup erasure and cleanup of webhook receipts need an operational policy and verification. Prompt-injection defenses remain best effort and tool authorization must continue to be enforced independently.
