# Subscription and billing workspace

## Scope and safety

All plans and prices are founder-review drafts. Live payments, refunds, invoicing delivery and checkout are disabled. The only provider is an offline simulator. Simulation is available only when `APP_ENV` is `development` or `test` and `BILLING_SIMULATION_ENABLED=true`. Other environments omit prices and reject mutations. Paid simulated entitlements are not honored outside those environments.

The pricing page at `/pricing` shows draft INR and USD amounts in development. The organization billing workspace is at `/settings/billing`. The admin dashboard is at `/admin/revenue`. No external message is sent when an invitation or refund request is created.

## Plans and lifecycle

`backend/app/services/billing_plans.py` contains the draft plan catalog, in minor currency units. Annual prices equal ten monthly amounts. The currencies are independent hypotheses and are not live exchange rates. Free includes one seat, five accepted ASK jobs per UTC calendar month and 100 MiB storage. Pro Buyer and Pro Supplier include three seats, 50 jobs and 1 GiB. Enterprise defaults to ten seats, 500 jobs and 10 GiB and supports staff-configured contract overrides. All plans include marketplace, trade intelligence and CSV access. Pro adds XLSX dataset export.

Existing organizations are migrated with legacy allowance overrides to preserve existing capacity and XLSX access. New organizations start Free. Changing a plan replaces legacy overrides. The database seat guard uses the seat allowance snapshot recorded when a plan or contract is selected. Adjust existing subscriptions explicitly if plan limits change.

Simulated plan changes take effect immediately. Downgrades are rejected if current seats, storage or monthly research exceed the target. A 14-day trial is available once per organization. Cancellation stops renewal at the recorded period end. Expired trials and canceled periods fall back to Free. Expired paid periods become past due without automatic collection. Existing data is retained. An organization with excess seats after an expiry must remove seats before adding more.

## Metering and permissions

Each accepted ASK job reserves one usage unit in the same transaction as the job. Retries of the same job reuse the reservation. Scheduled research uses the same reservation path. A PostgreSQL advisory lock serializes changes and usage per organization. The existing daily safety cap remains in force. ASK document processing is counted separately. Storage is measured using the existing private-file quota and guarded on uploads. The membership insert trigger prevents seat allocations beyond the plan allowance.

Billing managers are primary organization members or administrators, excluding moderators. Members may view their organization’s plan summary. Invoice downloads, seat management and plan changes require billing-manager permission. Staff-only contract, refund review and revenue endpoints require the existing admin role. Invitations use short-lived, single-use tokens bound to the intended email. Tokens are displayed once for manual delivery. Organization switching verifies membership before issuing a new session.

## API

All routes are under `/api/v1/billing`. Mutating billing actions require an `Idempotency-Key` except invitation acceptance and organization switching.

| Method and path | Purpose |
| --- | --- |
| GET `/plans` | Draft plan catalog, with prices only in preview |
| GET `/subscription` | Organization plan, entitlements and usage |
| POST `/subscription/plan`, `/subscription/trial`, `/subscription/cancel` | Simulated lifecycle |
| GET `/invoices`, `/invoices/{id}/download` | Authorized invoice history and JSON records |
| POST `/refund-requests` | Request review without issuing a refund |
| GET `/seats`, POST `/seats/invitations`, POST `/seats/accept`, DELETE `/seats/{id}` | Seat management |
| GET `/organizations`, POST `/organizations/{id}/switch` | Authorized workspace switching |
| POST `/admin/organizations/{id}/contract`, `/manual-invoice` | Simulated contract and invoice draft |
| POST `/admin/organizations/{id}/refund-requests/{id}/review` | Record a review decision |
| GET `/admin/revenue` | Aggregate revenue view |
| POST `/webhooks/simulator` | Verify a signed synthetic event |

The simulator requires `BILLING_SIMULATION_WEBHOOK_SECRET` of at least 32 characters, stored in the server environment. Sign the exact body as HMAC-SHA256 of `timestamp + "." + body`. Send the hex signature in `X-Billing-Signature` and Unix seconds in `X-Billing-Timestamp`. Events outside five minutes, altered duplicate IDs and unknown references are rejected. Lower sequences are recorded as ignored. This is a local test protocol and does not implement Stripe or Razorpay signatures.

## Revenue calculations

Simulated MRR is the current draft recurring price in each currency, with annual prices divided by 12. ARR is MRR times 12. Custom contract amounts require a separate reviewed pricing model. Actual receipts sum non-simulated paid invoices by currency. Trial conversion counts organizations with a paid plan change after their first trial. Cancellation requests are counted separately. Churn requires a historical starting cohort and remains unavailable. Estimated margin is available for USD-only draft recurring revenue when monthly provider costs are recorded and `BILLING_MONTHLY_DIRECT_COST_USD` is configured. It uses the full configured monthly direct cost and month-to-date recorded provider costs, so it is a planning estimate. Provider costs are shown by their recorded estimation flag.

## Provider review and launch gates

[Razorpay Subscriptions](https://razorpay.com/docs/payments/subscriptions/) documents recurring plans and webhooks, including India availability. International recurring acceptance depends on merchant eligibility and supported methods. [Razorpay webhook validation](https://razorpay.com/docs/webhooks/validate-test/) covers signature and ordering concerns. [Stripe Billing](https://docs.stripe.com/billing/subscriptions/overview) documents subscription lifecycle and [Stripe webhooks](https://docs.stripe.com/webhooks) describes event delivery. Confirm merchant onboarding, country, currency and recurring mandate eligibility before choosing either provider.

Before live billing, obtain founder approval for prices, limits, cancellation and refund policies. Qualified tax and legal advisers must review GST, place of supply, invoice numbering, required tax identifiers, currency conversion and applicable jurisdictions. Simulated JSON records are not tax invoices. Add a separately reviewed provider adapter, verified provider-native signatures, reconciliation, consent, accounting, dispute handling and monitoring. Keep live credentials and payment operations disabled until explicitly authorized.

## Local verification

Run `backend/.venv/Scripts/python.exe scripts/run_billing_checks.py` from the repository root. The runner requires local PostgreSQL on port 5439 and creates and drops a uniquely named test database. It applies migrations, seeds synthetic fixtures and runs the billing tests. Migration downgrade drops billing history and is unsuitable for a populated deployment without a verified backup.

Workspace roles, shared resources and approval rules are documented in [Enterprise workspaces](ENTERPRISE_WORKSPACE.md).
