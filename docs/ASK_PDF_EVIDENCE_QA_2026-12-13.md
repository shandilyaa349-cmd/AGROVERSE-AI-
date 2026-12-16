# ASK PDF evidence regression — 2026-12-13

Base: staging `cad90e4a67e17f54c55e716d50afe9e55a735233`. This is local QA, not a push, deployment, or production sign-off.

- Reproduced: the authenticated download returned a valid PDF but omitted structured source evidence absent from the AI narrative.
- Change: the existing endpoint adds source evidence scoped to the same job and organization. The renderer labels field, registry, contact and research sources with known observation dates, preserves provenance and limitations, and embeds printable HTTP(S) links. It does not fetch the links. Missing buyer identity, listing expiry and capacity are not filled in. No UI or database schema change.
- Test: a synthetic 1121 Steam research job uses distinct grade, registry, contact and citation URLs, independently of the narrative. The test extracts text and link targets, validates a wrapped long URL, excludes a non-web link and the peer's private evidence, and confirms a peer gets HTTP 404 for the PDF.
- Retest: 8 ASK API tests passed using PostgreSQL 16.16 with pgvector and a non-superuser runtime role. Focused Ruff checks passed. A rendered one-page synthetic example was inspected locally.
- Hosted Worker CPU/memory and live deployment were not measured. No production data, credentials, provider, storage, or outreach was used.
