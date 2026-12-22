# Phase 4 browser acceptance

The production frontend build was exercised with Edge at 1440×900 and 375×812
against a fresh PostgreSQL cluster, a local FastAPI process and the ASK worker.
All accounts and uploaded documents were synthetic. Browser requests were
restricted to the disposable services. The runner redirects the build's
relative `/api/` requests to the isolated backend and stops its own processes.
Paid providers, Ollama and external integrations were disabled.
The isolated browser environment retains development rate limits. A simulated
429 verifies recovery from temporary session verification failures.

The [result file](phase4-browser-results.json) records individual checks.
The suite covers login and protected return, ASK calculation and persistence,
attachment validation and upload, report creation and editing, Markdown export,
document upload, responsive overflow, workspace navigation, local model controls
and registration. The isolated native workflow separately exercises real GGUF
inference and PDF export through the API. This browser run does not establish
live cloud-provider selection, streaming inference in the browser, external
research or physical-device accessibility.

Run from the repository root after building the frontend with a relative
`NEXT_PUBLIC_API_URL` of `/api/v1`. The runner requires Windows PostgreSQL
binaries at `D:/pgsql16/bin` or `PHASE4_POSTGRES_BIN`, Node, frontend and E2E
dependencies, and Edge or a `PHASE4_BROWSER` executable override.

```powershell
& .\backend\.venv\Scripts\python.exe tests/e2e/phase4-run.py
```
