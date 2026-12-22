# ASK model selection

The [v3 continuation](PHASE_2_GROUNDED_CONTINUATION.md) also remains unpromoted.
Its isolated client probe succeeded on one example, but the release gate failed.

The existing local default remains `llama3.2:3b`. ASK uses
`OllamaChatClient` and `OLLAMA_BASE_URL` (default
`http://127.0.0.1:11434`). `OLLAMA_MODEL` overrides the local default for a
process. An explicit `ollama_model` request can select an installed tag.
The client resolves names against `/api/tags` and does not substitute another
local model when the requested tag is missing.

## Phase 2 decision

The exported Qwen LoRA was evaluated locally and failed the grounding and tool
checks described in [the evaluation report](MODEL_EVALUATION_REPORT.md).
Its merged GGUF loaded in an isolated Ollama server, but the sample native
tool request produced text without a tool call. The test tag was
`agri-qwen-eval:v1` in an isolated store. It was not registered as
`agroverse-agri-v1` in the normal store or exposed through ASK. The original
default and deterministic fallback remain unchanged.

The v2 continuation was also tested directly through the existing
`OllamaChatClient` against an isolated loopback server. Metadata resolution,
one schema-validated tool proposal and synthesis completed. Synthesis incorrectly
reported no unallocated cargo for a synthetic 30-tonne request with 20 tonnes
allocated. This failed the quality gate. No `agroverse-agri-v1` tag was created,
and the candidate was not enabled in the normal ASK selector. A full browser
workflow with this candidate remains untested.

After an independently reviewed candidate passes, import it under a new
unused tag, verify the actual local manifest and runtime behavior, and enable
it only for an authorized workspace. Existing provider discovery reads
`/api/tags` and the selector can display installed models when Ollama is
connected. Select the exact tag explicitly. Never replace the default as part
of candidate registration. The metadata check is not a quality approval.

Auto quick requests ordinarily use deterministic planning. Explicit model
selection, deep or agent work, and some document contexts can request local
inference. Provider selection and workspace policy can change the route.
The deterministic planner remains available when local inference fails.
`AGROVERSE_DISABLE_OLLAMA=true` disables the local client. Cloud routing is
controlled separately by provider policy and consent.

## Opt in after evaluation

1. Prepare and register an evaluated artifact using
   [Local Ollama model preparation](OLLAMA_MODEL_INTEGRATION.md).
2. Check the candidate's installed metadata and record its manifest digest.
   Evaluate actual chat, structured JSON and native tool calls locally, including
   cold-start latency, evidence grounding, citations and language handling.
   A metadata check alone cannot establish readiness.
3. For a limited trial, select the installed local tag explicitly in the ASK
   request where permitted by policy. To change a process's local default after
   approval, set `OLLAMA_MODEL=agri-ask:eval-01` in that process's environment
   and restart that application process through the normal configuration
   procedure. This setting does not force all ASK requests to use a model.

## Roll back

Remove the explicit request selection or restore the previous `OLLAMA_MODEL`
value and restart the affected application process if its environment changed.
If there was no override, the code default is `llama3.2:3b`. Confirm the
previous tag is installed and verify the route with a local test. Keep the
candidate tag available for investigation. No Ollama server restart or model
deletion is required for rollback.

## Verification boundary

The offline tests use synthetic files and mocked HTTP responses. They cover
preparation, metadata checks and existing selection behavior. The separate
isolated Ollama trial verified import and inference transport for the v1
candidate, with grounding and tool-call failures. Production readiness remains
blocked pending independent evaluation of a passing candidate.

## Independent local runtime

The opt-in agroverse_native provider serves the pinned V3 GGUF through llama.cpp. See [Phase 3 readiness](PHASE_3_READINESS_REPORT.md) for setup, restrictions and rollback. The default remains unchanged.
