# Opt-in mobile browser smoke
Run from `tests/e2e` after serving the local frontend with the same API origin as `E2E_BACKEND_URL`. Set `E2E_FRONTEND_URL`, `E2E_BACKEND_URL` and a synthetic `E2E_DEMO_PASSWORD` for the existing test helper. The selected cases intercept API traffic and do not need an account, mail service, production data, or a live provider.

```sh
npm ci
npx playwright install chromium webkit
npx playwright test -c playwright.mobile.config.ts
```

This opt-in configuration leaves default Desktop Chromium CI and existing screenshots unchanged. The fixtures exercise ASK Review Leads → Review Outreach, verify that opening review creates no draft and leaves product/HS/consent blank, and verify that the mocked draft request occurs only after manual confirmation. The second case checks the India–UAE guidance link and confirms it disappears after changing destination.

## Dec 14 verification
Against the unchanged frontend tree from staging `ace6ea3e6addb3ab205c31d67d194b503600ee4b`: two cases passed on Android-size Chromium (Pixel 7 profile, 412×839), two passed on iPhone-size Linux WebKit (iPhone 13 profile, 390×664) and two passed in the desktop regression project. On both mobile profiles, a real Playwright tap emitted a DOM touch event. Linux WebKit may report zero hardware touch points despite that dispatched event; do not interpret it as a physical device. The outreach warning was visible with no horizontal overflow in both mobile profiles. Desktop screenshot names were not changed.

This is local browser emulation with synthetic API responses, not a physical Android or iPhone, Mobile Safari, hosted staging, native keyboard or PDF-opening check. No outreach or delivery was performed. No application code changed.

## Dec 15 combined regression

Both cases passed again on each phone-size browser profile. The desktop suite passed 24 cases; the clean Playwright workspace passed its standalone TypeScript check.
