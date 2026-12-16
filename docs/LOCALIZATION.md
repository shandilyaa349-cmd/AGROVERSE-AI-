# Localization

## Architecture

The Next.js application uses native Intl formatting and a typed message catalog in `frontend/src/lib/i18n.ts`. No translation service is called. The locale provider detects the browser language on first visit, saves explicit preferences on the device and syncs them to the signed-in account. Account preferences take precedence after sign-in. The document language and direction follow the selection. Arabic uses RTL with isolated numeric and HS-code fields.

English is the fallback. Hindi and Arabic are the initial priority. French, Spanish and Portuguese have the same initial catalog keys and can be expanded progressively. The catalog covers primary navigation, selected homepage content, marketplace and finder headings, commodity labels, RFQ form fields and trade-intelligence headings. Much of the detailed interface, user-written content and help content remains English. No complete translation of the application is claimed. Technical translations require review before a broad launch.

The API validates locale, currency and IANA time zone. Account preferences are private to the user. Organization postal addresses are private to the workspace and editable by workspace managers. Existing organization profile fields hold country and preferred markets. Country identifiers use ISO 3166-1 alpha-2. The code list was generated from pycountry 26.2.16.

## Formatting and data

Dates are stored as UTC timestamps and formatted using the selected time zone where integrated. Currency formatting retains the original quotation currency. The selected currency is a display preference and never changes stored amounts. Mass conversion is explicit and uses kilograms as the base, with one metric tonne equal to 1,000 kg and one pound equal to 0.45359237 kg. Quotation quantities remain unchanged.

The optional conversion endpoint requires an operator-verified rate in `AGROVERSE_FX_RATES_JSON`. Leave it as `[]` to disable conversions. Each entry needs `base`, `quote`, a decimal `rate`, an HTTPS `source_url` on an approved ECB or RBI domain, and a timezone-aware `observed_at`. Only explicit pairs observed within seven days are accepted. Operators must independently verify the source and value. The endpoint does not fetch rates or infer inverse rates. The conversion tool shows the source and timestamp.

Search expands recognized commodity synonyms to canonical English terms for products, companies, RFQs and ASK planning. Identifiers and HS codes remain unchanged. Matching a synonym does not establish a grade or classification. User-entered listing text remains original.

ASK passes the chosen language to the configured synthesis provider. Original citations and URLs remain available. Output quality depends on the model and evidence. Deterministic fallback may remain English. Uploaded document text is extracted locally using existing format handlers, with original passages and locations retained. Owners can add optional localized titles and a language hint. Scanned PDFs require separate OCR, which is not provided here. No external translation of private documents occurs.

In-app notifications translate recognized system templates at read time using the recipient preference. Original text is retained and accessible. Unrecognized templates remain in English. Real email delivery is unchanged.

## Routes and SEO

Existing routes remain stable. Public introductions at `/language/{en,hi,ar,fr,es,pt}` contain translated introductory copy and link to the marketplace and ASK. Their canonical and alternate language links are generated only when a valid site origin is configured. Sitemap inclusion and indexing require the existing production indexing switches. Private pages and staging remain noindex. These introductions do not imply that every linked page is translated.

## Translation maintenance

Add keys to the typed catalog with entries ordered English, Hindi, Arabic, French, Spanish and Portuguese. Missing values fall back to English. `translationInventory()` and the frontend localization test detect missing entries. Add agricultural aliases to the backend catalog and tests, keeping canonical identifiers stable. Review commodity terminology with qualified speakers. Legal and compliance requirements remain linked to original authoritative sources and require qualified review.

## Verification

Run the frontend localization and authentication tests, lint, TypeScript and build. Run `scripts/run_billing_checks.py --localization --migration-roundtrip` with the isolated local PostgreSQL service. The migration adds optional preferences, address and document metadata fields. Downgrading removes those fields and their saved values, so back up before any authorized rollback.

Local verification on 2026-12-16 passed frontend lint, TypeScript, the production build, four authentication/localization unit tests, and four backend localization tests on an isolated PostgreSQL database. The migration upgrade, downgrade and re-upgrade passed. Chromium smoke checks passed language detection, switching, persistence and RTL overflow checks at 375, 390, 768 and 1440 pixels using synthetic API responses. The staging Worker dependency lock was refreshed locally. No live currency, translation or AI provider was verified.
