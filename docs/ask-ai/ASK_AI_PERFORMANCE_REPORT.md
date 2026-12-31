# AGROVERSE AI — ASK AI Performance Report

**Date:** 2027-01-01  
**Test Host Hardware (Observed via `detect_hardware()`):**
- **CPU:** Intel Core i3-7100T @ 3.40 GHz (`2C / 4T`)
- **Total RAM:** `7.82 GB`
- **Default Local Model:** `qwen2.5:3b` (`1.80 GB` weights, `~2.43 GB` estimated runtime footprint)

## 1. Live Measured Metrics (`tmp/ask_100_acceptance_report.json`)

| Metric | Measured Value | Notes |
| :--- | :--- | :--- |
| **Live Ollama SSE Time-To-First-Token (TTFT)** | **`624.23 ms`** | Measured via `time.perf_counter()` from HTTP POST to first SSE `token` event (`qwen2.5:3b`, `max_tokens=64`) |
| **Live Complete Response Latency** | **`2,812.34 ms`** | Full stream (`35` tokens generated → ~12.4 tokens/sec on CPU) |
| **Free RAM Before Suite** | `0.79 GB` | With VS Code, browser, PostgreSQL, FastAPI, ASK worker, Next.js & Ollama running |
| **Free RAM After Suite** | `0.89 GB` | No memory leak / OOM during 100 scenarios |
| **100-Scenario Suite Wall Time** | `~5.75 s` | `2026-12-31T19:01:08Z` → `19:01:14Z` |
| **Citation Verification Checks** | `15 / 15` | Deterministic engine checks on fixture snippets |
| **Document / OCR Checks** | `30 / 30` | Includes XLSX/CSV/DOCX round-trips, corruption rejections, OCR flag-off checks & classification |

## 2. Installed Ollama Models on Host (8 total — 6 primary + 2 `:latest` aliases)

| Model | Weight Size | Classified Role | Best Use on 7.82 GB Host |
| :--- | :--- | :--- | :--- |
| `qwen3:0.6b` | `0.49 GB` | `reasoning` (ultra-light) | Ultra-low RAM fallback |
| `qwen2.5:1.5b` | `0.92 GB` | `chat_fast` | Fast turns when free RAM `< 1.5 GB` |
| `qwen2.5:3b` | `1.80 GB` | `chat_balanced` | Default balanced English/Hindi/Hinglish chat |
| `qwen3:4b` | `2.33 GB` | `reasoning` | Deep reasoning when free RAM permits |
| `qwen3.5:4b` | `0.92 GB` | `reasoning` | Alternative quantized reasoning model |
| `all-minilm:latest` | `0.04 GB` | `embedding` | Local embeddings (384-dim; note schema expects 768-dim) |
| `qwen2.5:latest`, `qwen:latest` | `0.92 GB` | `chat_fast` (aliases) | Local alias tags detected on host |

## 3. Performance Notes & Limits
- Performance targets are **measured goals, not guarantees**: CPU cold-start loading of a `1.8–2.3 GB` model can take `5–15 s` on the first turn before steady-state ~`624 ms` TTFT.
- On `<= 8 GB` hosts running full dev stacks concurrently, keeping `qwen2.5:1.5b` or `qwen2.5:3b` loaded avoids OS paging delays.
