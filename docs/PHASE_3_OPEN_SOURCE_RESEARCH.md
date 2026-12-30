# Phase 3 — Open-Source Research & Evaluation

Free, legitimate, maintained, self-hosted repositories evaluated for **AGROVERSE AI**'s global buyer discovery, contact intelligence, verification, and trade intelligence stack.

| Repository / Tool | Category | License | Commercial Use | Core Deps | Adoption Status |
|---|---|---|---|---|---|
| **FastAPI** (`fastapi/fastapi`) | API Framework | MIT | Yes | Starlette, Pydantic v2 | **Core (Active)** |
| **PostgreSQL + pgvector** | Storage / Vectors | PostgreSQL License | Yes | Postgres 16 | **Core (Active on `127.0.0.1:5439`)** |
| **dnspython** (`rthalley/dnspython`) | Email DNS/MX Validation | ISC | Yes | Pure Python | **Core (Active — Phase 3)** |
| **openpyxl** (`openpyxl/openpyxl`) | Excel Export (`.xlsx`) | MIT | Yes | Pure Python | **Core (Active — Phase 3)** |
| **Ollama** (`ollama/ollama`) | Local LLM / Embeddings | MIT | Yes | Local daemon | **Installed (`ollama.exe`)** — optional synthesis |
| **Playwright** (`microsoft/playwright-python`) | JS Browser Rendering | Apache-2.0 | Yes | Chromium binary | **Optional Extra** (`detect_optional_extractors()`) |
| **Crawl4AI** (`unclecode/crawl4ai`) | AI Web Extraction | Apache-2.0 | Yes | Playwright + Torch/NLP extras | **Optional Worker Add-on** (heavy footprint) |
| **Scrapy** (`scrapy/scrapy`) | Distributed Crawling | BSD-3-Clause | Yes | Twisted | **Optional Batch Container Only** |
| **SearXNG** (`searxng/searxng`) | Self-Hosted Metasearch | AGPL-3.0 | Review AGPL network copyleft | Docker / Python | **Optional External Service** (`SEARXNG_BASE_URL` already supported) |
| **Apache Nutch** (`apache/nutch`) | Web-Scale Crawling | Apache-2.0 | Yes | Java / Hadoop | **Not Recommended** (overkill for targeted B2B discovery) |
| **LangGraph** (`langchain-ai/langgraph`) | Agent State Graph | MIT | Yes | LangChain core | **Deferred** (replaced by lightweight deterministic `agents.py` pipeline) |
| **reverse-api-engineer** (`kalil0321/reverse-api-engineer`) | Authorized API Discovery | MIT | Yes | Python (`uv tool`) | **Installed (`v0.20.0`)** — authorized/owned portals only |

## Free Keyless Public APIs Verified Live
| Source | URL | Auth | Live Status | Notes |
|---|---|---|---|---|
| **GLEIF Global LEI Index** | `https://api.gleif.org/api/v1/lei-records` | Keyless | **HTTP 200** | CC0-1.0; authoritative legal entity identity & LEI |
| **SEC EDGAR** | `https://efts.sec.gov/LATEST/search-index` | Keyless + User-Agent | **HTTP 200** | Public domain (US); public company filings |
| **UN Comtrade Public Preview** | `https://comtradeapi.un.org/public/v1/preview/C/A/HS` | Keyless (rate-limited) | **HTTP 200** | Live bilateral HS trade flows |
| **World Bank Indicators v2** | `https://api.worldbank.org/v2/` | Keyless | **HTTP 200** | CC BY 4.0; macro food import/export shares |
| **Wikidata Entity API** | `https://www.wikidata.org/w/api.php` | Keyless | **HTTP 200** | CC0-1.0; websites/LEI (filter out non-company concepts) |
| **Open Food Facts v2** | `https://world.openfoodfacts.org/api/v2/` | Keyless | **HTTP 503** | Transiently unavailable during probe |

## Boundaries
- Never bypass authentication, CAPTCHAs, subscriptions, paywalls, or `robots.txt`.
- Domain/MX checks confirm only mail-server routing records — **never** mailbox deliverability.
