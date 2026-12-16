# Personalized sourcing recommendations

## Architecture and data

The signed-in `/sourcing` workspace uses the FastAPI `/api/v1/sourcing` endpoints and PostgreSQL. It ranks approved marketplace products, supplier profiles with approved listings, registered buyer profiles, and explicitly public open RFQs. It excludes the caller's organization and demo records by default. Demo inclusion is an explicit option. These are marketplace declarations, not independent evidence of stock, capacity, purchase intent, or legal compliance. Researched external leads are not represented as registered buyers.

The service reads a bounded window of up to 500 recent candidates per type, then filters, scores, deduplicates and paginates. Counts and saved-search checks cover this window only. Supplier results are based on the best matching listing for each company. Review public profile/listing details for the source record. Identity status uses current reviewed evidence, and does not verify a product or a transaction. Listing update time and identity review time are displayed separately. Public identity evidence includes its scope, status, checked date and an optional public source link. Private documents are excluded.

Preferences start from the organization's declared category when available. Personal settings, feedback and saved searches are scoped to both user and organization. Users can clear feedback, disable its collection, edit weights, or clear filters. Feedback only affects that user's ranking or visibility. No external AI call is needed for ranking. The question-to-filter parser uses the existing deterministic ASK planner and asks users to review its proposed filters. ASK handoff preserves the user's criteria for further discussion.

## Matching rules

Default factor weights are commodity 35, location 20, quantity 20, specification 15, identity verification 10 and price 10. Only requested factors participate, except the default preference for reviewed identity. Users can adjust weights from 1 to 100. The score is matched weight divided by requested weight, rounded to a whole percentage. Coverage is known weight divided by requested weight. Unknown factors earn no points. A known conflict excludes a record; requiring reviewed identity also excludes records without current reviewed identity. With no requested factors the score is unavailable.

Commodity uses declared category, HS prefix and title tokens. Location uses declared origin and destination markets; a declared global market matches any destination. For buyers, destination matches the registered country and does not establish a sourcing preference. Quantity compares the listed minimum order quantity to the requested amount using exact mass conversions. It cannot establish available capacity. Specification matching checks for the requested phrase in listing text and still requires confirmation. Price compares indicative USD values only when units match. A maximum is confirmed only when the listed upper bound fits. Other currencies and missing price bases remain unknown. Buyer and RFQ records may lack supplier-specific fields. Verify the actual requirements and terms before acting.

Useful feedback ranks ahead of neutral results, not-useful ranks below neutral, and hidden records are excluded. Within each group, score, coverage and update time order results. These percentages are explanatory heuristics, not probabilities or trust ratings.

## APIs and saved searches

All endpoints require an authenticated workspace with `marketplace.read` permission.

| Method | Path under `/api/v1/sourcing` | Purpose |
| --- | --- | --- |
| POST | `/parse` | Propose editable filters from a trade question |
| GET, PUT, DELETE | `/preferences` | Read, update or reset personal preferences |
| POST | `/recommendations/{kind}` | Page through products, suppliers, buyers or RFQs |
| GET | `/topics` | Curated research prompts |
| PUT, DELETE | `/feedback` | Record a decision or clear personal feedback |
| GET, POST | `/searches` | List or create named searches |
| PATCH, DELETE | `/searches/{id}` | Pause, resume, mark read or delete |

Recommendation requests accept `offset`, `limit` and an optional owned `search_id` to show new matches. Search creation establishes a baseline. The existing scheduler checks active searches daily, locks due rows, and records new IDs once. It creates in-app notifications only. Failed checks retry after ten minutes and access loss pauses the search. A scheduler worker must be enabled for checks to run. The candidate window can omit older matches, and changes to an already-seen record do not generate another alert.

## Security and operations

Private settings are protected by PostgreSQL row-level policies and ownership checks. Public projections are explicitly restricted to approved public records; private RFQs, contacts and documents are not returned. An organization cannot read another user's saved searches or preferences. Comparison and inquiry actions use existing permission-controlled workflows. Preparing an RFQ or inquiry does not publish or send it. No external notifications or paid providers are enabled by this feature.

Apply the sourcing migration before using the API. Verify runtime-role RLS, scheduler configuration, notification delivery in-app, and the UI with two synthetic organizations in staging. Run `python scripts/run_billing_checks.py --sourcing --migration-roundtrip` with the repository's backend environment against an isolated local PostgreSQL instance. The runner creates and removes a temporary test database. Keep credentials in server-side configuration.

## Quality and limitations

Synthetic tests cover conflicts, unknowns, comparable units, privacy, alert deduplication and ranking. A six-candidate synthetic fixture has precision at three of 1.0 against manually assigned labels. This small constructed example does not measure real-world relevance. Gather consented relevance judgments before tuning weights. No semantic model, external lead discovery, live capacity verification or automatic purchasing is added. Curated research prompts do not assert market facts.
