# Phase 6 — Contact Coverage Report (Clean Verified Real Data)

## Clean Real Agricultural Contact Coverage (Before vs After Phase 6)
| Metric | Clean Phase 5 Baseline (Post-Quarantine) | Phase 6 After | Net Real Gain |
|---|---:|---:|---:|
| Active non-quarantined companies | 849 | 849 | 15 Wikidata noise rows quarantined |
| Real official websites | 1 | **5** | **+4 real Indian rice exporter websites** |
| Real public business emails (`mx_valid`) | 0 | **4** | **+4 MX-validated emails** |
| Real public business phones | 0 | **4** | **+4 published phones** |

## Real Verified Emails (All `mx_valid` via `dnspython`, `deliverability_confirmed=False`)
| Company | Website | Email | MX Status | Phone(s) |
|---|---|---|---|---|
| Shree Krishna Rice Mills | https://www.skrmindia.com/ | `info@skrmindia.com` | `mx_valid` (Google Workspace) | `+919718647867` |
| Kumud Group | https://kumudgroup.com/ | `admin@kumudgroup.com` | `mx_valid` (Google Workspace) | `+919005388815`, `9670448844` |
| SS Global Foods | https://www.ssglobalfood.com/ | `info@ssglobalfood.com` | `mx_valid` (Google Workspace) | `+971 58 985 7808` |
| Virasat Internationals | https://www.virasatinternationals.com/ | `sales@virasatinternationals.com` | `mx_valid` (Google Workspace) | `+91-8222066011` |

## Technical Blocker on Automated Search Discovery (Honest)
- **DuckDuckGo HTML (`html.duckduckgo.com/html/`):** returned anti-bot `HTTP 202` (requests 1–50) and `HTTP 403` (requests 51–60) during the 60-company batch. Execution was stopped cleanly without bypassing anti-bot challenges.
- **Path to scale to 300–500+ contacts:** Deploy self-hosted **SearXNG** (or an official Search API such as Brave Search API / Bing Web Search / SerpAPI free tier) and/or ingest permitted government/association exporter directories (e.g., APEDA).
