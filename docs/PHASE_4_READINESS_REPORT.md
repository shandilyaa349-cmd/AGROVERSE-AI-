# Phase 4 independent intelligence readiness

## Decision

**NO-GO for production promotion.** The opt-in native runtime and a local
embedding path work in isolated tests. The agricultural model has not passed the
required fact-recall or native tool-call gates, and independent agricultural
and language review remains outstanding. The approved default and existing
fallback remain unchanged. No production deployment or paid inference occurred.

## Evidence and scope

Phase 3 GGUF, base model and adapter SHA-256 values were checked against the
existing reports. The Phase 3 data check passed for 240 training, 48 validation
and 48 held-out examples. The deterministic validation run passed 48/48 checks.
The prior paired model evaluation reported 71.4% required-fact recall on 21
applicable cases and 2/3 native tool calls. These are historical measurements.
This phase did not train or promote new weights. The existing model still needs
independently reviewed evaluation before additional training is justified.

## Implementation

- Deterministic tool proposal routing and JSON argument/result validation are
  implemented in `backend/app/trade_ai/ask/native_router.py`. The existing MCP
  server uses the validator for supplier dispatch. Authorization remains with
  the existing tool policy. Other contracts are available for integration.
- `backend/app/trade_ai/ask/native_grounding.py` validates structured source
  quotes, scoped facts, numeric values and conflicts. Literal checks also guard
  native output. These checks cannot prove arbitrary prose entailment or source
  truth. The existing Decimal calculation and curated HS paths remain in use.
- The opt-in CPU Sentence Transformers implementation uses 768-dimensional
  vectors, artifact and runtime fingerprints, and keyword-only retrieval when
  fingerprints do not match. See [embedding setup](PHASE_4_EMBEDDINGS.md).
- Native RFQ drafting now uses constrained JSON and supplies adjacent quantity
  and unit evidence for literal checking. The isolated workflow exercises
  actual inference, document citations, a private report and PDF export, and
  RFQ draft creation without publishing.
- Ollama can be disabled for native mode. The native startup timeout is bounded
  between 30 and 600 seconds. No cloud fallback is enabled by these changes.

## Changed areas

- Routing and grounding in `backend/app/trade_ai/ask/native_router.py`,
  `native_grounding.py` and `mcp_server.py`, with evaluation fixtures and tests
  under `backend/evaluations/` and `backend/tests/`.
- Local embeddings in `backend/app/trade_ai/ask/native_embeddings.py` and
  `backend/app/services/ask_embeddings.py`, with preparation, benchmark and
  pgvector test scripts under `scripts/`.
- Provider and RFQ validation in `backend/app/services/ai_providers.py` and
  `backend/app/api/v1/ai_providers.py`, offline policy in
  `backend/app/trade_ai/ai_adapter.py`, and bounded startup in
  `backend/app/trade_ai/ask/native_runtime.py`.
- `frontend/src/lib/auth.tsx` now shows a retry action when session verification
  is temporarily unavailable. Browser testing exposed a 429 during rapid
  navigation that previously rendered the session as signed out.
- Public evidence matching in `backend/app/trade_ai/ask/sourcing_sources.py`,
  with the public research probe and evidence report.
- Disposable workflow and browser harnesses in `scripts/test_phase3_isolated.ps1`,
  `scripts/test_phase4_pgvector.ps1` and `tests/e2e/phase4-*`.
- Reports and measured evidence in `docs/PHASE_4_*`,
  `docs/PUBLIC_RESEARCH_VALIDATION_2026-12-22.md` and `docs/evidence/`.

## Measurements

| Check | Result | Limit |
| --- | --- | --- |
| Deterministic routing | 154/154 synthetic cases | Measures the router, not native model tool-call accuracy |
| Grounding and arithmetic checks | 22/22 grounding and 13/13 arithmetic | Small authored fixtures, not independent expert review |
| Local embedding ranking | 8/8 top-1, recall@3 1.0, MRR 1.0 | Eight synthetic documents and English, Spanish, French and German queries |
| PostgreSQL/pgvector | 1 passed with real local embeddings | Temporary SQL table and fingerprint filtering; HTTP reindex and RLS integration remain unverified |
| Native workflow | 1 passed with Ollama disabled | Synthetic accounts, document, SSE event replay, report, PDF and draft; no external actions |
| Backend suite | 767 passed, 5 skipped, 5 deselected | Isolated PostgreSQL, network guard, 11 warnings |
| Frontend | ESLint, TypeScript, 2 auth tests and production build passed | Local build with relative API URL |
| Backend lint | Ruff passed | Backend configuration, app, tests and migrations |
| Browser | 18/18 passed at 1440px and 375px | Edge, synthetic accounts, local deterministic mode and simulated 429 recovery |

The full backend run preceded the final RFQ prompt adjustment. The final focused
run passed 132 tests and the native workflow was rerun successfully afterward.

The [native benchmark](evidence/phase4-native-benchmark.json) used two CPU
threads, 32 maximum new tokens and three synthetic prompts. Startup took 19.79 s,
mean response time was 1.28 s, P95 1.59 s and sampled combined working set
1,204,514,816 bytes. Sequential throughput was 0.78 requests/s. Two concurrent
requests completed in 0.72 s and 1.66 s. The percentage response contradicted
itself. Use deterministic calculation tools for exact arithmetic. These are
small samples and do not predict sustained production throughput.

The [embedding benchmark](evidence/phase4-embedding-benchmark.json) measured
983,744,512 bytes peak working set. Loading and verification took 288.78 s
under concurrent testing. Eight queries took 1.61 s. The [public research
probe](PUBLIC_RESEARCH_VALIDATION_2026-12-22.md) covered all six requested
scenarios and fetched 29 pages successfully. Public company descriptions are
potential leads. No current purchasing requirements, deliverability or
independent registry checks were established.

## Release gates

| Gate | Status |
| --- | --- |
| Required facts at least 90% | Not established. Prior model result 71.4%. |
| Native tool accuracy at least 95% | Not established. Deterministic routing passed 154/154. |
| Calculation and citation checks | Passed on the bounded synthetic checks only. |
| No fabricated contacts | Literal and provenance checks tested. Open-ended factual correctness remains unproven. |
| Independent embeddings | CPU and pgvector SQL contract passed. HTTP reindex and larger retrieval evaluation remain pending. |
| Independent native workflow | Passed in a disposable database with Ollama disabled. |
| Security | Isolated tenant denial and existing regression tests passed. Independent security review remains pending. |
| Human agricultural and language review | Pending. |

## Reproduce locally

From the repository root, use the existing backend virtual environment and
local PostgreSQL binaries. The scripts create disposable databases and do not
use the application database.

```powershell
Set-Location 'D:\AGO AI\Aggro-AI'
.\scripts\test_phase3_isolated.ps1 -Full
.\scripts\test_phase3_isolated.ps1 -Phase4
.\scripts\test_phase4_pgvector.ps1
& .\backend\.venv\Scripts\python.exe tests/e2e/phase4-run.py
& .\backend\.venv\Scripts\python.exe -m tools.agri_finetune.phase4_grounding_eval
```

Build the frontend with `$env:NEXT_PUBLIC_API_URL = '/api/v1'` before running
the browser suite. The native benchmark can be repeated with
`AGROVERSE_NATIVE_ENABLED=1` and `AGROVERSE_DISABLE_OLLAMA=1` using
`tools/agri_finetune/benchmark_native.py --runtime native --output <new-path>`.
The output path must not already exist.

The native test requires the SHA-256-pinned GGUF and llama.cpp executable
described in [Phase 3 setup](PHASE_3_READINESS_REPORT.md). The pgvector test
requires the optional CPU environment and model described in
[Phase 4 embeddings](PHASE_4_EMBEDDINGS.md), PostgreSQL with pgvector and an
unused loopback port 15432. The browser runner requires Edge and installed
frontend and E2E dependencies. Native inference is opt-in. To roll back, disable
`AGROVERSE_NATIVE_ENABLED`, restore the prior embedding provider and reindex
authorized documents if their embedding space changed. Preserve existing
vectors and backups during any migration.

## Remaining work

Obtain independent agricultural and multilingual review, then evaluate on a
larger untouched set. Measure native model calls separately from deterministic
dispatch. Extend grounding beyond literals, verify HTTP reindex with tenant
policies, and evaluate performance on a representative corpus and device.
Research results require current source checks before use. Keep production
promotion blocked until all mandatory gates pass.
