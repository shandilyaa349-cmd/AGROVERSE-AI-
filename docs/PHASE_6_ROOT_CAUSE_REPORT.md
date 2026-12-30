# Phase 6 — Root-Cause Investigation Report

## Why Phases 4 & 5 Left Real Website & Email Coverage at Effectively `0`

Every root cause below was verified directly against the live PostgreSQL database (`127.0.0.1:5439`) and live HTTP probes before applying fixes:

1. **Root Cause 1 — All 8 prior websites & 2 emails were Wikidata noise / placeholders:**
   - `Bananarama` (`AE`) → `http://www.bananarama.co.uk/` (British pop group)
   - `Shire of Banana` (`AE`) → `http://www.banana.qld.gov.au/` (Australian shire)
   - `The Onion` (`NL`) → `http://www.theonion.com/` (satire publication)
   - `Rice University` (`GB`) → `https://rice.edu` (US university)
   - `Charles M. Rice` (`GB`) → `https://www.rockefeller.edu/...` → email `example@host.com` (placeholder)
   - `Onion Soup Interactive` (`NL`) → `https://www.onionsoupinteractive.com` → 7 `*@sentry.wixpress.com` error-tracking addresses
   - `Angers` (`SA`) → `http://www.angers.fr` (French city)
   - `Rice` (`GB`) → `https://www.springer.com/...` (academic journal)
   - **Fix:** Non-destructively quarantined noise rows (`role_hint="quarantined"`, `verification_state="unavailable"`, bogus websites/emails cleared).

2. **Root Cause 2 — Exact-match email blocklist bypassed subdomains & Sentry hashes:**
   - `_IGNORED_EMAIL_DOMAINS` checked `domain not in _IGNORED_EMAIL_DOMAINS`, so `sentry.wixpress.com` bypassed `wixpress.com`, and `example@host.com` bypassed `example.com`.
   - **Fix:** Implemented `is_valid_public_email()` with suffix subdomain blocking, hex-hash local rejection, `noreply@` / `example@` / `host.com` filtering, and image-extension rejection.

3. **Root Cause 3 — Missing search engine integration:**
   - `company_intel` only queried `Wikidata P856` (which covers Wikipedia entities, not SMB agricultural exporters/importers) and never used the free DuckDuckGo HTML search already present in `app/trade_ai/ask/providers.py`.
   - Live probe confirmed **`https://html.duckduckgo.com/html/` returns `HTTP 200` (`31,940` bytes)** from this host.
   - **Fix:** Built `backend/app/services/company_intel/website_discovery.py` with DuckDuckGo HTML search, strict directory rejection (`zaubacorp`, `tofler`, `indiamart`, `linkedin`, `dnb`, `bloomberg`, `gleif`, etc.), SSRF checks, and normalized domain-token ownership scoring.

4. **Root Cause 4 — Single-page homepage extraction missed `/contact` & `/about` pages:**
   - **Fix:** Upgraded `PublicWebsiteMetaProvider` to extract `mailto:`, `tel:`, JSON-LD, and follow up to 2 same-origin `Contact`/`About`/`Enquiry` links (SSRF + `robots.txt` guarded).

5. **Root Cause 5 — Zero external demand signals:**
   - All `50` rows in `intel_demand_signals` were `internal_rfq` because `public_market_preview()` refreshed asynchronously in the background.
   - **Fix:** Synchronously probed UNGM public procurement notices and persisted verified status (explicitly marking expired notices `unavailable`).
