# Sellbird-inspired agriculture outreach integration

AGROVERSE AI now includes a tenant-scoped Sales & Outreach workspace under
`/outreach` and `/api/v1/outreach`. It adapts workflow ideas observed in the
Sellbird project—staged discovery, evidence-backed contact records, an approval
outbox, reply review, and funnel reporting—to AGROVERSE's existing FastAPI,
PostgreSQL, ASK, authentication, RLS, and email-provider seams.

## Upstream attribution and license

Research was performed against:

- https://sellbird.ai/
- https://github.com/ethanplusai/sellbird

The inspected upstream repository includes an `AGPL-3.0` license. AGROVERSE
does not copy upstream Sellbird source files, assets, prompts, or implementation
code. This change is an original integration of broadly described workflow
patterns and keeps AGROVERSE's existing MIT license unchanged. If upstream code
is copied into a future release, that release must include the applicable
AGPL-3.0 license and source-offer/notice obligations before distribution.

## Implemented boundary

- Marketplace discovery only promotes approved AGROVERSE company listings; it
  never invents a company, person, email address, or buying signal.
- ASK-connected research remains available at
  `/api/v1/outreach-research/prospects/discover` and reuses ASK's existing
  search, fetch, registry, evidence, and lead-score contracts.
- Prospect evidence stores source URLs, claims, excerpts, confidence, and the
  optional originating ASK research job.
- Email verification is represented as a source-backed status signal. A public
  page observation is not treated as consent or deliverability proof.
- Campaigns are draft-first and every outbound message is single-recipient,
  tenant-scoped, and pending approval until a human confirms the exact body.
- Sending is blocked unless the contact is marked verified, opted in with a
  recorded basis, and absent from the suppression list. The existing email
  adapter remains the only delivery boundary.
- Replies are persisted for human review; no reply is automatically sent.

## Verification checklist

Apply Alembic revision `9a1b2c3d4e5f` after the current head and run the backend
tests before enabling the workspace in a deployed environment. The production
email adapter, sender domain, suppression webhook, and database migration must
be configured independently; this feature does not create credentials or send
email during migration.
