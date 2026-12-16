# AGROVERSE AI for Android and iOS

Native Expo Router application for the existing FastAPI service. The web app and PWA remain separate.

## Local setup

Use a current Node.js LTS supported by the pinned Expo SDK, pnpm 12.26.0, and the native Android SDK or Xcode on macOS. Install dependencies from this directory with `pnpm install --frozen-lockfile`.

Copy `.env.example` to `.env.local` and set `EXPO_PUBLIC_API_ORIGIN` to the FastAPI origin, without an API path. This value is public in the app bundle. Never put tokens, database URLs, or provider keys in it.

Start the existing backend against an isolated development database using the repository runbook. The examples below assume port 8001.

Start the repository's research worker or scheduler as described in the ASK architecture and operations runbook. Queued jobs remain queued until a worker processes them. For recovery testing, configure the isolated backend with its local inbox email backend.

| Target | API origin |
| --- | --- |
| Android emulator | http://10.0.2.2:8001 |
| iOS simulator | http://127.0.0.1:8001 |
| Physical device | http://YOUR_DEV_COMPUTER_LAN_IP:8001 |

For a device, bind the development API to a reachable interface and restrict access to your trusted network. Android and iOS cleartext exceptions are enabled only when generating a development native build.

## Local native builds

In PowerShell, set `$env:APP_VARIANT = "development"` and the appropriate `$env:EXPO_PUBLIC_API_ORIGIN` before building. Then run `pnpm android` on a configured Android host, or `pnpm ios` on macOS with Xcode and CocoaPods. These commands generate native projects locally. Run `pnpm start` to connect the development client. Use a fresh native build when changing native configuration.

The app identifier is provisionally `com.agroverse.mobile`. Confirm ownership before distribution. `eas.json` contains development, internal preview and store build profiles. Remote EAS builds and store submission require separate authorization and have not been run. Preview and release builds require a public HTTPS origin.

## Workspace

- Home loads authorized RFQs, quotations, orders, shipments, shortlists and conversations.
- Marketplace supports product and supplier searches, filters, pagination, supplier shortlisting and RFQ prefilling. Commodity illustrations are bundled from the existing website and are labeled as illustrative.
- ASK creates private conversations, submits idempotent research requests, polls actual job status, restores history, supports cancellation, uploads private documents and opens authorized document passages. External source links require HTTPS.
- RFQs support draft saving, review and explicit publication. Suppliers can submit quotations. Buyers can accept quotations and separately create an agreed order.
- Orders link to manual shipment records. Authorized users can record milestones and upload private trade documents. The backend validates transitions and permissions.
- Trade Intelligence displays available sourced observations. Notifications are in-app only. No push registration or email delivery is enabled.
- Settings include system/light/dark appearance and English, Hindi and Arabic interface preferences. Navigation and common controls are translated, with English fallback for other text. Arabic uses right-to-left layout direction in workspace screens. Source content is preserved in its original language.

## Authentication and privacy

Login and registration use the existing API. Refresh tokens are kept in OS secure storage and access tokens in memory. Refreshes are serialized and rotated by the backend. Logout clears local credentials and requests server revocation. Recovery uses the existing request/confirm endpoints. A server configured to require a bot challenge must be given an approved mobile challenge integration before registration or recovery can work in that environment. No bypass is provided.

The server remains responsible for permissions, organization isolation, RLS and file validation. Files are selected through native pickers, size/type checked on the device, and uploaded only on user action. Shipment uploads default to private. The app does not log credentials or private document contents.

## Offline behavior

Connectivity is checked periodically. A bundled commodity reference remains available offline. Live listings, private records and research require a connection. No private API response cache or automatic replay of writes is implemented. Failed research submissions retain the idempotency key until the message changes. Users may explicitly save selected RFQ fields in OS secure storage and restore them on the same account. Specifications are excluded, and the local draft is removed on logout or successful server save.

## Verification

Run `pnpm typecheck`, `pnpm lint` and `pnpm test`. Run `pnpm export:android` and `pnpm export:ios` to verify Metro bundles locally. Exports do not produce signed native binaries.

For device acceptance, use synthetic organizations in an isolated backend. Test login and expiry, product search, ASK citations and upload errors, shortlist, RFQ publication, quotation review, order creation, shipment milestones, notifications and cross-organization denial. Test Android back navigation, iOS keyboard behavior, screen readers, Arabic layout, offline/reconnect and physical-device file access. Native builds require installed toolchains and device verification remains separate from bundle export.

Local verification completed with TypeScript, ESLint, 11 automated unit and API-contract tests, peer dependency checks, Expo public/development configuration checks, and Android and iOS Metro/Hermes exports. The SDK dependency check was run in offline mode. No signed binary, emulator, device, live backend acceptance journey or remote push was tested on this Windows host.

## Remaining release requirements

See the [native release audit](store/RELEASE_AUDIT.md), [listing drafts](store/STORE_LISTINGS.md), [screenshot plan](store/SCREENSHOT_PLAN.md), [privacy worksheet](store/PRIVACY_WORKSHEET.md) and [review and rollback](store/REVIEW_AND_ROLLBACK.md). No store submission has been performed.

Confirm app identifiers and branded icon with the owner. Configure an authorized HTTPS staging API and test bot protection, storage, RLS and session revocation against synthetic data. Review complete translations and RTL on physical devices. Add an approved push provider only if separately authorized. Store signing, distribution, privacy disclosures and accessibility review remain release tasks.
