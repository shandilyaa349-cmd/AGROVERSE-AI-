# AGROVERSE AI site review · 12 December 2026

[Public site](https://frontend.shandilyaa349.workers.dev) · [Local preview](http://127.0.0.1:3164) · [Local API readiness](http://127.0.0.1:8164/ready)

**Status** — Changes are in the local staging checkout. The existing Cloudflare site still runs its previous build. No production deploy, external messages, live account actions or DNS changes were made. Tests used a separate loopback server pair to leave ports 3001 and 8001 available to the existing processes.

## Local follow-up · 13 December 2026

Open [AGROVERSE AI on localhost](http://localhost:3164) and [API readiness](http://localhost:8164/ready). After a restart, run `.\scripts\start_preview.ps1` in PowerShell from the repository root. It uses this machine's existing PostgreSQL installation, Python environment and installed frontend dependencies.

1. PostgreSQL had shut down unexpectedly and all preview services were offline. PostgreSQL recovered the existing data. The launcher now waits up to three minutes for startup, keeps logs outside the cluster and checks the database host before migration. It starts FastAPI, the ASK worker and Next.js. Repeating the command reused the healthy processes.
2. The API accepted browser preflight requests from both loopback names on port 3164 and rejected an unrelated origin. The readiness endpoint confirmed both database connections. Email goes to the local inbox. ASK can read public trade sources.
3. The first full browser run passed 32 tests and timed out on ASK because the job worker was missing. With the worker running, the same ASK workflow completed in 16.8 seconds. All 33 Playwright tests passed on the second run. Eleven marketplace tests use intercepted fixtures.
4. A separate synthetic buyer used the local recovery inbox, reset the password, signed back in from a product, opened an inquiry and saw the reply after refreshing. The form blocks duplicate submissions and clears both sensitive fields after a successful reset.
5. The Next.js build, frontend lint, two authentication tests and backend Ruff passed. The backend suite recorded 250 passes, four skips and 21 warnings. The 22 routes returned HTTP 200 and the 66 viewport checks found no document overflow, broken images or captured browser errors.
6. Next.js now optimizes the hero and catalogue images. On a 375 px screen the browser downloaded 99,774 and 133,340 bytes respectively, down from 5,071,618 bytes combined. At 1440 px it downloaded 153,126 and 133,340 bytes. The first mobile load took 2.87 seconds including image processing. A subsequent desktop load took 0.43 seconds. These runs had different cache conditions.
7. Across five local requests per endpoint, median times were 24 ms for rice search, 11 ms for a demo company profile and 28 ms for its listings. The hosted API and cloud image delivery need separate measurements.

### Follow-up on the four skipped tests

On 13 December the three affected test files ran again with eight passes, one skip and no failures. This was a targeted rerun following the full backend run above.

- The shared rate limiter passed against local PostgreSQL using the configured loopback connection.
- Both Neon checks passed on the temporary schema-only branch `agroverse-qa-20261213` with a fresh database, migrations through `f4b5c6d7e8f9` and two synthetic tenants. The runtime role received SELECT on products and the migration version table for the checks. Each tenant could see its own pending product and could not read the other's. The test verified the client TLS socket for both roles. The database-side SSL flag was false, so this result covers the client-to-Neon connection only.
- The branch expires on 14 December at 00:52 IST. The two Neon checks require explicit isolated database connections and tenant IDs on subsequent runs.
- The paid TinyFish lifecycle test still requires a backend API key. The simulated client tests passed. No paid request was made.

The following sections record the original 12 December review. Cloud release work remains open.

## Problems and repairs in order of impact

| Step | Problem and evidence | Change and local verification |
| --- | --- | --- |
| 1 | On a public product, clicking “Sign In to Send Inquiry” with an empty message triggered field validation and left the visitor on the same page. | Signed-out visitors get a link. Login accepts only a marketplace detail return path and goes back to the inquiry form. Verified on product and company fixtures and on a local demo product with the real API. |
| 2 | Company profiles lacked a direct inquiry flow. Requests must identify the correct counterparty. | Added the shared form with buyer and supplier handling, self-contact protection and a pending submission state. Verified supplier-to-buyer and buyer-to-supplier requests and owner access to pending profiles. |
| 3 | The inbox could select a different conversation, display a stale response or carry a draft across threads. Stored notifications used a missing route. | Use the thread ID from the URL, isolate each conversation’s state, and cancel old requests. Updated new and legacy notification links. Tested delayed responses, browser history, refresh and separate drafts. |
| 4 | A valid 220-character subject plus the notification prefix could overflow a 200-character database column. | Bound the notification title and kept the full subject. PostgreSQL integration assertions cover creation, reply, notification links on both sides and third-party denial. |
| 5 | One public company page took 4.59 s for the profile followed by 6.38 s for listings. A global results page could omit that company’s products. | Request the profile and company-filtered listings concurrently. Added API filtering and pagination, reused the company join and kept listing errors separate from the profile. Verified matching and unrelated company IDs. Deploy the API before the frontend. |
| 6 | A public rice search took 9.13 s in one sample. Typing “basmati rice” locally triggered 12 filtered calls. The single-result label used the plural. | Search waits 250 ms for a pause and cancels superseded requests. The same typing sequence sent one filtered call. Corrected singular wording, directory city search and pagination reset. Cloud response time still needs measurement after release. |
| 7 | Homepage sections shared a failure path, so a catalogue error could hide suppliers. | Isolated requests, error messages and retries. A simulated HTTP 503 left the supplier card visible. |
| 8 | The mobile menu stayed open on Escape and had no scroll limit for short screens. Links over the hero photo and field hints were hard to read. | Added scrolling, Escape dismissal and focus restoration. Increased contrast and checked the 375 px screenshots. Tested a 375 × 350 viewport. |
| 9 | Public authentication screens showed development guidance. Recovery and inquiry requests lacked challenge handling. | Removed developer-facing text, added challenge handling and explained service failures. A separate build used a simulated Turnstile widget. Real bot protection and email delivery remain unverified. |

## Checks

- ECC browser QA inspected the public site without submitting forms. Elephant-Goldfish review identified additional authenticated-profile, notification-length and thread-state cases addressed above.
- All 22 routes returned HTTP 200 in both sweeps. At widths of 375, 768 and 1440 pixels, the local sweep detected no horizontal document overflow, failed image loads or browser console errors.
- The public and local route sweeps covered home, product search, suppliers, buyers, categories, RFQs, trade intelligence, Ask, login, registration, recovery, outreach, orders, verification, privacy, offline, dashboard, notifications, inquiries, admin and two detail pages. Restricted pages were checked in the signed-out state. A successful HTTP status alone does not verify a protected workflow.
- The production-mode Next.js build, frontend lint, two auth tests, backend Ruff and two focused PostgreSQL workflows passed. The marketplace Playwright spec passed 11 tests using intercepted API fixtures. The full repository suite was not run.
- A separate browser run registered a synthetic local buyer, opened a demo listing, signed in, created an inquiry, matched the returned thread ID to the URL, replied and checked persistence after reloading. External network requests were blocked in this flow.

## Remaining release work

1. The deployed API reported development mode and the challenge secret was absent from the Worker bindings. The sampled staging origin received HTTP 400 on CORS preflight. Provision an isolated staging API and database, configure the allowed HTTPS origin and real challenge keys, and verify preflight, readiness, recovery and access controls. See [external blockers](EXTERNAL_BLOCKERS.md).
2. The [Amplify instructions](https://docs.aws.amazon.com/amplify/latest/userguide/deploy-with-ai-agents.md) require working AWS credentials. The previous CLI authorization expired. The named profile was absent and the default profile returned no credentials. The [frontend configuration](../frontend/amplify.jsonc) is local. No Amplify app or preview URL was created.
3. After sign-in and staging setup, build the preview with the staging API URL and public site key. Keep secrets server-side. Verify the final preview origin against the staging API. Repeat the checks above before any public release.
4. The public hero PNG measured 2,584,703 bytes. Evaluate a compressed asset on staging and measure cold page loads and API latency again. The timings above are individual observations.
