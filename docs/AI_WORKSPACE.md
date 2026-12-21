# AI Workspace

Open [AI Workspace](http://localhost:3001/ai-workspace) after signing in. The workspace is also linked from the signed-in sidebar, ASK composer and Trade Intelligence.

## Local setup

From PowerShell in the repository root, run `./scripts/start_preview.ps1`. The script prepares the loopback PostgreSQL database, runs Alembic migrations, starts the ASK worker and starts the frontend and API on ports 3001 and 8001. It requires the existing local PostgreSQL installation and virtual environment. If an older preview is already running, stop its frontend, API and ASK worker before restarting so they load the new code. Preserve PostgreSQL data.

Use [Settings → AI Providers](http://localhost:3001/settings/ai-providers) to configure and test Ollama or an authorized cloud provider. The default workspace policy is local-only. Cloud use requires an available model, explicit per-request consent, a budget and the existing server-side routing policy. Provider keys remain server-side. Public web research is separately opt-in and requires the existing search configuration. No provider or model is automatically downloaded.

## Architecture

- `/ai-workspace` contains the overview, agents, workflows, templates, task history, reports and schedules.
- Definitions are declarative, versioned and limited to reviewed step types. Built-in definitions can be copied and edited. Favorites are personal. Organization sharing requires the existing sharing permission.
- A run pins its definition and inputs. The worker advances one step at a time using PostgreSQL row locks and the existing durable ASK queue. Each research step reserves existing research quota. Steps have a configured wall-clock limit and up to eight steps can be configured. Waiting for a reviewer does not consume a research step's time limit.
- The worker rechecks active membership, tool permissions and record access before claiming workspace jobs. The worker's existing lease and retry controls handle interruptions. A repeated request key returns the original run only when its contents match.
- Document, shipment, quotation and selected-listing analysis stays local. Public web research requires separate consent and receives only the commodity, origin, destination and quantity fields. Other instructions and private records are excluded from search queries. Cloud destinations require explicit consent and server policy approval.
- Completed reports are private by default. An authorized owner can share a report with the organization or revoke access. Reports involving private documents, shipments, quotations or selected listings cannot be shared through this control. Markdown downloads require authorization.
- RFQ drafting prepares fields for the existing RFQ composer. The review step creates a content-bound request for a different authorized reviewer in the approval center. Approval never publishes an RFQ or sends a message.
- The workspace cannot send messages, share private documents, enable integrations or change provider configuration. Those actions require their existing authorized controls. The workspace approval step reviews RFQ drafts only.
- Schedules use saved local-only definitions. One-time and recurring schedules can be paused, resumed or deleted. A changed definition pauses the schedule until it is reviewed and recreated. A unique execution key prevents duplicate scheduled runs.

## API

All routes are under `/api/v1/ai-workspace` and require authenticated organization access.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/overview` | Recent conversations, tasks and shared reports |
| GET, POST | `/definitions` | List or create definitions |
| PUT | `/definitions/{id}` | Update an owned definition with its current version |
| GET | `/definitions/{id}/history` | Read owned revision history |
| PUT | `/favorites/{ref}` | Toggle a personal favorite |
| POST | `/runs` | Queue a run with an `Idempotency-Key` header |
| GET | `/runs/{id}` | Read authorized task state and actual events |
| POST | `/runs/{id}/cancel`, `/retry` | Cancel or create a new retry with a new key |
| POST | `/runs/{id}/save-report` | Save, share or unshare a completed report |
| GET | `/runs/{id}/report` | Download an authorized Markdown report |
| GET, POST | `/schedules` | List or create local-only schedules |
| PATCH, DELETE | `/schedules/{id}` | Pause, resume or delete a schedule |

## Limits and verification

Live discovery depends on configured search sources and available evidence. A completed task can contain gaps or deterministic output when a model is unavailable. Source and retrieval dates are shown when recorded. The workspace does not publish, send email, run arbitrary MCP tools or automatically grant cloud access. Scheduled cloud inference is disabled. The overview currently displays the latest 100 personal tasks and 50 shared reports, and definitions and schedules are capped at 200 and 100 respectively. Live provider and staging verification require separately authorized credentials and infrastructure.

Run isolated tests from the repository root with `./backend/.venv/Scripts/python.exe scripts/run_isolated_qa.py -m pytest -q tests/test_ai_workspace.py`. The script creates and removes a disposable loopback PostgreSQL database and disables paid providers. Run frontend lint, TypeScript, auth tests and the build from `frontend` using the repository's installed Node dependencies.

## Local verification

On 2026-12-18, the isolated workspace, ASK, security, document, approval, scheduler and trade regression suite passed 87 tests. The focused Ruff checks passed. Frontend ESLint, TypeScript, two auth tests and the Next.js production build passed. Two Chromium tests passed using synthetic API responses, including mobile navigation and report saving. The local API readiness and frontend proxy returned healthy responses, and `/ai-workspace` returned HTTP 200.

These checks do not establish live cloud-model inference or live company discovery. The local preview detected an Ollama model, but no live inference quality test was performed.
