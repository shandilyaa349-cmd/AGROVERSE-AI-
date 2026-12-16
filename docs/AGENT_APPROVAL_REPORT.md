# Agent approval and research automation

## Scope

The approval center at `/approvals` records the proposed content, requester, reviewer, decision and timestamps. Outreach decisions do not deliver messages. Editing a pending draft supersedes its previous proposal. MCP invocation requires a matching, one-use approval and a fresh schema check. Only locally reviewed, bounded read-only prospect search is enabled by the remote MCP policy. Unknown and write tools remain blocked.

Research monitors enqueue bounded local-first jobs through the existing PostgreSQL queue. A rule lock and an active-job check prevent duplicate runs. The worker records a source-linked snapshot on completion. Older dataset rows are retained for review and excluded from the current run's change comparison. Paused rules stop pending work when claimed. Failed or cancelled jobs can be retried while the monitor is active and quota is available.

## Configuration

Outreach delivery and external Gmail draft creation are disabled by default through `OUTREACH_DELIVERY_ENABLED=false` and remain disabled in development. There is no campaign sender or cold-calling automation. Any future authorized delivery still requires an exact draft review, recipient verification, opt-in and suppression checks. An ambiguous delivery consumes the approval and cannot be retried automatically.

The aggregate outreach report excludes draft details. External Gmail copying consumes the draft approval as well, so it cannot be reused for delivery. The current interface does not provide a re-approval workflow for a consumed draft.

Cloud providers remain disabled by default. In addition to the existing paid-provider and optional-integration switches, cloud synthesis needs an operator-supplied conservative token price in `ASK_CLOUD_MAX_USD_PER_1K_TOKENS` and a positive `ASK_MAX_ESTIMATED_COST_USD`. The estimate is a reservation, not a provider invoice. Keep the price at zero until a reviewed upper bound is configured.

TinyFish research requires a non-local policy and paid-provider opt-in. Search and fetch requests default to disallowing paid integrations. TinyFish billing is not estimated by the cloud token-cost meter.

## Integration verification

Built-in local plugin checks run without external credentials. Ollama checks its configured model list. MCP discovery checks the configured allowlisted endpoint when explicitly enabled. Other connectors show their configuration state without claiming a successful live probe. External integration configuration and lifecycle changes require an administrator or moderator. Revocation disables the instance, revokes grants and removes its stored credentials.

## Staging requirements and limitations

- Apply the new Alembic migration before serving the updated application.
- Run the durable scheduler or cron worker. Queued jobs require a worker to make progress.
- Verify Ollama and any explicitly authorized MCP endpoint in an isolated staging environment. Review discovered schemas and grant only approved tools. This change does not enable arbitrary MCP writes.
- Validate private dataset access, notification delivery and recovery with separate synthetic organizations in staging.
- Live cloud billing, external email delivery and provider-specific connection tests require separate authorization and configuration. No production resources or paid integrations were exercised here.
- The existing ASK research shortlist is stored as a private dataset, accessible from ASK Datasets. RFQ preparation opens an editable form and requires publication confirmation.

## Local verification

The isolated PostgreSQL suite passed 325 tests with 3 skipped. A subsequent targeted run passed 49 tests, including three new external-integration permission cases. Synthetic acceptance coverage passed the Indian basmati/UAE research, shortlist, draft and rejection workflow using mocked search and fetch sources. Approval tests also cover approval, superseded content, cross-organization denial, one-use consumption, monitor cancellation and retry. Frontend ESLint, TypeScript, auth tests and the Next.js production build passed. Backend Ruff passed. Provider connections and live cloud costs were not verified.

## Changed files

- Backend approval model, migration and API — `backend/app/models/agent_approval.py`, `backend/alembic/versions/c9d0e1f2a3b4_agent_approval_requests.py`, `backend/app/api/v1/agent_approvals.py`, `backend/app/services/agent_approvals.py`, model and router registration in `backend/app/models/__init__.py` and `backend/app/main.py`.
- Integration and outreach controls — `backend/app/api/v1/integrations.py`, `backend/app/api/v1/outreach.py`, `backend/app/schemas/outreach.py`, `backend/app/services/ask_mcp_bridge.py`.
- Research scheduling and limits — `backend/app/api/ask.py`, `backend/app/schemas/ask.py`, `backend/app/services/ask_dispatch.py`, `backend/app/services/ask_store.py`, `backend/app/services/monitor_scheduler.py`, `backend/app/services/tinyfish_research.py`, `backend/app/trade_ai/ask/orchestrator.py`, `backend/app/trade_ai/ask/schemas.py`, `backend/app/core/config.py`, `.env.example`.
- Frontend — `frontend/src/app/approvals/page.tsx`, `frontend/src/app/ask/page.tsx`, `frontend/src/app/outreach/page.tsx`, `frontend/src/components/MainShell.tsx`, `frontend/src/components/WorkspaceSidebar.tsx`, `frontend/src/components/ask/AskDrawers.tsx`, `AskJobProgress.tsx`, `AskResultsPane.tsx`, `frontend/src/lib/ask-api.ts`, `frontend/src/lib/ask-types.ts`.
- Regression tests — `backend/tests/test_agent_approval_controls.py`, `test_agent_research_acceptance.py`, `test_ask_api.py`, `test_integration_mcp_routes.py`, `test_outreach_section_c.py`, `test_tinyfish_research.py`.
