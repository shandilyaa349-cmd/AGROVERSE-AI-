# AGROVERSE AI

International **agriculture-only B2B bulk trade marketplace** (India-first suppliers, global buyers), built with **Next.js + TypeScript (PWA)**, **FastAPI + Python 3.12**, and **PostgreSQL 16**.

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

### 2. PostgreSQL 16 (Isolated Local Cluster on Port 5439)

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

### 3. Backend (FastAPI + Alembic)

```powershell
cd "d:\AGO AI\Aggro-AI\backend"
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item ..\.env.example .env
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8001
```

> Note: Default Docker Compose port is `8000`; use `--port 8001` locally if `8000` is occupied on your workstation.

### 4. Backend Tests & Linting

```powershell
cd "d:\AGO AI\Aggro-AI\backend"
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\pytest.exe -v tests/test_backend_api.py
```

### 5. Docker Compose (When Docker Daemon is Running)

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Optional ASK private SearXNG search profile:

```powershell
docker compose --profile ask-search up --build
```

### 6. V2.5 ASK Workspace & Section 7 Integrations

- **Local-First Zero-Key Default:** Core marketplace and `/ask` workspace (`Auto`, `Agent`, `Search`, `Fetch`, `Browser`, `Monitor`, `Research`, `Datasets`) run locally with zero external API keys using `OLLAMA_MODEL=llama3.2:3b` (when Ollama is running) or deterministic fallback.
- **Disabled-by-Default Extensions:** `ASK_OPTIONAL_INTEGRATIONS_ENABLED=false`, `ASK_MCP_CLIENT_ENABLED=false`, and `ASK_MCP_SERVER_ENABLED=false` by default in `.env.example`.

## Demo Accounts (`is_demo = true`, Password: `DemoPass#2026!`)

- Buyer (UAE): `buyer.demo@agroverse.example`
- Supplier (India - Rice/Pulses): `supplier.demo@agroverse.example`
- Supplier (India - Spices/Nuts): `spices.demo@agroverse.example`
- Admin / Moderator: `admin.demo@agroverse.example`
