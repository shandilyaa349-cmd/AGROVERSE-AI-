# Privacy disclosure worksheet

Status — NEEDS FOUNDER INPUT. These are review inputs, not completed store answers. Confirm the deployed backend, retention, subprocessors, SDK manifests and actual collection before signing either questionnaire.

| Data or permission | Observed app behavior | Review for store forms |
| --- | --- | --- |
| Account | Email, name, password, organization, role and country sent for registration; access token in memory and refresh token in OS secure storage | Account information and authentication, purpose, retention and deletion |
| Workspace | RFQs, quotes, messages, orders, shortlists and company data sent to the API | User content, identifiers and business data; access and retention |
| ASK | Prompts, conversation history and selected documents sent to the configured backend | User content; verify provider routing and whether third parties receive content |
| Files and photos | User selects a document or image for an explicit upload, up to 10 MB | User content and photos; private access and deletion |
| Notifications | Optional OS permission for local test notifications; no remote push registration | Verify notification payloads and any future push SDK |
| Device/network | Network state is checked locally for offline status; server and hosting may process IP and request metadata | Review server logs, diagnostics, retention and processors |
| Analytics | No dedicated mobile analytics SDK is directly configured in the app | Verify transitive SDK behavior and backend consent/analytics before declaring collection or sharing |
| Location, camera, microphone | No app feature requests these; Android permissions are blocked and camera/microphone picker permissions disabled | Verify merged manifests in signed artifacts |
| Payments | No live purchase flow or card collection in the app | Reassess if billing changes |

## Google Play Data safety

Review each collected/shared data type, purpose, optionality, encryption in transit, deletion and any exemptions against the actual deployed system. Verify HTTPS for all endpoints and document any data transferred by server-side providers. Do not assume that no mobile SDK means no server-side collection. Provide the public deletion URL and privacy policy URL after verifying both work.

## Apple App Privacy

Review each data type and whether it is linked to identity, used for tracking or used for app functionality. Audit every bundled SDK and generated privacy manifest. Obtain qualified review of retention, data linkage and third-party sharing. Do not assert no tracking or no collection until verified.

## Account deletion

Mobile Settings → Account privacy and deletion requires the current password and a destructive confirmation. The API scrubs active profile identifiers, revokes refresh tokens, and removes personal ASK conversations, their associated research jobs and saved agent memories. Trade and audit records can remain. Other workspace records, private files, reports and backups require a complete retention and deletion review. The public web instructions are at /account-deletion once deployed. Confirm real retention schedules, owner handover and a working support channel before launch.

[Play Data safety](https://support.google.com/googleplay/android-developer/answer/10787469?hl=en) · [Play deletion requirements](https://support.google.com/googleplay/android-developer/answer/13327111?hl=en) · [Apple privacy details](https://developer.apple.com/app-store/app-privacy-details/) · [Apple privacy manifests](https://developer.apple.com/documentation/bundleresources/privacy-manifest-files)
