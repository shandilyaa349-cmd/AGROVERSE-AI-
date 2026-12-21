# Native store release audit

The current Android assessment and build instructions are in [Google Play readiness](GOOGLE_PLAY_READINESS.md). The historical notes below describe the 16 December review.

Reviewed 16 December 2026. Local preparation only. No store submission, remote build or cloud change has been authorized.

## Configuration

| Item | Status | Evidence or action |
| --- | --- | --- |
| App name, identifier | NEEDS FOUNDER INPUT | AGROVERSE AI, com.agroverse.mobile on both platforms. Confirm ownership and uniqueness in both consoles before first submission. |
| Version | READY | 0.1.0, Android versionCode 1, iOS buildNumber 1. Increment for each uploaded build and preserve unique build numbers. |
| Android target | READY | RN Gradle defaults compile SDK 37, target 36, minimum 24. Verify the final merged AAB. Play requires API 36 for new apps and updates from 31 August 2026. |
| iOS | READY | Expo SDK 58 supports iOS 16.4+; Expo specifies Xcode 26.4+. Apple requires Xcode 26 / iOS 26 SDK or later since 28 April 2026. Verify final archive. |
| Build profiles | READY | development and internal preview; production profile produces Android AAB and iOS store archive when separately authorized. No submit profile. |
| API origin | BLOCKED | Set EXPO_PUBLIC_API_ORIGIN to the approved public HTTPS API origin in the build environment. Preview/production configuration rejects local and placeholder origins. No production origin was supplied. |
| Signing | BLOCKED | Play developer account, upload key and Play App Signing enrollment; Apple Developer membership, bundle registration, distribution certificate and provisioning profile. Use managed signing or secure secret storage. Never commit keys. |
| Branding | NEEDS FOUNDER INPUT | Existing brand mark used for RGB 1024 iOS icon, Android adaptive foreground, splash and Play feature graphic. Confirm final brand approval and ownership. |
| Privacy and policies | NEEDS FOUNDER INPUT | Complete PRIVACY_WORKSHEET.md with deployed configuration and working public URLs. |
| Screenshots | NOT TESTED | See SCREENSHOT_PLAN.md. Tablet support is enabled. |
| Device and native builds | NOT TESTED | Android SDK/JDK and macOS/Xcode devices are unavailable on this host. Metro exports are not signed builds. |
| Dependency audit | NEEDS FOUNDER INPUT | pnpm audit --prod reported two moderate advisories for minimatch 10.2.6 through @expo/fingerprint. These concern build tooling. Review upstream updates and rerun the audit before release. |

Audit references — [glob amplification](https://github.com/advisories/GHSA-g3hv-75wg-m249) and [escape matching](https://github.com/advisories/GHSA-c859-jr93-m5j4). No forced major-version override was applied to Expo dependencies.

Expo SDK 58 / React Native 0.88 / React 19.3 are pinned in the mobile project. Review [Expo SDK support](https://docs.expo.dev/versions/v58.0.0/) and the [Google target API policy](https://support.google.com/googleplay/android-developer/answer/11926878?hl=en) and [Apple SDK requirements](https://developer.apple.com/support/upcoming-requirements/requirement-20260428a) again before submission.

## Build procedure for an authorized release operator

1. On a trusted build host install Node 22.13+ and pnpm 12.26.0, then run pnpm install --frozen-lockfile inside mobile. Use the SDK-supported JDK/Android Studio or macOS/Xcode for native builds.
2. Set APP_VARIANT=preview or production and EXPO_PUBLIC_API_ORIGIN to the approved HTTPS API origin. Do not put secrets in EXPO_PUBLIC variables. Verify the API is reachable, isolated and compatible.
3. Run pnpm typecheck, pnpm lint, pnpm test and the two export scripts. Run Expo dependency checks and inspect generated permissions, privacy manifests and native build settings.
4. Only after authorization, configure signing in the provider console or secure build environment. EAS builds may cost money and upload source to a remote service. The commands below are prepared for later use and were not executed.

```sh
eas build --profile preview --platform android
eas build --profile preview --platform ios
eas build --profile production --platform android
eas build --profile production --platform ios
```

5. Inspect the AAB and IPA, verify application IDs and version numbers, permissions, SDK levels, manifests, no debug tools or cleartext endpoints, and install on real devices. Submit manually only after founder approval.

## Android checklist

- READY — Android package, versionCode, AAB profile, adaptive foreground and background.
- READY — camera, microphone and location permissions blocked in config. Verify final manifest.
- NEEDS FOUNDER INPUT — Play App Signing and secure upload-key custody, Data safety, content rating, target audience, ads declaration, app access and support contact.
- BLOCKED — public deletion and privacy URLs must be hosted and validated. Complete production API and signing setup.
- NOT TESTED — signed AAB installation, Play pre-launch report and internal testing track.

## iOS checklist

- READY — bundle identifier, build number, 1024 RGB icon and photo usage explanation.
- NEEDS FOUNDER INPUT — Apple team, provisioning, export compliance, age rating questionnaire, privacy labels and App Review contact.
- BLOCKED — signing and supported Xcode/macOS build host; public support and privacy URLs.
- NOT TESTED — archive validation, privacy manifest aggregation, TestFlight, VoiceOver and device tests.

## Permissions and review

The photo picker is user initiated. Document picker accesses files explicitly selected by the user. Notifications are optional local tests requested after interaction. No remote push token is registered. Camera, microphone and location are not needed. Review native dependency manifests and approved reason APIs with Xcode; do not invent privacy reasons. Inspect all transitive SDKs using the generated privacy report.

The app uses email/password sign-in, with no third-party social login. Reassess Apple sign-in requirements if social login is added. Review reporting and blocking of user-generated content and moderation against both stores’ policies before launch. The app supports AI research and user content; ensure safety and reporting are functional for the review account.

Age-rating inputs include business listings, user-written messages, uploaded documents and AI-generated research. Check the actual content, moderation and reporting tools in the release build when completing the questionnaires. Confirm target audience and advertising declarations with the owner.

The development client is installed for local development. Inspect the signed release for development launchers, debug logging and unexpected permissions. Confirm native SDK privacy manifests and required-reason API declarations in the Xcode archive.

## Local verification evidence

- TypeScript, ESLint and 16 mobile unit/API/configuration tests passed. Synthetic session tests cover concurrent refresh, revocation and logout. Real login, registration, recovery and deletion remain device acceptance checks.
- Android and iOS Metro/Hermes exports completed. These are JavaScript bundles, with no signing or device execution.
- Expo production configuration introspection confirmed removal directives for camera, microphone, location, broad storage and overlay permissions. It also revealed permissive iOS transport settings. The configuration now explicitly disables arbitrary loads and local networking, and a repeat introspection confirmed both are false.
- The generated iOS icon is 1024 × 1024 RGB, adaptive foreground and splash are 1024 × 1024 RGBA, and the Play feature graphic is 1024 × 500 RGB.
- The public deletion instructions passed targeted web lint, TypeScript and the SEO test.
- The installed dependency tree reported two moderate minimatch advisories. No signed archive, store console validation, device test or live deletion was performed.

## Billing and content rating

Live billing is disabled. Digital AI access or subscriptions may require store billing if sold in-app. B2B or enterprise exceptions depend on the actual distribution and purchase model; obtain qualified review before enabling purchases. Never direct users to unapproved external purchase methods. Complete both age-rating questionnaires based on actual user-generated content, AI outputs, messaging and moderation.

## Review and rollback

See REVIEW_AND_ROLLBACK.md for reviewer access, device checks and staged rollout recovery. Final submission remains NO-GO until blocked items are resolved.

[Apple review guidelines](https://developer.apple.com/app-store/review/guidelines/) · [Play payments policy](https://support.google.com/googleplay/android-developer/answer/9858738?hl=en) · [Expo versioning](https://docs.expo.dev/build-reference/app-versions/) · [Expo privacy manifests](https://docs.expo.dev/guides/apple-privacy/)
