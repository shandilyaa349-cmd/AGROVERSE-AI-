# Admin operations

The signed-in `/admin` workspace provides platform operations for the admin role and retains the existing moderation workspace for admins and moderators. All new platform endpoints require an admin role on the server. Moderation remains restricted to the existing reviewer roles. No private research prompts, document contents or provider credentials are returned by the operations endpoints.

## Data and controls

- Overview totals come from database records. Business totals and daily trends exclude demo records. Daily buckets use UTC and the selected date range is inclusive, up to 366 days. Country activity describes organization registrations, and commodity activity counts listings created in the period. These are platform measures, not trade volumes.
- Optional analytics events are counted only when consent was recorded. Operational record counts are independent of optional telemetry. Usage costs are estimates from recorded usage and may be incomplete.
- Users, companies, jobs, audit events and moderation queues are paginated. Admins can deactivate ordinary accounts with a reason and confirmation. Deactivation revokes refresh tokens. Privileged accounts and the acting account cannot be changed through this control.
- Company verification reflects reviewed evidence and its expiry. Private evidence remains in the existing authorized review and download flow. Moderation decisions and quality reviews use the existing review endpoints.
- Local failed ASK jobs can be retried within the organization's quota when paid providers are disabled. Only queued local jobs can be cancelled here. Managed monitor and external research jobs must be handled in their owning workspace.
- The audit view exposes event identity, actor, target and time. PostgreSQL blocks audit updates and deletes for runtime access. A database owner can perform explicitly authorized retention maintenance with `SET LOCAL app.audit_maintenance = 'true'` in a transaction. This is a privileged maintenance operation and should be independently recorded.

## Health and alerts

The health snapshot checks database connectivity, local storage permissions, queue counts, recorded integration status and, when configured on loopback, Ollama availability. Remote storage and remote models are marked unverified. Integration status reflects the last recorded state and does not establish live connectivity. A database outage prevents the dashboard from recording or displaying database-backed alerts.

The scheduler and the admin refresh action evaluate grouped alerts for jobs waiting over 15 minutes, failures within 24 hours, degraded or failed enabled integrations, local storage failure and unavailable local models. Acknowledgement records the actor and time. A resolved condition becomes active again without its previous acknowledgement when it recurs. Configure external uptime monitoring separately for API or database outages.

## Local verification

Apply the Alembic migration before starting the updated application. Use `scripts/run_isolated_qa.py` for tests against a disposable loopback PostgreSQL database. The script disables paid providers and uses temporary local storage. Test staging with authorized accounts, actual scheduler configuration and infrastructure monitoring before relying on operational alerts.
