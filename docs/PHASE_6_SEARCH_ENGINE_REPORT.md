# Phase 6 — Search Engine Integration Report

## Live Search Engine Evaluation
| Provider | Auth | Probe Result | Role in Phase 6 |
|---|---|---|---|
| **DuckDuckGo HTML** (`https://html.duckduckgo.com/html/`) | Keyless | **HTTP 200** (`31,940` bytes) | **Active** in `website_discovery.py` (with redirect decoding & directory filter) |
| **Wikipedia OpenSearch** | Keyless | **HTTP 200** | Reference only (encyclopedic, poor for SMB exporters) |
| **OpenCorporates API (unauthenticated)** | Key required | **HTTP 401** | Remains credential-gated (`unavailable`) |
| **SearXNG** (`SEARXNG_BASE_URL`) | Self-hosted | Not deployed locally | Optional future upgrade when Docker host is provisioned |

## Directory-Rejection Guardrails
`website_discovery.py` rejects third-party directories, social profiles, and registry aggregators (over 60 domains including `linkedin.com`, `facebook.com`, `wikipedia.org`, `zaubacorp.com`, `tofler.in`, `indiamart.com`, `justdial.com`, `tradeindia.com`, `dnb.com`, `bloomberg.com`, `gleif.org`, `opencorporates.com`, `zoominfo.com`, `apollo.io`, `kompass.com`, `alibaba.com`) so only genuine company-owned domains are attached.
