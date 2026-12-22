# Phase 5 independent intelligence readiness

## Decision

**NO-GO for production promotion.** The existing default and fallback remain
unchanged. Local deterministic routing and isolated security checks passed, but
model quality, independent agricultural and language review, and broader live
workflow verification do not yet meet the release gates. No deployment, push,
paid inference, external outreach or production database access was performed.

## Changes

- Strengthened claim checks in `backend/app/trade_ai/ask/native_grounding.py` to
  reject some negated, uncertain, conflicting and clipped assertions. These are
  conservative text checks and do not prove entailment.
- Required same-site company identity evidence for actionable public contacts
  in `backend/app/trade_ai/ask/orchestrator.py` and its ASK and outreach callers.
  Conflicting contacts are withheld from actionable links.
- Hardened public source attribution, role classification, authorization,
  notice freshness and supplier price checks in
  `backend/app/services/public_market_discovery.py`,
  `backend/app/trade_ai/ask/sourcing_sources.py` and
  `backend/app/trade_ai/ask/public_lead_references.py`.
- Added bounded follow-up public searches in standard ASK mode and a narrowly
  scoped discovery seed that must be fetched and checked again before use.
  Displayed excerpts omit the fetch security envelope.
- Hardened private document linking, embedding validation and local provider
  handling in `backend/app/services/ask_documents.py`,
  `backend/app/services/ask_embeddings.py` and
  `backend/app/trade_ai/ask/native_embeddings.py`.
- Added the Phase 5 evaluation suites, disposable PostgreSQL tests, public
  contact probe, security checks and regression tests under
  `backend/evaluations/`, `backend/tests/` and `scripts/`. The existing browser
  harness now accepts a separate results path and an isolated build directory.

### Changed files

- Runtime and evidence handling use `backend/app/trade_ai/ask/orchestrator.py`,
  `native_grounding.py`, `native_embeddings.py`, `sourcing_sources.py` and
  `public_lead_references.py` in that directory.
- Document and discovery services use `backend/app/services/ask_documents.py`,
  `ask_embeddings.py` and `public_market_discovery.py`. Contact checks also
  changed `backend/app/api/ask.py` and `backend/app/api/v1/outreach.py`.
- Regression tests are in `backend/tests/test_phase5_*.py`,
  `test_public_lead_references.py`, `test_public_lead_search.py`,
  `test_public_research_probe.py`, `test_sourcing_evidence.py`,
  `test_outreach_section_c.py` and `test_ask_quality.py`.
- Evaluation runners and results are in `backend/evaluations/phase5_*`.
  Local probes and the disposable database runner are in
  `scripts/phase5_*.py`, `scripts/public_research_probe.py` and
  `scripts/test_phase5_rag_pgvector.ps1`.
- Browser harness changes are in `tests/e2e/phase4-run.py` and
  `tests/e2e/phase4-browser.cjs`. Reports and evidence are in
  `docs/PHASE_5_*.md` and `docs/evidence/phase5-*`.

## Quality gates

| Gate | Evidence | Status |
| --- | --- | --- |
| Required fact recall ≥90% | Previous gate result 71.4% on a small suite. The new 16-case synthetic phrase check is not an independent recall measure. | NOT MET |
| Native tool calls ≥95% | Full native API run recorded below. The deterministic router is scored separately. | NOT MET |
| Exact arithmetic | Existing deterministic arithmetic regression suite passed 13/13 in Phase 4 and was included in the fresh native workflow checks. | LIMITED SCOPE |
| Evidence and citation validity | Regression tests cover specific unsupported and conflicting claims. Broad independent entailment review is absent. | NOT MET |
| Local RAG and tenant isolation | Disposable PostgreSQL/pgvector HTTP reindex, RLS, retrieval and atomic failure tests passed with synthetic embeddings. | LIMITED SCOPE |
| No fabricated contacts | Source matching and conflict regression tests passed. Public pages do not establish legal ownership or current purchasing intent. | LIMITED SCOPE |
| Independent runtime | Native ASK/document workflow passed with Ollama disabled and network access guarded. | PASSED IN TEST SCOPE |
| Independent expert review | No agricultural or language reviewer approval was obtained. | PENDING |

## Model and tool evaluation

The [tool evaluation](PHASE_5_TOOL_EVALUATION.md) records 140/140 deterministic
decisions. The separate prompted V3 test obtained 0/100 exact tagged tool
proposals and 27/40 no-call passes. The full [native API run](../backend/evaluations/phase5_native_api_full_results.json)
obtained 97/100 correct tool names, 90/100 exact tool arguments and 10/40
no-call passes, for 100/140 exact decisions overall. No external actions were
executed. The model frequently proposed tools for requests that should not use
one. Keep deterministic routing and argument authorization in place.

The [paired evaluation](evidence/phase5-grounded-pair.json) ran the original
[Qwen GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/blob/main/qwen2.5-0.5b-instruct-fp16.gguf)
and V3 on the same 16 synthetic prompts. Both matched an expected phrase in
10/16 cases. Literal source markers appeared in 0/16 base and 12/16 V3 answers.
The check can pass contradictory answers and does not establish citation
accuracy or expert-reviewed correctness. No training or model promotion was
performed in this phase. The available evidence does not justify training on
these held-out questions.

## Research evidence

The [public research probe](evidence/phase5-public-research.json) queried six
scenarios covering UAE rice, Maharashtra onions, Saudi agricultural importers,
Netherlands rice, Indian exporters and global food wholesalers. It fetched
29 public pages from 30 attempts. The [contact probe](evidence/phase5-public-contacts.json)
  recorded 12 candidate source records with dated page excerpts, five with
  published contact values. For example,
[Shivam General Trading](https://www.shivamuniversal.com/index.html) publishes
business contact details and mentions Indian basmati rice on its page.
These are potential leads. A page mention does not confirm an active order,
legal identity, deliverability, available stock or export capacity. Some page
titles are generic and require manual identity review. This probe used public
web search and fetch, not paid TinyFish or Sellbird. Their live connection and
provider-specific results remain unverified.

The [live ASK workflow](evidence/phase5-ask-public-workflow-clean.json) requested
three records per query and returned one partial result each for UAE basmati
rice and Indian onions. The run took 7.28 and 5.62 seconds respectively, with
no AI provider calls. Page limits and public search coverage prevented reaching
the requested count. This was not a live authenticated browser test of TinyFish.

## Testing and security

- The final isolated backend run recorded 834 passed, 5 skipped and 11
  deselected in 149.07 seconds. See `tmp/phase5-backend-final4.log`.
- PostgreSQL-backed ASK/security checks passed 20/20 and 120 offline security
  and integration checks passed. These covered RLS, JWT, quotas, recovery and
  MCP permissions.
- The [browser results](evidence/phase5-browser-results.json) passed 18/18 at
  1440px and 375px using synthetic accounts, an isolated database and a local
  production frontend build. This browser suite used deterministic mode.
- Frontend lint, TypeScript, auth tests and production build passed in an
  isolated copy. Ruff passed. The native ASK workflow separately passed with
  a real local GGUF and Ollama disabled.
- HTTP reindex tests passed with PostgreSQL/pgvector and synthetic vectors.
  The explicit `-RealEmbeddings` test also passed with local multilingual
  MPNet, checking 768-dimensional vectors, HTTP reindex, retrieval and tenant
  denial. The cold test took 1,239.87 seconds, including artifact verification
  and model loading. This is unsuitable for interactive startup without warmup.
- Keyword retrieval now preserves combining marks in Hindi and other scripts.
  Private ASK documents reject external embedding providers and retain keyword
  fallback when semantic processing is unavailable.

## Performance

The [native benchmark](evidence/phase5-native-benchmark.json) used three
synthetic prompts, two CPU threads and a 32-new-token limit. Mean latency was
1.13 seconds, P95 was 1.40 seconds and sampled peak working set was
1,204,211,712 bytes. Serial throughput was 0.89 requests/second. Startup took
24.26 seconds. Two concurrent requests completed with the runtime's bounded
queue. These small-sample results are not production load guarantees.

## Reproduce locally

From the repository root, using a disposable PostgreSQL installation at
`D:\pgsql16\bin` with pgvector installed.

```powershell
.\scripts\test_phase3_isolated.ps1 -Full
.\scripts\test_phase3_isolated.ps1 -Phase4
.\scripts\test_phase5_rag_pgvector.ps1
# Requires the existing Phase 4 local embedding model and CPU environment
.\scripts\test_phase5_rag_pgvector.ps1 -RealEmbeddings
$env:PYTHONPATH = (Resolve-Path .\backend).Path
.\backend\.venv\Scripts\python.exe scripts/phase5_ask_public_workflow.py --run --output docs/evidence/new-public-ask-results.json
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_phase5_contact_identity.py tests/test_phase5_assertion_context.py tests/test_phase5_evaluation.py
.\.venv\Scripts\python.exe -m evaluations.phase5_native_api_probe --run --all --budget-seconds 900 --output evaluations/new-native-results.json
```

The evaluation commands start owned loopback processes and require the pinned
local artifacts. Output files must be new. Disposable database directories and
local build copies are retained under `tmp` for inspection. Review the directory
paths before removing them. No existing application database is migrated.

## Rollback and limitations

Keep the approved model and existing fallback selected. Disable the opt-in native
provider with `AGROVERSE_NATIVE_ENABLED=0` and restore the previous embedding
configuration if required. Reindex authorized documents when changing embedding
spaces. Keyword retrieval remains available for mismatched fingerprints.
Live provider checks, large multilingual retrieval evaluation, independent
review, and full browser coverage of external research integrations remain
pending. Do not promote until the mandatory gates pass.
