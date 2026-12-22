# Phase 5 public discovery audit

## Changes

- The public preview checks its web and offline settings before loading. Search and fetch explicitly disable paid integrations, and the sidecar avoids configured private search.
- Supplier prices require a matching supplier identity on the fetched page and a same-host HTTPS response. Product results retain the price-table excerpt.
- UNGM notices require a fresh fetch of the same notice and an explicit open or active status. A description heading alone is insufficient. The deadline buffer remains in place.
- Preview results expose partial and unavailable source checks. The client type accepts the new statuses.
- Dated lead references now distinguish documented buyer and supplier roles. References without sufficient role evidence are excluded. Reference contact validation requires matching identity, source, snapshot date and contact evidence.
- Separate trade activities cannot supply each other’s product or destination evidence. Procurement notices require a matching published issuer host for the original-page heuristic, including government sites. Extracted contacts must appear on the source page and match its URL.
- Stored and displayed contacts also require matching company identity on the same HTTPS host. Conflicting contact evidence is withheld from actionable links.

## Verification

Synthetic tests cover authorization switches, paid-provider exclusion, source attribution, notice status and freshness, redirects, role evidence, contact provenance and issuer-host matching. The focused suite covers public discovery, reference leads, buying requirements and sourcing evidence. No live services or production data were used for this audit.

## Limits

The issuer-host and company identity checks remain heuristics. They do not verify legal identity, current purchasing intent or contact ownership. The preview client accepts partial status, but does not yet explain each failed source in the interface.
