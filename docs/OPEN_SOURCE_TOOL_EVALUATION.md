# Open-Source Tool Evaluation (Phase 2)

Evaluation of the 11 candidate repositories plus `reverse-api-engineer` for **AGROVERSE AI**'s free-first, self-hosted Company Intelligence Engine.

> **Compatibility Constraint:** Core `backend/pyproject.toml` stays lightweight to preserve both local `.venv` and Cloudflare Python Worker compatibility. Heavy browser, crawling, or graph frameworks are evaluated as optional or external worker dependencies rather than mandatory core imports.

| Tool / Repo | Category | License | Runtime / Stack | Adoption Decision | Rationale |
|---|---|---|---|---|---|
| **FastAPI** (`fastapi/fastapi`) | API Framework | MIT | Python 3.12+ | **Already Core** | Powers all 450+ existing routes, Pydantic v2 validation, and OpenAPI 3.1 generation. |
| **pgvector** (`pgvector/pgvector`) | Vector Storage | PostgreSQL License | Postgres 16 extension | **Already Core** | Already configured in `docker-compose.yml` (`pgvector/pgvector:pg16`) and embedding scripts. |
| **Ollama** (`ollama/ollama`) | Local LLM & Embeddings | MIT | Local HTTP daemon | **Already Integrated** | Zero-cost local inference (`OLLAMA_BASE_URL`, `nomic-embed-text`, `qwen3:4b`/`llama3.2:3b`). Reused for optional grounded research synthesis. |
| **Playwright** (`microsoft/playwright-python`) | Browser Automation | Apache-2.0 | Python + Chromium | **Already Optional Extra** | Listed under `[project.optional-dependencies].production`. Not required for official JSON APIs. |
| **reverse-api-engineer** (`kalil0321/reverse-api-engineer`) | Authorized API Discovery | MIT | Python CLI (`uv tool`) | **Installed Externally** | Installed globally (`v0.20.0`). Use only on owned/authorized portals; never to bypass auth/CAPTCHA or replace official documented APIs. |
| **mitmproxy2swagger** (`alufers/mitmproxy2swagger`) | Traffic → OpenAPI | MIT | Python | **Document Only (Optional Dev Tool)** | Useful offline for turning authorized mitmproxy captures into OpenAPI specs; redundant with FastAPI auto-generated OpenAPI for our own app. |
| **Wiretrace** | Network Tracing | Check repo before use | Various | **Defer / Do Not Install** | Overlapping niche with `mitmproxy2swagger` / `reverse-api-engineer`; no core runtime benefit. |
| **Traffic2OpenAPI** | Traffic → OpenAPI | Check repo before use | Python/Node | **Defer / Do Not Install** | Redundant with FastAPI's native OpenAPI export and `mitmproxy2swagger`. |
| **Crawl4AI** (`unclecode/crawl4ai`) | AI Web Crawling | Apache-2.0 | Python + Playwright | **Optional Worker Add-on** | High memory footprint (Playwright + Chromium); unnecessary for structured registry APIs. Our `PublicWebsiteMetaProvider` uses lightweight `httpx` + stdlib HTML/JSON-LD parsing with strict SSRF and `robots.txt` guards. |
| **Scrapy** (`scrapy/scrapy`) | Distributed Crawling | BSD-3-Clause | Python (Twisted) | **Optional Batch Worker Only** | Heavy Twisted event loop conflicts with lightweight FastAPI/async Worker runtimes. Only add in a separate container if bulk permitted directory crawling is approved later. |
| **OpenAPI Generator** (`OpenAPITools/openapi-generator`) | SDK Codegen | Apache-2.0 | Java / Docker / npm | **Use via CLI When Needed** | Great for generating TypeScript/Dart/Python SDKs from our exported `docs/openapi.json` without adding runtime dependencies to the backend. |
| **LangGraph** (`langchain-ai/langgraph`) | Agent Orchestration | MIT | Python | **Defer (Use Lightweight Queue)** | Adds LangChain dependency tree. Our deterministic provider fallback chain + thread/DB research queue achieves higher reliability and lower latency with zero extra dependencies. |

## Security & Compliance Policy
- Reverse-engineering and automated capture tools are restricted strictly to owned or explicitly authorized targets.
- Never bypass authentication, CAPTCHAs, rate limits, paywalls, or robots.txt directives.
- Official documented APIs (GLEIF, SEC EDGAR, UN Comtrade, Companies House, APEDA/DGFT/GSTIN, MCA/OGD, OpenCorporates) are preferred over HTML scraping.
