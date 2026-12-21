# Google Play readiness

Reviewed 21 December 2026. **NO-GO — FIXES REQUIRED**. No binary has been signed, uploaded or submitted. This audit uses local source, generated Expo configuration and synthetic tests. It does not establish Google approval.

## Evidence and status

| Item | Status | Evidence / next action |
| --- | --- | --- |
| Package and version | READY | `app.config.js` sets `com.agroverse.mobile`, 0.1.0 and versionCode 1. Owner must confirm package ownership and uniqueness in Play Console. |
| Target API | READY | Generated Gradle references React Native defaults. Installed `react-native/gradle/libs.versions.toml` specifies target 36 and compile 37. Verify the final AAB manifest. |
| AAB build profile | READY | `eas.json` production uses app-bundle. Local Expo Android prebuild completed in an isolated directory. |
| Native AAB and signing | BLOCKED | This host has no Java, Android SDK or Gradle installation available. No AAB exists. Local store builds now require an explicit upload key through `plugins/upload-signing.js`; EAS uses its own managed signing injection. |
| 16 KB / 64-bit | NOT TESTED | Native libraries and APK alignment require a built artifact and a 16 KB device or emulator. Inspect every bundled native library and Play's compatibility report. |
| Permissions | READY | Production prebuild removes camera, microphone, location, broad storage, media and overlay permissions. The app uses system pickers. Inspect the merged release manifest for transitive permissions and notification permission. |
| API transport | READY | Preview and production config reject local, placeholder and non-HTTPS origins. A real public HTTPS API origin is still required for a build. |
| Production API | BLOCKED | No approved reachable HTTPS origin or production deployment was supplied or tested. Authentication, bot challenges and worker availability need staging acceptance. |
| Session security | READY | Refresh token uses OS secure storage, access token stays in memory, refresh is serialized and logout clears storage. Local unit tests passed. Server authorization requires integration testing. |
| Organization isolation | READY | Isolated PostgreSQL integration tests passed for tenant ID swapping, role escalation, SQL RLS and private upload access. Native cross-organization device checks remain untested. |
| AI content reporting | READY | ASK answer cards now offer an explicit report action to the existing authenticated support queue. Confirmation explains that the excerpt is shared with support. Device and staff review remain untested. |
| Account deletion | FAILED | `backend/app/api/v1/platform.py` now scrubs profile identifiers, revokes tokens, and removes personal ASK conversations, linked jobs, memories and support records. Private files, reports and other personal records still need a complete retention and deletion inventory. Google excludes mere deactivation. Implement and test remaining deletion with documented lawful exceptions. |
| Public deletion and privacy | BLOCKED | Draft `/account-deletion` and `/privacy` exist in the web app. A working public URL, functioning web request path, accurate retention policy and support contact require owner verification. |
| Data safety | BLOCKED | Complete `PRIVACY_WORKSHEET.md` against actual backend processing, SDKs, retention and AI providers. Owner must attest to answers. |
| Store listing and assets | READY | Drafts in `STORE_LISTINGS.md`. Local icon 512×512 RGBA, 13,059 bytes, and feature graphic 1024×500 RGB, 596,054 bytes, passed size checks. Final owner review required. |
| Screenshots | NOT TESTED | `SCREENSHOT_PLAN.md` specifies captures. No actual Android release screenshots were captured. Obtain at least two genuine phone screenshots and applicable tablet assets. |
| Device, performance and accessibility | NOT TESTED | No emulator or Android device available. Cold start, memory, ANRs, scrolling, slow network, 16 KB, TalkBack, text scaling and RTL require device measurements. |
| Signing custody and Play App Signing | BLOCKED | Owner must register the package, enroll in Play App Signing and securely create or authorize an upload key. |
| Content and console declarations | BLOCKED | Owner must complete content rating, target audience, ads, app access, AI and user-generated-content policies, privacy, developer verification and any financial declarations. No live purchases are enabled. |
| Testing track | BLOCKED | Personal developer accounts created after 13 November 2023 require at least 12 testers continuously opted in for 14 days before applying for production access. Check the actual account type and console requirements. |
| Dependency audit | See results below | Recheck the lockfile after updates and inspect native dependencies in the final artifact. |

## Local verification

- TypeScript and ESLint passed. 18 mobile tests passed, including session rotation, revoked sessions, API origin validation, upload rules, report routing and private request handling.
- Expo dependency compatibility check passed after updating Expo, Router, Notifications and Worklets patch versions.
- Isolated production Expo prebuild passed using a synthetic HTTPS configuration value. Generated Gradle contains the upload-key guard and the manifest contains removal directives. The synthetic origin was never contacted.
- The source scan found no matching common provider-key or private-key patterns outside excluded local environment files and dependencies. Pattern scanning cannot prove absence of secrets.
- No native build, merged manifest, signed artifact, device benchmark or live provider test was performed.
- Seven backend integration tests passed against a newly initialized PostgreSQL 16 cluster after applying all migrations. They covered refresh and logout, tenant and role isolation, SQL RLS, private uploads, deletion behavior and private support access. The new deletion test confirms personal ASK data is removed while another account's data remains.
- Fixed `backend/scripts/ensure_runtime_role.py` after the isolated setup exposed PostgreSQL rejecting password bind parameters in role DDL. Passwords now remain bound and are quoted on the server.
- The dependency audit initially reported two moderate Expo fingerprint advisories. A scoped build-tool override in `pnpm-workspace.yaml` resolved them. The final production dependency audit reported zero advisories.
- A production Android Metro/Hermes export passed, producing a 2.8 MB JavaScript bundle. It is not an AAB.
- Public product search measured 6.0 ms median and 7.6 ms p95 over 30 warm in-process TestClient requests against the isolated synthetic PostgreSQL database. This excludes network and device time.
- Ruff passed on the three changed backend files.

The isolated pytest run used `tests/test_security_integration.py` cases for refresh rotation, tenant isolation, SQL RLS, private evidence uploads and privacy deletion, plus `tests/test_launch_support.py` cases for private support and personal ASK deletion. Run against a fresh test database with distinct runtime and migration roles. Never point tests at a production database.

## Local build and signing

Install a supported JDK, Android SDK command-line tools, SDK platform 37, platform tools and the NDK version required by the generated Gradle project. Accept Android SDK licenses yourself. Use Node 22.13+ or another version permitted by `package.json` and pnpm 12.26.0.

```powershell
Set-Location 'D:/AGO AI/Aggro-AI/mobile'
pnpm install --frozen-lockfile
pnpm typecheck
pnpm lint
pnpm test
pnpm exec expo install --check
$env:APP_VARIANT = 'production'
$env:EXPO_PUBLIC_API_ORIGIN = Read-Host 'Approved public HTTPS API origin'
pnpm exec expo prebuild --platform android --no-install
```

Create an upload key only with owner authorization. Run `keytool -genkeypair -v -keystore <absolute-path-outside-repo> -alias agroverse-upload -keyalg RSA -keysize 2048 -validity 10000` and enter passwords at the prompt. Store the key and recovery information in approved secure storage. Never commit or share them. Existing keys must be authorized by the owner.

For a local signed build, set `AGROVERSE_UPLOAD_STORE_FILE` to the absolute keystore path, `AGROVERSE_UPLOAD_KEY_ALIAS` to its alias, and supply `AGROVERSE_UPLOAD_STORE_PASSWORD` and `AGROVERSE_UPLOAD_KEY_PASSWORD` from a secure secret store in the build process. Do not place passwords in command history. The Gradle guard refuses release tasks without these values and refuses release builds generated with the development variant.

```powershell
$env:AGROVERSE_UPLOAD_STORE_FILE = Read-Host 'Absolute upload keystore path'
$env:AGROVERSE_UPLOAD_KEY_ALIAS = Read-Host 'Upload key alias'
$env:AGROVERSE_UPLOAD_STORE_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'Store password' -AsSecureString)).Password
$env:AGROVERSE_UPLOAD_KEY_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'Key password' -AsSecureString)).Password
Set-Location 'D:/AGO AI/Aggro-AI/mobile/android'
.\gradlew.bat :app:bundleRelease
.\gradlew.bat :app:lintRelease
# Expected output
Get-Item .\app\build\outputs\bundle\release\app-release.aab
& "$env:JAVA_HOME/bin/jarsigner.exe" -verify -verbose -certs .\app\build\outputs\bundle\release\app-release.aab
Remove-Item Env:AGROVERSE_UPLOAD_STORE_PASSWORD,Env:AGROVERSE_UPLOAD_KEY_PASSWORD
```

Clear the signing environment variables after the build. Verify certificate identity against the approved upload certificate. Use Android Studio APK Analyzer or bundletool to inspect the final manifest and native libraries. Check ELF load-segment alignment and generated APK ZIP alignment for 16 KB support, then test on a 16 KB emulator. A successful signature alone does not verify Play acceptance.

## Submission checklist

1. Verify developer identity and account type, package ownership and Play App Signing enrollment.
2. Validate the HTTPS API, synthetic reviewer accounts, login and session revocation, private documents, organization isolation, ASK, marketplace, RFQs, quotations, orders and shipment milestones.
3. Complete deletion of associated personal data and validate the public deletion and privacy pages. Record retention exceptions and actual deletion tests.
4. Review AI reporting and moderation, user-generated listings and messaging, and the applicable content rating, audience, ads and payments declarations.
5. Capture real synthetic-data screenshots. Fill support contact and public URLs in the listing. Verify all assets in Play Console.
6. Run internal and any required closed testing, inspect pre-launch reports and address crashes, ANRs, accessibility and policy warnings. Apply for production access if required.
7. Obtain owner approval before any upload or rollout.

## Official references

- [Target API requirements](https://support.google.com/googleplay/android-developer/answer/11926878)
- [16 KB page sizes](https://developer.android.com/guide/practices/page-sizes)
- [Play App Signing](https://support.google.com/googleplay/android-developer/answer/9842756)
- [Photo and video permissions](https://support.google.com/googleplay/android-developer/answer/15800983)
- [User data policy](https://support.google.com/googleplay/android-developer/answer/10144311)
- [Data safety](https://support.google.com/googleplay/android-developer/answer/10787469)
- [Account deletion](https://support.google.com/googleplay/android-developer/answer/13327111)
- [AI-generated content](https://support.google.com/googleplay/android-developer/answer/13985936)
- [Store assets](https://support.google.com/googleplay/android-developer/answer/9866151)
- [Closed testing](https://support.google.com/googleplay/android-developer/answer/14151465)
- [Expo local builds](https://docs.expo.dev/guides/local-app-production/)
