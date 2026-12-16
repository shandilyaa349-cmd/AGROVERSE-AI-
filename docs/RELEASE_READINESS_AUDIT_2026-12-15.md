# Release-readiness audit — 2026-12-15

The local audit began on December 15 and continued into December 16 in the workspace timezone.

## Decision

**Staging NO-GO. Production NO-GO.** Local and synthetic tests establish useful application behavior. No live staging infrastructure, provider credentials, or production environment was verified in this audit. Release requires the checks below on an authorized isolated staging environment.

The checkout was on `staging` at `cad90e4` with extensive pre-existing changes. Those changes were preserved. This audit did not deploy, push, access production, send messages, or use paid providers.

## Evidence and scope

| Capability | Status | Evidence and limits |
|---|---|---|
| Backend APIs, auth and permissions | LOCAL PASSED | Disposable loopback PostgreSQL, 338 passed, 3 skipped. Includes synthetic organization isolation, RLS, auth, trade, moderation, admin, uploads, jobs, memory and approval tests. |
| Database migration and runtime role | LOCAL PASSED | Disposable database downgrade one revision and upgrade to head. Runtime role checked for non-superuser and `NOBYPASSRLS`. |
| Frontend lint, types, auth and Next build | LOCAL PASSED | Next production build generated 27 pages; TypeScript and ESLint passed. Four auth and return-path unit tests passed. |
| Local PWA and responsive behavior | MOCK PASSED | Chromium/Edge emulation at 375, 390, 430 and 768 pixels, plus landscape, 200% zoom and throttling. Synthetic APIs cover navigation, search, ASK, offline/reconnect and private-cache checks. Physical installation and Safari remain untested. |
| Staging build and Worker packaging | LOCAL PASSED | Vinext staging build and Wrangler dry run succeeded. No resources were deployed. Actual Cloudflare bindings and scheduling remain unverified. |
| Ollama | LOCAL PASSED / FAILED | Local model inventory responded and listed `llama3.2:3b`. A bounded generation request timed out after 35 seconds. The embedding model was not available in this check. Fallback and failure behavior are covered by local tests. |
| Live providers and outreach | BLOCKED | Paid and optional live integrations were disabled. Draft/approval and connector behavior were tested with fixtures. Live provider verification requires authorization. |
| Staging and production | NOT TESTED | No cloud resources or production data were accessed. |

The final full Playwright run passed **35 of 35** tests against the disposable local environment. Earlier runs exposed the issues listed below. The final run includes the fixes.

### Capability results

| Capability | Status | Evidence |
|---|---|---|
| Homepage, navigation, marketplace search and CSV | LOCAL PASSED | Playwright with local API and seeded PostgreSQL records. |
| Product and company detail interactions | MOCK PASSED | Browser regression fixtures cover inquiry, login return and profile states. Local API tests cover catalog permissions. |
| ASK conversation, follow-up, citations and PDF | LOCAL PASSED | Synthetic document and durable worker in the India–UAE acceptance journey. Provider synthesis uses deterministic fallback. |
| ASK search, SSE, datasets and monitors | LOCAL PASSED | Local Playwright and backend tests. External search and paid providers were disabled. |
| Document upload, retrieval, memory and deletion | LOCAL PASSED | PostgreSQL-backed backend tests with synthetic documents and local storage. Semantic embedding provider remains unverified in this pass. |
| RFQ, quotes, comparison, acceptance, orders and milestones | LOCAL PASSED | Local API and browser acceptance tests with synthetic buyers and suppliers. Shipment milestones are manual. |
| Registration, login, refresh, logout and recovery | LOCAL PASSED | Local authentication tests and browser login. Recovery uses the local inbox or a browser fixture. |
| Role permissions, RLS and private files | LOCAL PASSED | Synthetic cross-organization API and SQL tests, upload limits and private download checks. |
| Admin overview and section navigation | LOCAL PASSED | Authenticated browser test against the local API. Review, moderation, alerts, audit history and date validation are covered by backend tests. |
| Provider failures, MCP permissions and outreach approval | MOCK PASSED | Local contract and security fixtures, including denied operations. No messages were sent. |
| Physical PWA installation and iOS Safari | NOT TESTED | Chromium emulation covers the install prompt, offline fallback, reconnect and service-worker update. Physical device verification remains open. |

The three backend skips are opt-in Neon and TinyFish integration tests. They are not evidence of live success. The limited scan found no high-confidence private-key or selected token-pattern matches in 340 source files and 61 public build/config files. This scan is not proof that all secrets are absent.

## Findings and fixes

- **High, functional** — ASK browser requests could fail preflight because `Idempotency-Key` was absent from the CORS allowlist. Added the header and a trusted/untrusted-origin regression test.
- **High, functional** — inquiry sign-in used a draft return URL that the safe redirect validator rejected. The validator now permits the narrowly defined internal draft URL and has regression coverage.
- **High, functional** — several sign-in links for trade intelligence, approvals, shortlists, RFQs and finder results pointed to destinations the validator rejected. The validator now accepts known internal routes and route-specific query fields, with tests for external redirect rejection.
- **Medium, functional** — a short document follow-up such as “What is the delivery term?” lost the previous document attachment. ASK now carries forward the preceding authorized, ready document for narrowly recognized follow-ups. A backend regression and the synthetic browser journey cover this.
- **Medium, accessibility** — the trade intelligence page nested a second `main` landmark inside the application shell. The page wrapper is now a `div`.
- **High, functional** — switching admin sections could render a previous section's rows using the new section's shape and crash the workspace. Section changes now clear and scope the displayed page data to its tab.
- **Medium, configuration** — a development loopback proxy could appear in staging build configuration. Restricted the proxy to development and confirmed the staging build no longer reports the warning.
- **Medium, test reliability** — browser fixtures and selectors had drifted from current forms and mobile navigation. Updated the tests to use scoped controls, approval checkboxes and CORS responses. These changes do not replace live API tests.
- **Medium, tooling** — Vinext writes route types into `.next/types`, which can conflict with Next-generated types. Rebuilding Next restored a passing typecheck. Run the Next build after Vinext before typechecking, or isolate their build workspaces.

## Reproduction and evidence

Run the backend checks from the repository root using the backend virtual environment. The QA wrapper creates a uniquely named loopback database, migrates it and drops it on normal completion. It refuses non-loopback database hosts.

```text
backend/.venv/Scripts/python.exe scripts/run_isolated_qa.py -m pytest -q --tb=short
backend/.venv/Scripts/python.exe scripts/run_isolated_qa.py ../scripts/check_release_migrations.py
backend/.venv/Scripts/ruff.exe check backend/app backend/tests
```

For browser acceptance, build Next with `NEXT_PUBLIC_API_URL=http://127.0.0.1:8003/api/v1` and `LOCAL_API_PROXY_TARGET` empty. Then run `scripts/run_isolated_qa.py ../scripts/run_release_acceptance.py --timeout=30000` with paid integrations disabled. The runner owns loopback ports 8003 and 3031 and a disposable database. Set `E2E_BROWSER_EXECUTABLE` to a local Chromium executable if needed.

The PWA smoke test runs with `scripts/run_release_pwa.py` against an owned local server on port 3028. It uses synthetic API responses. Screenshots are in `artifacts/release-qa-mobile/`.

Additional checks completed during the audit included frontend ESLint, `tsc --noEmit`, four Node auth tests, `next build`, backend Ruff, the Vinext staging build and `scripts/check_worker_dry_run.py` with a locally installed Wrangler. The Worker dry-run output contained 3,981 files totaling 63,052,533 bytes. Docker Compose validation was blocked because the Docker CLI was unavailable. Optional backend mypy was not installed and was not run.

The final local Next build was restored to the standard development API target on port 8001 after browser testing. A browser acceptance run requires rebuilding for port 8003 as described above.

Two databases with the disposable `agro_qa_` name prefix remained on the local PostgreSQL instance after interrupted exploratory runs. Their ownership could not be established from the runner output, so they were left untouched. Normal completed QA runs removed their own databases. Review these local databases before any cleanup.

## Files changed by this audit

- API and regression coverage — `backend/app/main.py`, `backend/app/api/ask.py`, `backend/tests/test_cors_contract.py`, `backend/tests/test_ask_api.py`, `backend/tests/test_staging_schema_contract.py`.
- Frontend fixes — `frontend/next.config.ts`, `frontend/src/lib/auth-return.ts`, `frontend/src/lib/auth-return.test.ts`, `frontend/src/app/trade-intelligence/page.tsx`, `frontend/src/components/AdminOperations.tsx`.
- Browser coverage — `tests/e2e/playwright.config.ts`, `tests/e2e/mobile-pwa-smoke.cjs`, and specs `01-auth-and-onboarding`, `06-states-pwa-analytics-privacy`, `07-responsive-layouts`, `08-ask-workspace`, `08-marketplace-regressions`, `10-release-acceptance`, `11-admin-release` and `trade-recovery`.
- Local QA runners — `scripts/check_release_migrations.py`, `scripts/run_release_acceptance.py`, `scripts/run_release_pwa.py`.
- Release documentation — this report, `docs/RELEASE_GATES.md`, `docs/INTEGRATION_MATRIX.md`, `docs/ENGINEERING_TASK_BOARD.md`, `docs/EXTERNAL_BLOCKERS.md`.

Several files also contained pre-existing changes. These were retained.

## Staging prerequisites

1. Provide an isolated Neon branch with TLS, runtime and migration roles, `NOBYPASSRLS`, correct grants, and verified migration and rollback. Test two synthetic organizations against it.
2. Configure separate runtime and admin Hyperdrive bindings, private R2 storage, required server-side secrets and a staging API/Worker and frontend origin. Placeholder IDs in local configuration do not establish connectivity.
3. Verify cron recovery, retry and idempotency, queue behavior, storage access, monitoring and alerting in staging. Verify backup restoration and application rollback using the operations runbook.
4. Verify provider availability, real source evidence and email delivery only under separate authorization. Keep paid integrations and outreach disabled until authorized.
5. Run authenticated browser acceptance and isolation checks on the isolated staging environment. Physical Android and iOS installation and reconnect behavior still need device verification.

The local Worker configuration declares `HYPERDRIVE`, `HYPERDRIVE_ADMIN`, `PRIVATE_STORAGE` and `AI` bindings, plus a cron trigger. Both Hyperdrive IDs are placeholders. Review `JWT_SECRET_KEY`, database connection bindings, trusted frontend origins, Turnstile settings and any explicitly authorized provider secrets in the staging secret store. `RESEND_API_KEY` and `EMAIL_FROM` are needed only if transactional delivery is separately enabled. Secret values were not inspected or recorded.

See [Operations Runbook](OPERATIONS_RUNBOOK.md) for backup and rollback procedures. Historical evidence in other release documents does not replace fresh staging verification.

## Remaining security and operational risks

- **High release risk** — tenant isolation and runtime role restrictions passed on local PostgreSQL. Neon grants, TLS, Hyperdrive identity and the deployed connection path still require separate verification.
- **High release risk** — private storage bindings, secret configuration and deployment rollback have not been verified on staging. Keep document access private and verify signed or authorized downloads before release.
- **Medium release risk** — worker scheduling, retry recovery, provider timeouts and alerts have local or fixture coverage. Their deployed behavior and monitoring remain unverified.
- **Medium release risk** — live agricultural sources, registry access, email delivery and payment/logistics integrations are outside the verified local workflow. Do not advertise them as operational until independently authorized and tested.

No production security claim follows from the local checks. Live provider and device tests remain explicitly unverified.
