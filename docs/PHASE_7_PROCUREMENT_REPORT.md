# Phase 7 — External Procurement API Report (UK OCDS & EU TED v3)

Executed: `2026-12-30T07:10:35.102863+00:00`

- **UK Contracts Finder OCDS:** fetched `8`, newly saved `0`, status_codes=`{'food': 200, 'rice': 200, 'fruit': 200, 'vegetable': 200}`
- **EU TED Search API v3:** fetched `15`, newly saved `0`, http_status=`200`
- **Total `intel_demand_signals` by source:** `{'AGROVERSE Internal RFQ': 50, 'UNGM': 3, 'UK Contracts Finder (OCDS)': 8, 'EU TED API v3': 15}`
- **Total `intel_demand_signals` by state:** `{'verified': 51, 'unverified': 3, 'unavailable': 22}`

> Expired notices are explicitly tagged `verification_state='unavailable'` so they are never shown as active buying intent.

