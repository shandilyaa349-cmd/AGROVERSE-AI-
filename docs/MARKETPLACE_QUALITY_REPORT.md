# Marketplace data quality and verification

## Workflow

Suppliers submit verification records and private supporting files. A moderator or administrator from a separate organization reviews the evidence, records a reason and chooses verification, rejection or clarification. A connector result supplies evidence for review and never grants a badge. Reviews retain the reviewer and timestamp. Expired or overdue reviews return to the review queue.

Public profiles show the specific reviewed scope, date, expiry and an optional public source link. Private identifiers and evidence files remain restricted. A phytosanitary document review does not establish company identity. Identity checks do not establish stock, prices, shipment capacity or buyer intent.

Buyers can opt in to associating their public RFQs with their company profile. Private RFQs remain excluded. Quality flags create review cases for possible duplicates, incomplete records and classification concerns. Moderators can resolve, dismiss or request clarification with a recorded reason. Flags do not establish misconduct.

## Data quality and provenance

Country names and supported units are normalized. Supported HS 2022 subheadings are checked, with conflicting titles and reversed price ranges rejected. National extensions and classifications outside the curated reference need review. Duplicate detection uses normalized company names and country, or listing title, company, HS code and origin.

ASK displays claim sources, retrieval dates and freshness where available. Dataset approval requires a dated source and a separate explicit review action. Edited research rows require review again. Marketplace records and research observations remain distinct.

The reference is a limited subset of the [UN Statistics Division classification](https://unstats.un.org/unsd/econstats/classifications/econ/structure?classificationId=2089&language=EN). It does not validate every national tariff extension. Prices in existing listings use USD and no exchange-rate conversion is performed. Source freshness uses a 180-day heuristic, and identity reviews are due again after 365 days or their stated expiry, whichever comes first.

## Main changed files

- `backend/alembic/versions/7e4a91c2f806_marketplace_quality.py`
- `backend/app/core/country_reference.py` and `backend/app/services/marketplace_quality.py`
- `backend/app/models/compliance.py`, `backend/app/models/marketplace.py`, `backend/app/schemas/catalog.py`, `backend/app/schemas/compliance.py`
- `backend/app/api/v1/admin.py`, `catalog.py`, `verification.py`, `rfqs.py`, `leads.py`, `auth.py`, `outreach.py` and `backend/app/api/ask.py`
- `backend/app/main.py`, `backend/app/trade_ai/schemas.py`, `matching.py`, `ask/orchestrator.py`
- `frontend/src/app/admin/page.tsx`, `verification/page.tsx`, `companies/[id]/page.tsx`
- `frontend/src/components/DashboardManagement.tsx`, `ask/AskResultsPane.tsx`, `frontend/src/lib/types.ts`, `ask-types.ts`, `ask-api.ts`
- `backend/tests/test_marketplace_quality.py`, `test_marketplace_upgrades.py`, `test_finder_api.py`, `test_pass4_system.py`, `test_outreach_section_c.py`, and `tests/e2e/marketplace-quality-smoke.cjs`

Paths grouped after a directory prefix refer to that directory. The working tree already contained other changes, which were preserved.

## Verification and limitations

Synthetic PostgreSQL acceptance tests cover submission, independent review, restricted evidence access, expiry, duplicate listings, invalid HS codes, buyer RFQ consent and AI dataset review. Local browser smoke tests use mocked responses at 390, 768 and 1440 pixels. Live registries, document authenticity, national tariff classifications and moderation policy require authorized staging verification. No production access, deployment, email delivery or paid API calls were performed.

The full isolated backend run passed 333 tests with 3 skipped. After the final duplicate-detection and source-display changes, the focused marketplace and ASK run passed 14 tests. Frontend ESLint, TypeScript, two auth unit tests and the production build passed. The local browser smoke test passed at all three widths. Ruff passed on the changed Python files and Alembic reported a single head.

## Listing trade details

Suppliers can open the product form from the marketplace’s **List a product**
action or `/dashboard?workspace=manage#product-manager`. The form accepts
optional available quantity in the listing unit, GST percentage, Incoterm and
edition, named place, lead time and payment terms. Company GSTIN remains in the
company profile. These are supplier-declared values and do not verify tax
applicability or registration.

Product inquiries can include requested quantity, unit, destination, preferred
trade terms and selected confirmation topics. Sending requires explicit review
and uses the existing inquiry permissions. No Google Forms account is connected.
The listing migration is `6d82f9a4c1e7`. The isolated migration and listing
create/update, validation and cross-organization denial tests passed.
