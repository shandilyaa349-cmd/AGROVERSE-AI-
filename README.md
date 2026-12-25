<div align="center">

# 🌾 AGROVERSE AI

### Agricultural trade intelligence & B2B sourcing workspace

Discover agricultural products, research trade evidence, and coordinate sourcing requests.

**Next.js · TypeScript · FastAPI · PostgreSQL**

[Explore the app](#explore-the-app) · [Walkthrough](docs/readme-media/walkthrough.mp4) · [Local setup](#local-development-setup-windows-powershell) · [Limitations](#current-limitations-and-known-issues)

</div>

## Explore the app

![AGROVERSE AI marketplace homepage](docs/readme-media/home.png)

AGROVERSE AI helps agricultural buyers discover suppliers, examine trade evidence, and coordinate requests for quotation. Suppliers can present listings and respond to sourcing requests.

[Watch the 20-second captioned app walkthrough](docs/readme-media/walkthrough.mp4). The video uses local demonstration screenshots.

| Marketplace search | ASK research |
| --- | --- |
| ![Product search](docs/readme-media/search.png) | ![ASK workspace](docs/readme-media/ask.png) |
| Filter agricultural products and review listing details. | Ask trade questions and inspect available evidence. |

### How a sourcing journey works

1. Browse products and filter by commodity or origin.
2. Use ASK to research a question and review its sources.
3. Open RFQ to specify quantity, destination and requirements.
4. Review supplier quotations and record agreed trade milestones.

![RFQ workspace](docs/readme-media/rfq.png)

The screenshots illustrate local demo workflows. Live payments and customs processing are outside the current scope.

### Workflow at a glance

```mermaid
flowchart LR
    A[Discover products] --> B[Review ASK evidence]
    B --> C[Prepare RFQ]
    C --> D[Review quotations]
    D --> E[Record agreed milestones]
```

### Further reading

- [Trade workflow](docs/TRADE_WORKFLOW.md)
- [Security and privacy](docs/SECURITY_PRIVACY.md)
- [Agricultural source registry](docs/AGRICULTURAL_SOURCE_REGISTRY.md)
- [Local demo script](docs/investor/DEMO_SCRIPT.md)

## Current limitations and known issues

- Live payments, escrow, customs and carrier integrations are disabled. Order and shipment milestones require manual updates.
- ASK can return incomplete or conflicting evidence. Review citations and verify important claims before acting.
- Local AI quality and response times depend on the configured model and hardware. Provider availability can affect results.
- Research allowances and request rate limits can return HTTP 429 during rapid use.
- External staging integrations, production performance and release approvals still require verification. See the [release gates](docs/RELEASE_GATES.md) and [production readiness](docs/PRODUCTION_READINESS.md).
- Screenshots and the walkthrough use local demonstration data. They do not establish production readiness.

## Core Scope & Guardrails

- **Strict Agriculture-Only Marketplace:** Enforces agricultural categories (`grains`, `rice`, `pulses`, `spices`, `fruits`, `vegetables`, `oilseeds`, `nuts`, `seeds`, `other_agricultural_produce`) and HS code prefixes server-side (HTTP `422` for non-agricultural goods).
- **No Fake Payments / Escrow / Customs:** Agreed order records and shipment/document milestones track manual trade status only; live payment processing, escrow, freight, and customs APIs are explicitly disabled (`is_live_payment_enabled = false`).
- **Authorized Data & Human-Approved Outreach:** Distinguishes aggregate statistics (UN Comtrade, FAOSTAT, APEDA, DGFT) from opt-in contacts. Outreach drafts require explicit per-draft human approval before dispatch.
- **Isolated Demo Data:** Seeded demo fixtures carry `is_demo = true` and a visible `[DEMO]` badge.

## Local Development Setup (Windows PowerShell)

### 1. Prerequisites
- Python 3.12+
- PostgreSQL 16 (or Docker Desktop for `docker compose up`)
- Node.js 20+ (for `frontend/`)
- Optional: Ollama (`ollama serve`) for local LLM enrichment (all core flows work with zero API keys via deterministic fallback).

### 2. PostgreSQL 16 (Local Development Cluster on Port 5439)

```powershell
D:\pgsql16\bin\initdb.exe -D "d:\AGO AI\.local-pgdata" -U agro_admin -A trust -E UTF8 --locale=C
Add-Content -Path "d:\AGO AI\.local-pgdata\postgresql.conf" -Value "`nport = 5439`nlisten_addresses = '127.0.0.1'`n"
D:\pgsql16\bin\postgres.exe -D "d:\AGO AI\.local-pgdata"
```

Create the non-superuser `NOBYPASSRLS` runtime role and database:

```powershell
D:\pgsql16\bin\psql.exe -h 127.0.0.1 -p 5439 -U agro_admin -d postgres -c "CREATE ROLE agroverse WITH LOGIN PASSWORD 'agroverse_dev_pass' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
D:\pgsql16\bin\psql.exe -h 127.0.0.1 -p 5439 -U agro_admin -d postgres -c "CREATE DATABASE agroverse_db OWNER agro_admin;"
D:\pgsql16\bin\psql.exe -h 127.0.0.1 -p 5439 -U agro_admin -d agroverse_db -c "GRANT ALL PRIVILEGES ON DATABASE agroverse_db TO agroverse; GRANT USAGE, CREATE ON SCHEMA public TO agroverse;"
```

### 3. Backend (FastAPI + Alembic, Local Port 8001)

```powershell
cd "d:\AGO AI\Aggro-AI\backend"
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item ..\.env.local.example .env
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8001
```

> Local development uses `8001` and Docker Compose uses `8000`. Keep the matching frontend API URL for the environment you start.

For a PostgreSQL-first local startup, use the helper from the repository root:

```powershell
cd "d:\AGO AI\Aggro-AI"
.\scripts\start_local.ps1
```

It starts PostgreSQL if it is stopped, waits for port `5439` to accept connections, applies migrations, and only then starts FastAPI on `8001`. If PostgreSQL is unavailable, the script stops before starting FastAPI.

### 4. Frontend (Next.js, Local Port 3001)

```powershell
cd "d:\AGO AI\Aggro-AI\frontend"
npm ci
Copy-Item .env.local.example .env.local
npm.cmd run dev -- -p 3001
```

Open `http://localhost:3001`. The local frontend calls `http://127.0.0.1:8001/api/v1`.

### 5. Backend Tests & Linting

```powershell
cd "d:\AGO AI\Aggro-AI\backend"
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\pytest.exe -v tests/test_backend_api.py
```

### 6. Docker Compose (Standard Ports: 3000 / 8000 / 5432)

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Docker initializes or hardens the configured application role as a non-superuser with `NOBYPASSRLS` before migrations run. The backend waits for PostgreSQL and is not marked healthy until `/ready` confirms the database and runtime-role checks.

Optional ASK private SearXNG search profile:

```powershell
docker compose --profile ask-search up --build
```

### 7. V2.5 ASK Workspace & Section 7 Integrations

- **Local-First Zero-Key Default:** Core marketplace and `/ask` workspace (`Auto`, `Agent`, `Search`, `Fetch`, `Browser`, `Monitor`, `Research`, `Datasets`) run locally with zero external API keys using `OLLAMA_MODEL=llama3.2:3b` (when Ollama is running) or deterministic fallback.
- **Disabled-by-Default Extensions:** `ASK_OPTIONAL_INTEGRATIONS_ENABLED=false`, `ASK_MCP_CLIENT_ENABLED=false`, and `ASK_MCP_SERVER_ENABLED=false` by default in `.env.example`.

## Local / staging demo fixtures

Development and staging may seed clearly marked `is_demo = true` records when `DEMO_SEED_PASSWORD` is provided through a private environment or secret store. Demo credentials are intentionally not published in this repository and are never seeded or accepted in production. Use a separate staging-only password and rotate it when sharing access.
