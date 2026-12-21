# AI providers

Workspace owners and admins manage providers in **Settings → AI providers**.
Save settings, then select **Test connection** to fetch the provider's model
catalog. A connected status confirms catalog access, including the configured
model when one is specified. It does not prove successful inference. Choose
   a discovered model in ASK, Trade Intelligence or RFQ drafting. Switching
models applies to subsequent requests. Live drafts arrive through the existing
research event stream and are labeled as pending validation.

Shipment summaries use local processing by default. Explicit cloud processing
requires the workspace's private-cloud policy, per-request consent and budget.
Supplier comparison uses permission-filtered
marketplace listings and labels their declared values.

## Local setup

1. Start the local PostgreSQL, API and frontend using the repository runbook.
2. Apply the latest Alembic migration with the local migration role.
3. Set `VAULT_MASTER_KEY` to a dedicated high-entropy server secret. Keep it
   stable and back it up securely. Existing Vault credentials depend on it.
4. Start Ollama and install a model yourself. Save its loopback URL and exact
   model ID in the provider page, enable it, and test the connection.
5. Open `http://localhost:3001/ask` and choose the discovered model. Auto uses
   connected workspace models and returns a deterministic evidence summary when
   no permitted model is configured.

On the Windows development workstation, run from the repository root

```powershell
Set-Location 'D:\AGO AI\Aggro-AI'
.\scripts\start_local.ps1
```

The launcher uses ports 3001 and 8001 by default and runs migrations and the
research worker. It creates a dedicated vault key in ignored `backend/.env`
if none is configured. Back up that file securely and restrict its Windows ACL
to your account. Existing healthy services are reused, so restart them after
code or environment changes. Use `-ApiOnly` for API-only startup and
`-PrepareOnly` for migrations and vault setup without starting services.
Open [AI provider settings](http://localhost:3001/settings/ai-providers)
and [Trade Intelligence](http://localhost:3001/trade-intelligence).
If services are already running, restart them after changing server settings.
For a manually managed local database, apply migrations from `backend` with
`.\.venv\Scripts\python.exe -m alembic upgrade head` using the migration role.

Cloud keys can be entered in the protected settings form. The Vault stores
encrypted credentials and never returns them. Alternatively, server-side
environment keys can be restricted to specific organization UUIDs with
`AI_PROVIDER_ENV_ORGANIZATIONS` and the variables in `.env.example`. Removing
a Vault key does not remove an environment key. Remove or rotate the latter
in the server secret store.

Cloud inference is disabled by default. An operator must separately authorize
it and configure `ASK_ALLOW_PAID_PROVIDERS`, a conservative
`ASK_CLOUD_MAX_USD_PER_1K_TOKENS` covering the selected model's input and output
rates, and `ASK_MAX_ESTIMATED_COST_USD`. Users must consent to sending the
request and authorized context and enter a per-request estimated cost limit.
The server rejects requests whose conservative estimate exceeds the limit.
Image requests also require an operator-supplied
`ASK_CLOUD_MAX_TOKENS_PER_IMAGE` bound. These estimates are not provider bills.
Configure provider-side spending limits independently.

Image input is limited to PNG, JPEG and WebP, up to 5 MB per file. Vision
capabilities are shown when reported by the catalog or explicitly reviewed
by an administrator for the configured model. Unknown capabilities remain
unknown. Private images are read from authorized storage only when executing
the selected model request. Document text continues through private retrieval.
Embedding configuration remains separate from chat selection.

## Provider contracts

The implementation uses the following official references.

- [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai)
  and [model catalog](https://ai.google.dev/api/models)
- [Groq API reference](https://console.groq.com/docs/api-reference)
- [NVIDIA NIM chat API](https://docs.api.nvidia.com/nim/reference/llm-apis)
- [OpenRouter models](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties)
- [Ollama API](https://docs.ollama.com/api)
- [OpenAI models](https://developers.openai.com/api/reference/resources/models/methods/list)
- [Anthropic models](https://platform.claude.com/docs/en/api/models/list)

The catalog endpoints and streaming responses are handled server-side with
timeouts, fixed cloud hosts and no redirects. NVIDIA catalog access depends
on the deployed NIM service supporting `/v1/models`; a failed catalog check
leaves it unavailable. Ollama URL changes are limited to loopback or the
server-configured `OLLAMA_BASE_URL`. Cloud-tagged Ollama models are excluded.
Existing provider integrations and embedding settings remain available.

Research tools run under the existing permission and budget controls.
Selected models synthesize authorized evidence and stream text. Tool and
structured-output capabilities are exposed when reported, but arbitrary model
tool calls are not executed. Provider inference, pricing, multimodal support
and catalog behavior require authorized live verification.

## Routing and recovery

Open [Routing settings](http://localhost:3001/settings/ai-routing) as a workspace
owner or admin. Set allowed providers, a default model, optional fallback model
IDs and a custom order using `provider|model-id`. Models must have a successful
catalog check. The selector in ASK, Trade Intelligence and RFQ drafting supports
Auto, Local Only, Fast Responses, Deep Research, Document Analysis and Custom.
Fast ranks local candidates by recorded latency. Deep and Document rank by
reported context length. Unknown values are not treated as known. Auto prefers
local models and honors the configured default as a tie-breaker. The route
preview explains the choice. Only configured defaults and explicitly listed
models participate in automatic selection.

Fallback is off per request until the user opts in. Configure the allowed
fallback models in routing settings. Each cloud destination also needs explicit
per-request approval and a cost ceiling. Private cloud processing additionally
requires the workspace policy to permit it. Attachments and retrieved private
context are classified as private by the server. Local Only forbids cloud
fallback. Transient local failures may retry up to the configured limit with
backoff. Cloud calls are never automatically retried. Once text has streamed,
the request is not replayed on another model. Research remains in the original
job. RFQ drafts validate JSON when the catalog explicitly advertises structured
output. Arbitrary tool execution and embedding model switching are excluded.
Local Ollama requests default to a 180-second timeout for CPU inference.
Workspace routing settings can adjust this up to 300 seconds. Cloud requests
remain capped at 60 seconds. Existing saved timeout settings are preserved.
Existing permission-controlled research tools and embedding settings remain in use.
Legacy trade-AI and RFQ assistance endpoints use the same organization budget
service with local-only routing. Use ASK or the RFQ wizard for explicit cloud
selection. Legacy MCP tool calls and synchronous dataset population run
deterministically without model inference.

## Health, usage and comparisons

- [Provider health](http://localhost:3001/settings/ai-provider-health) displays
  recorded catalog checks, successes, errors and latency. Refreshing the page
  does not make paid inference calls. Use AI Providers → Test connection for a
  fresh catalog check. A catalog check cannot establish inference success.
- [Cost controls](http://localhost:3001/settings/ai-costs) shows UTC usage by
  provider, model and request type, including recorded token counts and costs.
  Budget checks reserve a conservative estimate under an organization-level
  PostgreSQL lock before each request. Daily and monthly cloud limits default
  to zero. Failed requests retain reservations because the provider may bill
  them. Actual amounts are shown only when returned by the provider. Missing
  usage or pricing remains unavailable. These controls cannot replace provider
  billing alerts or a provider-side spending cap.
- [Model Arena](http://localhost:3001/model-arena) is disabled until an admin
  enables comparisons. Select two to four connected models, review estimates,
  approve the destinations and run. Synthetic fixtures are the default. Private
  questions require private-cloud permission for any cloud model. Results are
  private to the requesting admin. Comparisons are persisted for idempotency
  even before being marked saved. Citation checks are lexical heuristics that
  require human review. Synthetic source URLs are placeholders.

## Provider setup

1. Start PostgreSQL, the API, worker and frontend from the repository root with
   `.\scripts\start_local.ps1`. Open the provider settings link above and
   sign in as an organization owner or admin. The launcher does not install
   models or enable paid inference.
2. For Ollama, start the local server with `ollama serve` if needed and run
   `ollama list` to find an already installed model. Enter the loopback URL
   `http://127.0.0.1:11434` and exact installed model ID in AI Providers, enable
   it, save and test. Install models separately if none are present.
3. For Gemini, Groq, NVIDIA NIM or OpenRouter, obtain an authorized key from
   that provider's console. Enter it in the protected provider settings form,
   enable the provider, save and test its catalog. Select an ID returned by the
   catalog. NVIDIA deployments without a compatible model-list endpoint cannot
   be marked connected. OpenAI and Anthropic use the same settings workflow.
4. To use server environment keys instead, set `GEMINI_API_KEY`, `GROQ_API_KEY`,
   `NVIDIA_API_KEY` or `OPENROUTER_API_KEY` in the server secret store and set
   `AI_PROVIDER_ENV_ORGANIZATIONS` to the allowed organization UUIDs. Keep a
   stable `VAULT_MASTER_KEY` for encrypted settings. Restart the backend and
   worker after changing environment configuration. Never commit actual keys.
5. Cloud inference requires separate operator authorization. Only after approval
   set `ASK_ALLOW_PAID_PROVIDERS=true`, `ASK_MAX_ESTIMATED_COST_USD` and a
   conservative `ASK_CLOUD_MAX_USD_PER_1K_TOKENS` covering both input and output
   rates of every allowed model. Images also require a conservative
   `ASK_CLOUD_MAX_TOKENS_PER_IMAGE` bound. Set positive workspace daily and
   monthly limits, a per-request ceiling, and approve each destination in ASK.
   Unknown pricing must remain disabled. Use provider-side spending caps too.

The protected settings form uses these provider names and server environment
variables. Obtain keys from the respective provider console and enter the
exact model ID returned by Test connection.

| Provider | Server key variable | Setup |
|---|---|---|
| Google Gemini | `GEMINI_API_KEY` | Create a Gemini API key in Google AI Studio, then test the catalog. |
| Groq | `GROQ_API_KEY` | Create a key in the Groq console, then test the catalog. |
| NVIDIA NIM | `NVIDIA_API_KEY` | Obtain an authorized NVIDIA API key for the supported hosted endpoint, then test the catalog. |
| OpenRouter | `OPENROUTER_API_KEY` | Create a key in the OpenRouter dashboard, then test the catalog. |
| Ollama | None | Run `ollama list`, save the installed ID and loopback URL, then test the catalog. |

Environment keys are never sent to the browser. A successful catalog test
establishes catalog access only. Inference requires a separate authorized test.

## API and verification

The `/api/v1/ai-routing` endpoints provide `GET/PUT /policy`, `POST /preview`,
`GET /health`, `GET /usage`, `POST /comparisons/preview`, and
`GET/POST /comparisons` plus `PUT/DELETE /comparisons/{id}`. Policy changes, health,
usage and comparisons require workspace admin or owner access. The preview
does not invoke a model. Budget accounting is shared across the organization's
chat, research, RFQ and comparison calls. Embeddings retain their separate
configuration and dimensions. Tool capabilities are metadata and do not grant
tool permissions.

Use `backend/.venv/Scripts/python.exe scripts/run_isolated_qa.py -m pytest
tests/test_ai_routing.py tests/test_ai_providers.py -q` from the repository root
with the local test PostgreSQL service running. The isolated runner creates and
removes its own test database. Provider calls in these tests are mocked. Live
catalog access, inference, pricing and provider-specific capabilities still
require authorized verification. No paid tests are run by this procedure.

From `backend`, run `.\.venv\Scripts\python.exe -m scripts.evaluate_ai_routing`
for the synthetic reference checks. Supply `--candidates path.json` and
`--model-version name` to evaluate locally collected answers. The JSON maps
fixture IDs to answer strings. No model calls are made by this command.
