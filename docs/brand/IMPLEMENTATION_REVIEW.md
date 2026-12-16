# Brand implementation review

Local verification · 16 December 2026

## Delivered

- Working Field Meridian identity in the header, footer, public information pages, favicon and PWA icons. Trade Rows and Seed Signal are alternative SVG concepts.
- Homepage sourcing message and buyer/supplier actions, feature walkthrough, about page, buyer and supplier solutions, and trade intelligence guide. Existing FAQ and contact workflows remain available.
- Draft plan and campaign previews at `/pricing` and `/campaign-preview`. Both are excluded from indexing and the sitemap. They remain accessible by URL in local builds, so protect or remove them before a public deployment.
- Shared brand tokens, responsive marketing layouts, accessible labels, reduced-motion styling, public metadata and a 1200 × 630 social preview.
- Three local synthetic interface screenshots, 14 editable social templates, channel strategy, 30-day draft calendar and marketing copy.

## File locations

| Area | Files |
| --- | --- |
| Interface | `frontend/src/components/BrandMark.tsx`, `MarketingPage.tsx`, `PublicInfo.tsx`, `HomePageContent.tsx`, `HomeSourcingSearch.tsx`, `Navbar.tsx`, `Footer.tsx`, `MobileNavigation.tsx` |
| Routes and styling | `frontend/src/app/page.tsx`, `layout.tsx`, `about/`, `features/`, `solutions/`, `pricing/`, `campaign-preview/`, `design-tokens.css`, `marketing.css` |
| Content and SEO | `frontend/src/lib/marketing-content.ts`, `frontend/src/lib/seo.ts` |
| Brand assets | `frontend/public/brand/`, `frontend/public/icons/`, `frontend/src/app/favicon.ico`, `frontend/public/sw.js` |
| Documentation and tools | `docs/brand/`, `scripts/build_brand_assets.mjs`, `scripts/check_brand_experience.mjs` |

Paths include shared files with pre-existing changes. Review the repository diff before committing.

## Verification

| Check | Result |
| --- | --- |
| Frontend ESLint | Passed |
| TypeScript | Passed |
| Authentication and SEO unit tests | 3 passed |
| Next.js production build using staging configuration | Passed |
| Local Edge/Chromium browser checks | 60 route/theme/viewport checks passed, including 390px, 768px and 1440px |
| Mobile navigation | Buyer solutions navigation passed |
| Product screenshots and logo variants | Rendered and visually inspected using synthetic fixtures |
| Contrast | Selected light/dark text and action pairs checked in `BRAND_GUIDELINES.md` |

Browser checks used local Next.js output, browser-only synthetic API fixtures and no production data. Physical devices, live integrations and public social previews remain unverified. The checks do not constitute a complete WCAG audit.

## Approval and limitations

Field Meridian is a working choice. Obtain founder approval and trademark clearance before public adoption. Approve copy, photography rights, social channel plans and campaign materials before publication. Set the approved public domain before enabling indexing or checking social preview delivery. Plan details remain drafts and billing is unavailable.

No deployment, external publishing, messages or paid services were used.
