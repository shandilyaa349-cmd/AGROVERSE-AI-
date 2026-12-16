# Mobile and PWA behavior

The mobile navigation appears up to 800px. More opens a keyboard-accessible dialog for secondary features and installation. Desktop navigation remains available. The ASK composer adapts to the visual viewport when a software keyboard reduces the available space.

## Installation and offline use

The manifest uses a stable app ID, standalone display, a root start URL, and regular and maskable icons. Use **Install app** in More or the footer. Supported browsers show their native installation prompt. Safari users can use Share → Add to Home Screen. The app does not repeatedly prompt for installation.

Service workers register in production builds on a secure origin or localhost. The worker caches public build assets, commodity images, icons and the offline page. It does not cache API responses, authenticated requests, navigation responses or private downloads. Offline navigation shows a retry page. Live searches, research and account changes require a connection. Retry after reconnecting. The worker waits for an explicit update action before activating an update and reloading the page.

Logout clears local credentials and relevant workspace drafts and retry state, then replaces the current document. Authentication is rechecked when a page is restored from the browser back-forward cache. In-app notifications support read and unread states. Push delivery is not configured and no notification permission is requested.

## Local verification

Build and start the frontend on `127.0.0.1:3028`, then run `node mobile-pwa-smoke.cjs` from `tests/e2e`. Set `PWA_TEST_URL` to use another local server and `PWA_TEST_BROWSER` to point to a Chromium executable. The default is the installed Windows Edge executable. The test uses synthetic API responses and a loopback proxy to exercise service-worker updates. It never sends notifications or contacts production services.

The smoke test covers 375, 390, 430 and 768px layouts, search/back navigation, ASK draft recovery, RFQ creation navigation, quote cards, manual order milestones, notifications, logout, login, offline navigation and reconnect, cache inspection, update activation and a simulated installation prompt. It also checks iOS installation instructions and landscape layout using Chromium emulation. Screenshots are written to `artifacts/mobile-pwa`.

## Performance and limitations

Local production-build measurements used a fresh Chromium context at 390px with synthetic API responses and service workers blocked. Each before and after figure is one run, so timing differences are noisy.

| Page | DOMContentLoaded before / after | JavaScript transfer before / after |
| --- | --- | --- |
| Home | 291 / 247 ms | 181,062 / 184,979 bytes |
| Products | 89 / 71 ms | 225,889 / 229,604 bytes |
| ASK | 128 / 62 ms | 214,373 / 218,028 bytes |

The throttled homepage smoke run took 696 ms to DOMContentLoaded with simulated 150 ms latency and 1.6 Mbps download. Run `node mobile-pwa-perf.cjs` for local paint, layout shift and interaction samples.

| Page | Lab LCP | Lab CLS | Maximum sampled interaction |
| --- | --- | --- | --- |
| Home | 752 ms | 0.0007 | 40 ms |
| Products | 632 ms | 0.0138 | 24 ms |
| ASK | 384 ms | 0 | 24 ms |

The interaction samples come from opening More and do not establish field INP. These are local lab measurements, not field Core Web Vitals. Real-device installation, iOS Safari behavior, software keyboards, screen readers and device-specific performance still need physical-device verification. Playwright WebKit was unavailable locally.
