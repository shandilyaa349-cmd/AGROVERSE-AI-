# AGROVERSE AI — ASK AI 100 Acceptance Tests Report

**Total Scenarios:** `100` · **Passed:** `100` · **Failed:** `0`
**Live Ollama SSE TTFT:** `624.23 ms` · **Total Latency:** `2812.34 ms` (`35 tokens`)
**RAM:** `7.82 GB` total (`0.79 GB` free before → `0.89 GB` free after)

| # | Area | Scenario | Status | Latency (ms) | Detail |
| ---: | :--- | :--- | :--- | ---: | :--- |
| 1 | Chat | Detect English language | `PASS` | 0.26 | True |
| 2 | Chat | Detect Hindi Devanagari | `PASS` | 0.01 | True |
| 3 | Chat | Detect Hinglish | `PASS` | 0.01 | True |
| 4 | Chat | Detect Arabic | `PASS` | 0.0 | True |
| 5 | Chat | Detect French | `PASS` | 0.0 | True |
| 6 | Chat | Detect Spanish | `PASS` | 0.01 | True |
| 7 | Chat | Detect Portuguese | `PASS` | 0.01 | True |
| 8 | Chat | Live Ollama SSE token streaming | `PASS` | 2812.37 | TTFT=624.23ms total=2812.34ms tokens=35 |
| 9 | Chat | Duplicate client_request_id rejected (409) | `PASS` | 52.11 | True |
| 10 | Chat | Empty message content rejected (422) | `PASS` | 29.73 | True |
| 11 | Chat | Model router selects fast model | `PASS` | 0.58 | True |
| 12 | Chat | Model router selects reasoning model | `PASS` | 0.29 | True |
| 13 | Chat | Model router blocks 70B on 8GB host | `PASS` | 0.11 | True |
| 14 | Chat | Model router detects vision model | `PASS` | 0.03 | True |
| 15 | Chat | Model router detects embedding model | `PASS` | 0.02 | True |
| 16 | Search | Intent: export duty -> regulation | `PASS` | 0.02 | True |
| 17 | Search | Intent: phytosanitary -> regulation | `PASS` | 0.01 | True |
| 18 | Search | Intent: mixed duty+exporters -> regulation | `PASS` | 0.02 | True |
| 19 | Search | Intent: buyers -> company_discovery | `PASS` | 0.01 | True |
| 20 | Search | Intent: suppliers -> company_discovery | `PASS` | 0.02 | True |
| 21 | Search | Intent: price trend -> trade_research | `PASS` | 0.01 | True |
| 22 | Search | Intent: general trade -> general | `PASS` | 0.01 | True |
| 23 | Search | Intent: empty -> general | `PASS` | 0.0 | True |
| 24 | Search | SearchRequest defaults to auto | `PASS` | 0.03 | True |
| 25 | Search | Curated fallback sets degraded=True | `PASS` | 0.66 | True |
| 26 | Search | Curated fallback sets search_status | `PASS` | 0.29 | True |
| 27 | Search | TinyFish-only unauthorized status | `PASS` | 0.02 | True |
| 28 | Search | Trailing-dot official domain normalized | `PASS` | 0.04 | True |
| 29 | Search | Trailing-dot aggregator normalized | `PASS` | 0.22 | True |
| 30 | Search | Live route-preview API responds 200 | `PASS` | 105.98 | True |
| 31 | Research | Credibility: international_org | `PASS` | 0.0 | True |
| 32 | Research | Credibility: official_gov | `PASS` | 0.0 | True |
| 33 | Research | Credibility: trade_body | `PASS` | 0.0 | True |
| 34 | Research | Credibility: news_trade | `PASS` | 0.0 | True |
| 35 | Research | Credibility: aggregator low score | `PASS` | 0.0 | True |
| 36 | Research | Credibility: blocks spoofed title | `PASS` | 0.0 | True |
| 37 | Research | Credibility: missing host safe | `PASS` | 0.0 | True |
| 38 | Research | Claim verified exact number | `PASS` | 0.0 | True |
| 39 | Research | Claim rejects fabricated $999B | `PASS` | 0.0 | True |
| 40 | Research | Claim rejects 5% vs 6.5% | `PASS` | 0.0 | True |
| 41 | Research | Claim detects snippet Indicative -> estimate | `PASS` | 0.0 | True |
| 42 | Research | Claim missing source -> unavailable | `PASS` | 0.0 | True |
| 43 | Research | Compare: currency vs % no false conflict | `PASS` | 0.0 | True |
| 44 | Research | Report separates Verified/Estimates/Unavailable | `PASS` | 0.0 | True |
| 45 | Research | Report strips javascript: URLs | `PASS` | 0.0 | True |
| 46 | Browser | Multi-member gzip decompression | `PASS` | 1.69 | True |
| 47 | Browser | Raw deflate decompression | `PASS` | 1.21 | True |
| 48 | Browser | Reject chained Content-Encoding | `PASS` | 1.42 | True |
| 49 | Browser | Handle 304 empty body cleanly | `PASS` | 1.56 | True |
| 50 | Browser | Block redirect to loopback SSRF | `PASS` | 1.61 | True |
| 51 | Browser | Reject HTTP 101 upgrade | `PASS` | 0.54 | True |
| 52 | Browser | Block file:// scheme | `PASS` | 0.06 | True |
| 53 | Browser | Block cloud metadata IP | `PASS` | 0.03 | True |
| 54 | Browser | Block IPv6 loopback | `PASS` | 0.17 | True |
| 55 | Browser | Block userinfo URL trick | `PASS` | 0.03 | True |
| 56 | PDF/DOCX | DOCX extracts heading & table | `PASS` | 2.72 | True |
| 57 | PDF/DOCX | DOCX table survives chunking | `PASS` | 0.62 | True |
| 58 | PDF/DOCX | DOCX preserves wider body rows | `PASS` | 0.38 | True |
| 59 | PDF/DOCX | DOCX simple paragraph extraction | `PASS` | 0.26 | True |
| 60 | PDF/DOCX | DOCX missing document.xml rejected | `PASS` | 0.08 | True |
| 61 | PDF/DOCX | Corrupt PDF rejected cleanly | `PASS` | 190.36 | True |
| 62 | PDF/DOCX | Empty TXT rejected cleanly | `PASS` | 0.05 | True |
| 63 | PDF/DOCX | TXT preserves line ranges | `PASS` | 0.1 | True |
| 64 | PDF/DOCX | TXT chunking retains content | `PASS` | 0.07 | True |
| 65 | PDF/DOCX | Unsupported extension rejected | `PASS` | 0.01 | True |
| 66 | Excel/CSV | XLSX extracts header & rows | `PASS` | 8.39 | True |
| 67 | Excel/CSV | XLSX preserves sheet title | `PASS` | 5.4 | True |
| 68 | Excel/CSV | XLSX multi-sheet extraction | `PASS` | 7.76 | True |
| 69 | Excel/CSV | XLSX chunking keeps rows | `PASS` | 5.54 | True |
| 70 | Excel/CSV | CSV extracts line ranges | `PASS` | 0.09 | True |
| 71 | Excel/CSV | CSV extracts pipe rows | `PASS` | 0.02 | True |
| 72 | Excel/CSV | CSV UTF-8-SIG Hindi text | `PASS` | 0.02 | True |
| 73 | Excel/CSV | Corrupt XLSX rejected | `PASS` | 0.04 | True |
| 74 | Excel/CSV | Lexical rank handles Hindi | `PASS` | 0.06 | True |
| 75 | Excel/CSV | Lexical rank empty query safe | `PASS` | 0.01 | True |
| 76 | Image/OCR | OCR disabled flag respected | `PASS` | 0.02 | True |
| 77 | Image/OCR | OCR disabled returns no fake text | `PASS` | 0.01 | True |
| 78 | Image/OCR | Vision opt-in defaults off | `PASS` | 0.01 | True |
| 79 | Image/OCR | Image without OCR raises cleanly | `PASS` | 0.03 | True |
| 80 | Image/OCR | Classify agricultural certificate | `PASS` | 5.92 | True |
| 81 | Image/OCR | Classify bill of lading | `PASS` | 0.54 | True |
| 82 | Image/OCR | Classify commercial invoice | `PASS` | 0.59 | True |
| 83 | Image/OCR | Classify RFQ / quotation | `PASS` | 0.52 | True |
| 84 | Image/OCR | Classify import/export & IEC | `PASS` | 0.39 | True |
| 85 | Image/OCR | No false hit on cocoa/specific | `PASS` | 0.4 | True |
| 86 | History | List conversations returns created | `PASS` | 34.86 | True |
| 87 | History | Rename conversation persists | `PASS` | 34.95 | True |
| 88 | History | Edit user message persists | `PASS` | 89.23 | True |
| 89 | History | Branch conversation up to msg | `PASS` | 60.28 | True |
| 90 | History | RAG status reports honestly | `PASS` | 1.24 | True |
| 91 | Agri | Block non-agri goods | `PASS` | 1.15 | True |
| 92 | Agri | Map basmati rice to HS 100630 | `PASS` | 33.48 | True |
| 93 | Agri | Map Hinglish haldi -> turmeric | `PASS` | 2.31 | True |
| 94 | Agri | Preserve India -> UAE direction | `PASS` | 2.0 | True |
| 95 | Agri | Detect real host hardware specs | `PASS` | 0.26 | True |
| 96 | Security | Stream route uses ai_job rate bucket | `PASS` | 0.01 | True |
| 97 | Security | Cross-tenant stream blocked (404) | `PASS` | 28.13 | True |
| 98 | Security | Cross-tenant branch blocked (404) | `PASS` | 30.84 | True |
| 99 | Security | Anonymous route-preview blocked (401) | `PASS` | 9.4 | True |
| 100 | Security | Checkpoints survive final merge | `PASS` | 0.07 | True |
