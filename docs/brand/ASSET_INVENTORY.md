# Brand asset inventory

All assets are local working drafts. Rebuild with `node scripts/build_brand_assets.mjs` from the repository root using the frontend’s installed Sharp dependency.

| Asset | Location | Status |
| --- | --- | --- |
| Field Meridian | `frontend/public/brand/field-meridian-*.svg` | Recommended working concept, square and horizontal, light and dark |
| Trade Rows | `frontend/public/brand/trade-rows-*.svg` | Alternative concept, four variants |
| Seed Signal | `frontend/public/brand/seed-signal-*.svg` | Alternative concept, four variants |
| PWA and favicon | `frontend/public/icons/` and `frontend/src/app/favicon.ico` | Field Meridian, 192px, 512px, maskable and ICO |
| Social preview | `frontend/public/brand/social-preview.svg` and `.jpg` | 1200 × 630, used by public metadata when an approved origin exists |
| Product previews | `frontend/public/brand/screens/` | Optimized local interface screenshots using synthetic browser fixtures; originals in `docs/brand/screens/` |
| Social templates | `docs/brand/templates/` | 14 editable SVGs, landscape and square for seven content types |
| Copy and calendar | `docs/brand/MARKETING_COPY.md`, `docs/brand/CONTENT_CALENDAR.md` | Drafts awaiting approval |

Template types cover commodity highlights, education, feature announcements, sourcing guides, intelligence insights, company updates and product demonstrations. Edit SVG text and check its length at the intended size. Export locally after review. The templates contain draft labels.

Keep trademark clearance, image rights, accessibility checks and source verification in the approval record. No third-party logos or customer testimonials are included.

Capture updated screenshots with `node scripts/check_brand_experience.mjs --capture` after building the local QA frontend. The script uses browser-only synthetic fixtures and does not connect to a live API. Preview routes for draft plans and campaigns are unindexed and should be protected or removed before public deployment. Search indexing controls do not restrict access.
