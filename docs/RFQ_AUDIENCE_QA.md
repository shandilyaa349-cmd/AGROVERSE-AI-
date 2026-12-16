# Buyer request details and visibility
Tested from staging `ace6ea3e6addb3ab205c31d67d194b503600ee4b` against local Next.js, FastAPI, PostgreSQL 16.16 + pgvector, and the local email adapter. All accounts and trade details were fixtures.

- **Before:** The actual create form accepted only a synthetic title and the existing default inputs. The API returned 201 with rice, HS 100630, IN→AE, 50 mt, FOB, 30 days and supplier visibility enabled.
- **After:** Examples are placeholders only. The existing form requires an explicit category, HS code, quantity, unit, destination, Incoterm and audience. Preferred origin and shipment timeline stay optional. The buyer list distinguishes private and supplier-shared requests.
- **Verification:** The browser regression checked incomplete forms cause no create request; a private synthetic turmeric RFQ retained the entered details after reload, was absent for other buyers and suppliers, and was blocked for signed-out visitors. An explicitly shared request appeared for a supplier; that supplier quoted using the existing form, and the buyer saw the quote after reload.
- No existing rows, API defaults, database policies, provider integrations, layout, or order rules were changed. The new form always submits an explicit visibility value; other API clients keep their existing behavior. Shipment timeline is not a deadline to respond. No hosted tests, email delivery or publish to staging in this verification pass.

Local full browser suite: **24 passed** (including the new RFQ form test). Frontend lint and production build, including TypeScript, passed.
