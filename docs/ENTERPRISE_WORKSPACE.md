# Enterprise workspaces

The private workspace at `/workspace` builds on existing organizations, memberships, trade authorization, billing entitlements and PostgreSQL RLS. Registration creates the first workspace and its primary owner. Members can switch between authorized organizations through the existing billing workspace switcher. Platform administrator and moderator roles remain separate from workspace roles.

## Roles and permissions

The authoritative matrix is returned by `GET /api/v1/workspace/roles` and defined in `app/services/workspace_policy.py`. Workspace permissions supplement existing buyer/supplier capability and resource ownership checks. They do not grant platform administration.

| Role | Main access |
| --- | --- |
| Owner | All workspace permissions, including team, billing and approvals |
| Admin | Workspace management, team, billing, integrations, approvals and trade operations. Cannot grant owner. |
| Procurement Manager | RFQs, quote acceptance, research, document reading and sharing |
| Supplier Manager | Company management, quote submission, order updates, research and documents |
| Research Analyst | Research, document management and sharing |
| Finance Viewer | Read trade and billing information where supported |
| Team Member | Workspace and marketplace reading. Private research and billing management are restricted. |

Roles are checked server-side against current membership. Only permissions held by the granting member can be granted. The primary owner cannot be removed or demoted through workspace management. Existing buyer/supplier restrictions still apply, so workspace roles alone cannot turn a buyer into a supplier.

| Capability | Owner | Admin | Procurement | Supplier | Research | Finance | Member |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Marketplace search | Read | Read | Read | Read | Read | Read | Read |
| RFQs | Manage | Manage | Manage | Read | — | Read | — |
| Quotations | All | All | Accept/read | Submit/read | — | Read | — |
| Orders | Manage | Manage | Read | Manage | — | Read | — |
| Company profile | Manage | Manage | — | Manage | — | — | — |
| Research | Run/read | Run/read | Run/read | Run/read | Run/read | — | — |
| Documents | Manage | Manage | Read | Manage | Manage | — | — |
| Shared resources | Manage | Manage | Share | Share | Share | Read | Read |
| Billing | Manage | Manage | — | — | — | Read | — |
| Integrations and team | Manage | Manage | — | — | — | — | — |
| Approvals | Decide/request | Decide/request | Request | Request | Request | — | — |
| Audit and reports | Read | Read | — | — | — | — | — |

Shared resources also require the permission for the underlying resource. Existing trade-role and ownership checks can further restrict actions. Personal memory settings remain available to the account owner.

## API and resource sharing

All routes below use `/api/v1/workspace` and require authentication. Organization scope comes from the authenticated session.

| Routes | Purpose |
| --- | --- |
| `GET /`, `GET /roles` | Workspace overview and permission matrix |
| `GET /team`, `PATCH /team/{id}`, `DELETE /team/{id}` | Paginated team management |
| `POST /invitations`, `GET /invitations`, `POST /invitations/{id}/revoke`, `POST /invitations/accept` | Expiring, single-use, email-bound invitations |
| `GET /shares`, `POST /shares`, `GET /shares/{id}`, `GET /shares/{id}/download`, `DELETE /shares/{id}` | Explicit organization sharing of owned shortlists, completed research, ASK documents, trade documents and RFQs |
| `GET /settings`, `PUT /settings/approval-rules`, `PUT /settings/ai` | Approval rules and shared knowledge controls |
| `GET /approvals`, `POST /approvals`, `POST /approvals/{id}/decision` | Review requests and decisions |
| `GET /integrations`, `GET /integrations/{id}/tools`, `POST /integrations/{id}/tools/revoke`, `POST /integrations/{id}/revoke` | Scoped connection status, tool permissions and revocation |
| `GET /audit`, `GET /report` | Permission-restricted audit history and dated JSON/CSV reports |

Invitation tokens are returned once for manual transfer in local testing. No invitation email is sent. Acceptance requires the invited account with a verified email, a valid token and an available subscription seat. Invitations expire after seven days. Seats are checked under the subscription lock. Revoke unused invitations in the Team view.

Sharing requires explicit confirmation and ownership. Shared documents can be excluded from retrieval by disabling shared knowledge. Personal conversations remain private. A shared research result can contain excerpts from its source documents, so review the result before sharing it. Resource owners and authorized workspace managers can revoke sharing.

Trade documents are shared from the order’s logged documents. Only the uploader can share a clean, private trade document. Authorized teammates download it through the workspace endpoint. The shared knowledge toggle controls ASK document retrieval and does not change trade-document access.

## Approvals and integrations

Rules are off by default. Enable RFQ publication, quotation acceptance or billing plan review in workspace settings. Billing review also covers simulated trial activation and renewal cancellation. Request a review with the draft ID, quote ID, `plan:interval:currency`, trial plan, or `renewal`, respectively. A different authorized reviewer must confirm the exact proposal. The resulting approval is content-bound and consumed once. Editing the proposal requires another review. RFQs must be saved as drafts when publication review is enabled.

Existing MCP tools remain subject to their platform allowlists, scoped grants and per-action approval controls. Workspace administrators can narrow an existing grant or revoke a connection and its credentials. Grant expansion requires the existing platform review process. Unknown tools are not enabled automatically. This work does not activate external connectors, outreach, payments or paid providers.

## Reporting

`GET /report?start=...&end=...&format=csv` accepts timezone-aware dates with an exclusive end, up to 366 days. Counts reflect records created within that interval. Conversion is currently awarded RFQs divided by RFQs created in the interval. Average quotation response time is the mean elapsed time from RFQ creation to quote creation for quotes created in the interval. A missing denominator or observation is reported as unavailable. Usage counts are recorded reservations and can differ from completed research. Audit history and reports require workspace audit access.

## Billing and identity

Workspace seat limits use existing subscription entitlements. Billing remains the existing local simulator, with draft plan limits and no live payments. Custom enterprise contract allowances remain under existing platform-admin controls.

SSO is disabled. An offline RS256 ID-token validator is available in `workspace_oidc.py` and tested with locally signed identity fixtures. It is not connected to login. For a future OpenID Connect integration, register each organization’s issuer and client in an administrator-reviewed configuration. Use authorization code flow with PKCE, state and nonce. Verify issuer, audience, signature, expiry and nonce. Bind identities by issuer and subject, require an explicit membership policy, and support key rotation and revocation. Keep client secrets server-side. Test with a local identity provider before enabling any staging tenant. SAML would require separately reviewed metadata, assertion signature, audience, recipient, replay and clock-skew validation. Neither protocol is enabled by this change.

## Operations and verification

Apply the Alembic migration only after reviewing backups and database grants. The migration adds tenant-scoped tables with forced RLS and a workspace role column. Downgrading removes workspace records and is destructive once those records exist. Test migration and rollback only on a disposable database.

Run `backend/.venv/Scripts/python.exe scripts/run_billing_checks.py --enterprise --migration-roundtrip` against the local test PostgreSQL service on port 5439. The runner creates and drops a uniquely named database and uses synthetic data. Frontend checks use `npm run lint`, `npx tsc --noEmit`, `npm run test:auth` and `npm run build` from `frontend`.

Staging still needs isolated migration and runtime roles, RLS checks with two organizations, real browser testing, identity-provider review, connector permission testing and approved billing configuration. No production deployment or live identity integration is included.

### Local verification, 16 December 2026

- The enterprise, OIDC, workspace policy, billing, ASK API and support regression tests passed on a disposable local PostgreSQL database.
- Alembic upgrade, one-revision downgrade and re-upgrade passed on that database.
- Frontend lint, TypeScript, authentication tests and the production build passed.
- The workspace Playwright smoke test passed at 390, 768 and 1440 pixels using mocked API responses. This verifies UI behavior with fixtures and leaves live staging integration unverified.
- Ruff passed for the changed backend Python files.
