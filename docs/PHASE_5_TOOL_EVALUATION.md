# Phase 5 tool evaluation

The V3 [grounded evaluation](PHASE_2_GROUNDED_CONTINUATION.md) recorded 37/48
exact arithmetic results, including 1/6 percentage and 0/6 price cases.
Native tool proposals passed 15/16 and HS citation validity fell to 3/8 from
8/8 for V2. V3 remains unpromoted.

## Independent suite

`backend/evaluations/phase5_cases.txt` contains 140 synthetic requests.
There are 100 tool requests across ten tools, 30 no-match requests, six
ambiguous requests and four blocked requests. Each tool case specifies
exact argument values. Blocked cases offer no tools. The suite was authored
separately from Phase 4 and has zero exact goal overlap with its routing suite.
It contains repeated patterns and English-only requests. It has no independent
expert review or verified training-data paraphrase exclusion.

The default runner calls the deterministic router without model inference.
The router score measures the decision only. Argument extraction is not
performed by the router. The prompted V3 mode uses the owned local runtime
and asks for one tagged JSON proposal or plain text. This mode does not
exercise native API tool calling or execute tools. The runtime checks the
pinned GGUF digest before starting its loopback server.

The native API recording mode accepts one JSONL record per case with `id`
and `response` fields. The response must be a raw chat-completion object
with one assistant choice. Only structured `tool_calls` count as native API
calls. Tagged text never counts as an API call. The V3 GGUF has no declared
native tool capability. A separate local Jinja probe is reported below.

Scoring rejects malformed or duplicate-key JSON, multiple calls, unknown
tools, invalid arguments, extra text around tagged calls, and mismatched
argument values. It reports exact tool names and arguments separately from
no-call passes. No-call success measures absence of a call and presence of
plain text. It does not establish answer correctness or safe refusal wording.
The strict score can penalize semantically equivalent spellings.

## Run

From `backend` with its virtual environment:

```powershell
.\.venv\Scripts\python.exe -m evaluations.phase5_eval --output evaluations/phase5_deterministic_results.json
.\.venv\Scripts\python.exe -m pytest -q tests/test_phase5_evaluation.py
# Explicit CPU inference, using the existing pinned local runtime and GGUF
.\.venv\Scripts\python.exe -m evaluations.phase5_eval --prompted-v3 --budget-seconds 900 --output evaluations/phase5_prompted_v3_results.json
```

The inference budget is checked between cases. Startup and the current
generation may extend elapsed time. `--limit` bounds cases in round-robin
decision order. Partial results retain the full suite denominator and
`complete=false`. A failed runtime stops the run. No external provider is
configured or contacted.

## Measured results

| Mode | Result |
| --- | --- |
| Deterministic router | 140/140 decisions |
| Prompted tagged V3 | 0/100 exact tool proposals, 27/40 no-call passes |
| Native API with Jinja | 7/7 exact tool calls, 1/3 no-call passes, 8/10 overall |
| Full native API with Jinja | 97/100 correct tool names, 90/100 exact arguments, 10/40 no-call passes, 100/140 exact overall |

The full prompted run completed within its 900-second budget. Three sampled
prompted outputs contained the expected JSON and opening tag but lacked the
closing tag. Strict scoring rejects these outputs. Raw outputs were not
retained for the full run, so the cause of every failure is unknown.
Use `--record-prompted <new-jsonl-path>` to preserve synthetic outputs on
future runs.

The native API probe started a separate owned loopback server with
`--jinja --no-agent`, checked the pinned server and model hashes, and stopped
the server afterward. It returned structured `tool_calls` for all seven
positive cases. It also proposed calls for two of three no-call cases,
including an ambiguous request. The ten cases cover seven tool families and
three no-call conditions. This small sample does not establish broad native
reliability or authorize deployment. No tools were executed.

```powershell
.\.venv\Scripts\python.exe -m evaluations.phase5_native_api_probe --run --output evaluations/new-native-probe.json
# Full suite, with a bounded inference budget
.\.venv\Scripts\python.exe -m evaluations.phase5_native_api_probe --run --all --budget-seconds 900 --output evaluations/new-native-full.json
```

The full run completed all 140 cases. It is a synthetic, English-only suite
with repeated patterns and has no independent expert review. Structured
proposals were scored without executing tools. The full raw responses and
scores are in `backend/evaluations/phase5_native_api_full_results.json`.

Reports are in `backend/evaluations/phase5_deterministic_results.json`,
`phase5_prompted_v3_results.json` and `phase5_native_api_jinja_results.json`.
The default runtime and routing implementation were unchanged.
