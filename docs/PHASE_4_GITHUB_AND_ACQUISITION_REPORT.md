# Phase 4 — Open-Source Repository Evaluation (22 Repos) & Acquisition Channels

## 22 Maintained Open-Source Repositories Evaluated

| # | Repository | Domain | License | Commercial Use | Status in AGROVERSE AI |
|---:|---|---|---|---|---|
| 1 | `fastapi/fastapi` | API Framework | MIT | Yes | **Active Core** (450+ routes) |
| 2 | `pgvector/pgvector` | Vector Storage | PostgreSQL | Yes | **Active Core** (Docker + Postgres) |
| 3 | `rthalley/dnspython` | Email DNS/MX Validation | ISC | Yes | **Active Core** (`verification.py`) |
| 4 | `openpyxl/openpyxl` | Excel `.xlsx` Export | MIT | Yes | **Active Core** (`GET /companies/export`) |
| 5 | `encode/httpx` | Async/Sync HTTP Client | BSD-3-Clause | Yes | **Active Core** (all adapters) |
| 6 | `sqlalchemy/sqlalchemy` | ORM & Persistence | MIT | Yes | **Active Core** |
| 7 | `sqlalchemy/alembic` | Schema Migrations | MIT | Yes | **Active Core** (`j4d5e6f7a8b9`) |
| 8 | `pydantic/pydantic` | Schema Validation | MIT | Yes | **Active Core** |
| 9 | `ollama/ollama` | Local LLM & Embeddings | MIT | Yes | **Installed** (`ollama.exe`) — optional synthesis |
| 10 | `microsoft/playwright-python` | JS Browser Automation | Apache-2.0 | Yes | **Optional Extra** |
| 11 | `kalil0321/reverse-api-engineer` | Authorized API Discovery | MIT | Yes | **Installed (`v0.20.0`)** — authorized portals only |
| 12 | `adbar/trafilatura` | Web Text Extraction | Apache-2.0 | Yes | **Optional Extra** (`production` group) |
| 13 | `unclecode/crawl4ai` | AI Web Extraction | Apache-2.0 | Yes | **Optional Worker Add-on** (heavy) |
| 14 | `scrapy/scrapy` | Distributed Crawling | BSD-3-Clause | Yes | **Optional Batch Container** |
| 15 | `searxng/searxng` | Self-Hosted Metasearch | AGPL-3.0 | Review AGPL | **Optional External Service** (`SEARXNG_BASE_URL`) |
| 16 | `apache/nutch` | Web-Scale Crawling | Apache-2.0 | Yes | **Not Recommended** (Java/Hadoop overhead) |
| 17 | `OpenRefine/OpenRefine` | Tabular Entity Cleaning | BSD-3-Clause | Yes | **Optional Offline Tool** |
| 18 | `OpenAPITools/openapi-generator` | Multi-Lang SDK Codegen | Apache-2.0 | Yes | **Optional CLI** (consumes `docs/openapi.json`) |
| 19 | `alufers/mitmproxy2swagger` | Traffic → OpenAPI | MIT | Yes | **Optional Offline Dev Tool** |
| 20 | `langchain-ai/langgraph` | Agent State Graph | MIT | Yes | **Deferred** (replaced by lightweight `agents.py`) |
| 21 | `redis/redis-py` | Caching / Queues | MIT | Yes | **Optional Production Extra** (in-memory fallback active) |
| 22 | `pytest-dev/pytest` | Automated Testing | MIT | Yes | **Active Dev/QA Core** |

## 10 Alibaba-Inspired Independent Acquisition Channels

All channels use free-first, legal, public, or opt-in sources — never proprietary scraping, CAPTCHA bypassing, or paid API piracy.

1. **Organic Search Discovery** — SEO-indexed commodity/HS pages & optional self-hosted `SearXNG`
2. **Public Business Registries** — Live keyless `GLEIF`, `SEC EDGAR`, `Wikidata` (+ keyed `Companies House` / `MCA` / `OpenCorporates`)
3. **Government Trade Directories** — `UN Comtrade Preview`, `World Bank Indicators`, `APEDA` / `DGFT` (when authorized)
4. **Public Exhibition Exhibitor Lists** — Permitted public event pages via SSRF + `robots.txt` guarded extractor
5. **Official Company Websites** — JSON-LD `schema.org/Organization` & OpenGraph extraction
6. **Public Procurement Opportunities** — Existing `UNGM` public notice preview (`public_market_discovery.py`)
7. **Buyer RFQ Registration** — Existing `/api/v1/rfqs` bulk requirement intake
8. **Supplier Registration** — Existing `/api/v1/catalog/products` & organization verification flow
9. **Referral Systems** — Workspace invite & partner link onboarding (existing `billing.py` seat/org flows)
10. **Business Partnerships** — Existing `developer` partner API keys & webhooks
