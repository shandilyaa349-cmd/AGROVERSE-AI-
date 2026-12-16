# Design system review

Reviewed locally on 15 December 2026. The interface retains the forest-green and ivory identity, with a dark palette and a System, Light or Dark appearance preference saved on the device.

## Changes

- `frontend/src/app/design-tokens.css` and `globals.css` define semantic colors, spacing, shared control states, focus styles, responsive behavior and reduced-motion transitions.
- `frontend/src/app/layout.tsx`, `components/ThemeProvider.tsx`, `components/Navbar.tsx` and the settings page provide theme initialization and selection. Local Geist font files and their license are in `frontend/src/app/fonts/`.
- Shared components and pages under `frontend/src/components/` and `frontend/src/app/` use the theme roles for navigation, forms, cards, status messages, marketplace and research views. The homepage uses a responsive agricultural image. Illustrative photos and demo records remain labeled.
- `frontend/src/lib/use-dialog-focus.ts` supports keyboard focus in dialogs. ASK navigation and shared outreach dialogs use focus handling.
- `frontend/public/sw.js` and `offline-shell.html` support a themed offline shell and cache static assets without caching private navigation or API responses.
- `DESIGN.md` documents the tokens and component states. The three design smoke scripts under `tests/e2e/` provide repeatable local checks.

## Verification

| Check | Result |
| --- | --- |
| Frontend ESLint | Passed |
| TypeScript no-emit check | Passed |
| Auth session tests | 4 passed |
| Next.js production build | Passed |
| Local visual smoke test | Passed at 375, 390, 768, 1024 and 1440 pixels |
| Automated accessibility scan | 8 routes in light and dark at 390 pixels, no axe violations reported |
| PWA theme and offline smoke test | Passed |
| Additional signed-out checks | 20 route, width and theme combinations passed without observed overflow or page errors |

The visual tests used local Edge and synthetic API responses. They cover core screens at all five widths and additional routes at mobile and desktop widths. Screenshots are in [artifacts/design-review](../artifacts/design-review/), including [desktop homepage](../artifacts/design-review/home-1440-light.png), [mobile homepage](../artifacts/design-review/home-390-light.png), [dark ASK](../artifacts/design-review/ask-390-dark.png) and [dark marketplace](../artifacts/design-review/products-1440-dark.png).

## Local performance observations

One development-server navigation per route was measured before and after. Times are milliseconds. These samples are sensitive to compilation, cache and machine load.

| Route | Before DOM / load | After DOM / load |
| --- | --- | --- |
| Home | 480 / 902 | 559 / 1436 |
| Products | 661 / 1301 | 408 / 1368 |
| ASK | 481 / 1085 | 280 / 943 |

The homepage load sample increased. The responsive hero asset is approximately 246 KB, compared with the previous 423 KB asset. Repeat measurements against a production build before drawing performance conclusions.

## Remaining verification

Automated scans do not certify WCAG 2.2 AA. Manual screen-reader and keyboard testing across the full application, installed PWA testing on iOS and Android, and repeatable production-build performance measurements remain useful. Local fixture checks do not verify live provider behavior or production infrastructure.
