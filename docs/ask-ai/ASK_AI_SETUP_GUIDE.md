# AGROVERSE AI — ASK AI Setup Guide (Windows PowerShell)

**Local-First, Zero-Cost Default.** Paid cloud APIs are strictly optional.

## 1. Prerequisites
- **Python 3.12+** (venv at `backend\.venv`)
- **PostgreSQL 16** (local cluster at `D:\AGO AI\.local-pgdata`, port `5439`)
- **Node.js 20+** (for `frontend/`)
- **Ollama** running on `http://127.0.0.1:11434` (recommended model on 8 GB RAM: `qwen2.5:3b` or `qwen2.5:1.5b`)

## 2. Start the Full Local Stack
```powershell
cd "d:\AGO AI\Aggro-AI"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_preview.ps1
```

> **Important:** If building Next.js manually (`next build`), set `$env:AGROVERSE_LOCAL_PREVIEW_PROXY = 'true'` and `$env:LOCAL_API_PROXY_TARGET = 'http://127.0.0.1:8001'` **before** running `next build` so `/api/*` rewrites are compiled into the build.

### Live Local Endpoints
- **ASK AI Workspace:** `http://localhost:3001/ask`
- **API Health (via Next.js proxy):** `http://localhost:3001/api/v1/health`
- **FastAPI Backend Ready:** `http://127.0.0.1:8001/ready`
- **Model Router Preview (auth required):** `GET http://127.0.0.1:8001/api/ask/models/route-preview?task=fast&language=hi`

## 3. Optional Feature Flags (Zero-Key Safe Defaults)

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama endpoint |
| `OLLAMA_MODEL` | `qwen2.5:3b` / `llama3.2:3b` | Preferred balanced local model |
| `SEARXNG_BASE_URL` | `""` | Optional local SearXNG instance for free-first live web search |
| `ASK_OCR_ENABLED` | `true` | Enable local OCR if Tesseract / RapidOCR is installed |
| `ASK_OCR_ENGINE` | `auto` | `auto` \| `tesseract` \| `rapidocr` \| `disabled` |
| `ASK_VISION_ENABLED` | `false` | Opt-in local Ollama vision model (`llava`, `qwen2.5vl`) |
| `ASK_OPTIONAL_INTEGRATIONS_ENABLED` | `false` | Optional cloud LLMs (`openai`, `gemini`, `anthropic`, `groq`) & MCP |

## 4. Database Migrations & Verification Commands
```powershell
cd "d:\AGO AI\Aggro-AI\backend"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe -m pytest -q tests/test_ask_model_router.py tests/test_ask_phase2_research.py tests/test_ask_phase3_documents.py tests/test_ask_research_checkpoints.py

cd "d:\AGO AI\Aggro-AI\frontend"
node --test src/lib/ask-sse.test.mjs src/lib/ask-event-batch.test.mjs src/components/ask/ask-answer-blocks.test.mjs
.\node_modules\.bin\tsc.cmd --noEmit
```
