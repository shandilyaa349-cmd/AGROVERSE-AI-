# Support and customer success workspace

## Customer experience

- `/help` provides searchable, categorized published articles and a support assistant. The assistant retrieves a matching public article and links to it. It does not call an external model or invent an answer when no match is found.
- `/help/{slug}` shows the article and lets signed-in users mark it helpful or unhelpful.
- `/contact` lets signed-in users create private requests, report bugs or feature requests, optionally rate their experience, attach screenshots, reply, resolve and reopen requests. Screenshots are limited to three PNG/JPEG files of at most 2 MB each. Users can opt out of support-update in-app notifications.
- The help page shows role-specific onboarding steps calculated from existing organization records. Contextual help links lead to relevant guides.
- `/admin/support` is restricted to administrators. Staff can filter and assign requests, reply, add staff-only notes, change status and priority, review aggregate metrics, and edit draft or published knowledge articles with revision history.

## Access and privacy

The API checks the current authenticated membership for staff actions. Customers can access only requests belonging to their user and organization. PostgreSQL RLS additionally limits access to requests, messages and attachments. Internal messages are excluded from customer responses and privacy exports. Staff access is explicitly scoped in the authorized admin endpoints. Published public articles are the only articles available to anonymous search and the assistant.

Attachments use the configured private storage backend and authenticated download endpoints. Uploads are checked by the existing storage validation layer. Account deletion removes support attachments before deleting the associated records. Storage and database operations are not atomic, so investigate and retry a failed deletion; apply the deployment's backup and retention policies separately. Avoid adding sensitive content to tickets or screenshots unnecessarily.

In-app updates contain a generic message and a link. Email delivery is not used by this workflow. The support analytics endpoint returns aggregate counts and averages without ticket text. Overdue means an active request has no first staff response after 4, 12, 24 or 48 hours for urgent, high, normal or low priority respectively. These thresholds are operational defaults, not a service guarantee.

## Knowledge and operations

Migration `c1d2e3f4a5b6` seeds 12 initial articles across nine categories and preserves legacy replies as messages. Have product and support owners review the initial articles before public release. Editors currently use the existing administrator role. Retrieval uses a small keyword ranking of published public articles and returns one article; it has no generative synthesis or conversation memory. Article usefulness is recorded only for signed-in users.

Apply migrations through the existing migration role. The migration downgrade drops the new support tables and loses message, attachment metadata, article, vote and preference history. Take and verify a backup before any downgrade and reconcile private storage separately. Existing deployments are not migrated by the local test script.

## Local verification

From the repository root, use the backend virtual environment to run `scripts/run_support_checks.py`. It requires local PostgreSQL on port 5439 and a role permitted to create a disposable test database. It creates, migrates, seeds, tests and drops only its uniquely named database. It uses temporary local attachment storage and synthetic accounts. The browser check `node scripts/check_support_browser.mjs` uses a local QA Next.js build and mocked API responses. It requires Playwright and the Edge browser channel.

Before staging release, verify the actual private storage backend, runtime database role and RLS grants, admin provisioning, notification preferences, support staffing and retention policy. Test the full workflow on staging with synthetic accounts and real API connectivity. No live email or paid provider is required.
