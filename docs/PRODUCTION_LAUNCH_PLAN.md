# Production launch plan

## Decision

**NO-GO for public production launch.** Local implementation and test evidence cannot establish a live deployment. No production resources, customer data, DNS, email delivery, campaigns or paid services were accessed or changed in this preparation.

## Positioning

AGROVERSE AI is an agricultural trade intelligence and B2B sourcing workspace. Buyers can explore listings, shortlist suppliers and compare quotations. Suppliers can present commodities, review relevant RFQs and submit quotations. ASK organizes research and evidence where sources are available. Verification describes specific reviewed evidence and dates. It does not guarantee stock, price, delivery or counterparty intent.

The India–UAE basmati rice journey is a useful **synthetic demonstration**. Label sample records and distinguish published trade statistics from company claims. Live payments, escrow, customs filing, freight booking and carrier tracking remain disabled. Shipment milestones are entered manually.

## Release gates

| Gate | Evidence required | Status |
|---|---|---|
| Core marketplace, RFQ, quote, order and ASK | Local regression and synthetic end-to-end tests, then isolated staging acceptance | Local evidence below, staging unverified |
| Infrastructure | Isolated database, private storage, verified TLS, working frontend/API and durable scheduler | BLOCKED pending authorized staging |
| Security | Tenant isolation, RLS, secrets, auth, file access and approval tests on staging | Local tests alone insufficient |
| Privacy and legal | Approved operator identity, notices, terms, retention, rights handling and jurisdiction review | BLOCKED pending qualified review |
| Support | Named staff, private queue, escalation, response targets and coverage | BLOCKED pending staffing |
| Account recovery | Approved transactional delivery, verified sending domain and recovery test | BLOCKED pending provider approval and staging verification |
| Search | Approved domain, production-only indexing configuration and metadata review | BLOCKED pending domain approval |
| Operations | Monitoring, alert routing, backups, restore rehearsal, rollback owner and incident exercise | BLOCKED pending staging evidence |
| Commercial | Approved offer, terms and pricing decision | Unpublished, billing disabled |

## SEO release controls

Public metadata, canonical URLs, Open Graph, robots and sitemap use explicit build-time settings. Keep `NEXT_PUBLIC_DEPLOYMENT_ENV` set to `staging` and `NEXT_PUBLIC_SEARCH_INDEXING` set to `disabled` for staging. The default is no indexing. Only after domain approval set `NEXT_PUBLIC_SITE_URL` to the real HTTPS origin, `NEXT_PUBLIC_DEPLOYMENT_ENV=production` and `NEXT_PUBLIC_SEARCH_INDEXING=enabled`, then rebuild and inspect the actual responses. Keep staging behind access control. Robots directives do not secure private data.

Only public informational routes appear in the sitemap. Public listing metadata is generated from unauthenticated public API responses and falls back to noindex for unavailable, demo or unapproved company records. Private workspace routes inherit noindex. Review public listings and metadata for accuracy before enabling indexing. Structured data is limited to the website identity.

References include [Next.js metadata](https://nextjs.org/docs/app/getting-started/metadata-and-og-images), [Google noindex guidance](https://developers.google.com/search/docs/crawling-indexing/block-indexing), and [canonical guidance](https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls).

## Business readiness

Evaluate a free discovery tier with optional paid organization workspaces, seat-based subscriptions, and separately priced research usage. A transaction fee requires a reliable agreed-order attribution and payment/legal review. Assess cost per active organization, research provider cost, support workload, churn and conversion in beta. No price, subscription checkout or payment collection is published or enabled. Obtain commercial approval before a pricing page or billing integration.

## Privacy and terms review

The public privacy information page describes existing controls. Draft policy material is in [LAUNCH_POLICY_DRAFTS.md](LAUNCH_POLICY_DRAFTS.md) and requires qualified review. Establish applicable jurisdictions, legal bases, retention, processor agreements, cross-border transfers and rights-handling ownership. Review India’s [MeitY publications](https://www.meity.gov.in/documents/act-and-policies) and the [European Commission guidance](https://commission.europa.eu/law/law-topic/data-protection/information-business-and-organisations/application-gdpr_en) with counsel. Applicability and commencement require a jurisdiction-specific determination.

## Support checklist

- Assign a support owner and backup. Monitor the administrator support queue and document response targets before inviting users.
- Triage account recovery, marketplace disputes, verification and privacy requests separately. Verify identity through approved procedures before disclosing account data.
- Keep support replies in the private workspace. Escalate security incidents to the incident owner and privacy requests to the privacy owner.
- Never request passwords, tokens or sensitive documents in the support form. Verify retention and deletion procedures with counsel.

## Measurement

Optional events are recorded only after analytics consent. Track registration completion, onboarding completion, shortlist saves, completed research and existing RFQ/quotation events. Payloads exclude message text, documents, contacts and job identifiers. Use aggregate counts to assess activation and workflow adoption. Browser events are best effort, can be blocked or duplicated across sessions, and exclude users without consent. Counts do not establish unique-user conversion or attribution. Agree retention and reporting thresholds before launch.

## Phased launch

1. **Internal testing** uses synthetic organizations and the full India–UAE rice journey. Resolve critical failures and record evidence.
2. **Private beta** requires separate authorization and a small approved cohort. Collect structured feedback through the private queue. Review security, support and reliability daily.
3. **Limited public launch** requires owner approval of every release gate. Enable registration and indexing only after approval. Watch errors, queue age, authentication failures and support volume.
4. **Growth** improves commodity education and acquisition measurement after review. Campaigns and invitations require separate authorization.

## Incident and rollback checklist

- Name the incident commander, application owner, database owner and support/privacy contacts before release.
- Capture request IDs and redacted health/queue signals. Pause onboarding or affected integrations if risk warrants it.
- Roll back to a known compatible application version after checking schema compatibility. Stop writers before any approved database recovery. Restore to an isolated branch and validate grants and tenant isolation.
- Verify health, readiness, auth, private files and the synthetic trade journey. Record the incident, communications and follow-up actions.

## Acceptance after authorized staging

- Register buyer and supplier, complete onboarding, search rice and review evidence scope.
- Run ASK with citations, shortlist a supplier, publish an RFQ, submit and accept a quotation, and record a manual order milestone.
- Verify another organization cannot access private records or support tickets. Test mobile navigation, offline behavior and recovery.
- Verify support review, privacy export/deletion, consent withdrawal, noindex on staging, backup restoration and rollback.
- Record versions, timestamps, test results and owners. No invitations or campaigns are authorized by this plan.

## Implementation inventory

- Public experience and SEO — `frontend/src/app/page.tsx`, `app/layout.tsx`, `app/robots.ts`, `app/sitemap.ts`, public resource pages under `app/{about,faq,help,contact,privacy-policy}`, listing layouts under `app/{categories,products,suppliers,buyers,companies}`, `lib/seo.ts`, and `public/agroverse-social.jpg`.
- Customer guidance and support — `frontend/src/components/{HomePageContent,PublicInfo,HelpCenter,SupportDesk,Navbar,MobileNavigation,Footer}.tsx`, `app/admin/support/page.tsx`, `app/auth/recovery/page.tsx`, and the admin navigation.
- Support API and privacy — `backend/app/api/v1/support.py`, `platform.py`, `backend/app/models/support.py`, model and router registration, and migration `9a1c2d3e4f50_support_requests.py`.
- Consent-based events — frontend analytics and registration, onboarding, product, finder and ASK save/completion handlers, plus `backend/app/schemas/compliance.py`.
- Verification and configuration — `backend/tests/test_launch_support.py`, `frontend/src/lib/seo.test.ts`, `tests/e2e/specs/{launch-public,launch-onboarding}.spec.ts`, `frontend/.env.local.example`, `frontend/.gitignore`, and release gate/blocker documents.

## Local verification, 2026-12-16

- Frontend authentication, safe-return and SEO unit tests passed, 5 tests.
- Browser checks passed for authentication and recovery, responsive layouts at 375, 768 and 1440 pixels, public help and noindex behavior, and mobile registration through onboarding, 7 tests total. Chromium ran against local synthetic data.
- The synthetic India–UAE sourcing acceptance journey passed in Chromium, including document citations, shortlist, RFQ, quotations, order, manual milestone and cross-organization denial.
- Private support, administrator review, rate limits, privacy export/deletion and analytics event validation passed, 2 backend tests.
- The new support migration passed a local downgrade and re-upgrade. The runtime role was confirmed non-superuser with NOBYPASSRLS.
- Backend Ruff and frontend lint, type checking and the Next.js production build passed locally.
- The full isolated PostgreSQL regression run reported 356 passed and 3 skipped. Two skips require authorized isolated Neon configuration and one requires paid TinyFish staging authorization. The run used `python scripts/run_isolated_qa.py -m pytest -vv --maxfail=1 --tb=short -o faulthandler_timeout=180` from the repository root. The diagnostic timeout printed a stack during the slow secret scan, which completed successfully.
- An earlier run was interrupted during the long secret scan after showing a failure. Its diagnostic was unavailable. The subsequent full run completed successfully.
- The final privacy deletion adjustment was checked separately with the focused support tests after the full run had started.
- The last recovery error-message layout and shortlist event wiring were covered by the final frontend lint, type check and build. The browser runs preceded those small changes.
- Cloudflare/Vinext rendering of metadata, robots and sitemap remains unverified. Verify the deployed staging responses and access controls before approving any indexing.
