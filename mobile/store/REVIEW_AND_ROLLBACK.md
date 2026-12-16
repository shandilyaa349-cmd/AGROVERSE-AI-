# Review, accessibility and rollback

## Reviewer preparation

- Create synthetic buyer and supplier organizations in an isolated environment. Provision a dedicated review account through approved internal procedures. Supply credentials only in the protected store review fields, never in the repository.
- Give reviewers a reachable HTTPS API, stable login and a documented path to password recovery. Configure bot protection for authorized mobile use without bypassing security.
- Suggested review path — sign in, browse Marketplace, open a supplier, save a shortlist, ask a trade question in ASK AI and inspect sources, prepare an RFQ, then open a synthetic agreed order and its manually recorded timeline.
- Explain AI evidence limitations, user-generated content moderation and the absence of live payments or live carrier tracking. Verify account deletion under More → Settings → Account privacy and deletion using a disposable account.
- Provide public support, privacy and deletion URLs only after checking them from outside the organization network.

## Device checklist

All device checks are NOT TESTED until an actual device or simulator run is recorded.

- Android and iOS startup, icon and splash in light/dark mode
- Login, registration, recovery, expiry and logout with synthetic fixtures
- Search, citations, RFQ creation, upload errors and shipment timelines
- Offline indication, reconnect and no duplicate writes
- Local notification permission and preference behavior
- VoiceOver and TalkBack focus and labels, dynamic text, touch targets, contrast and RTL Arabic
- Tablet layouts, orientation, safe areas and external links
- Two-organization access denial and private file access

Record OS, device, build number, results and screenshot evidence for each check. Test release builds without a development server.

## Rollout and incident response

1. Keep the previous signed artifact, release notes and API compatibility matrix. Maintain backend compatibility with supported older app versions.
2. After separate approval, use Play staged rollout or Apple phased release where eligible. Monitor crash rates, authentication failures, API errors and support reports without recording private content.
3. On a serious regression, halt the Play rollout or pause Apple phased release. Pausing does not uninstall an already installed version. For critical issues disable affected server features safely and preserve user data.
4. Reproduce against synthetic staging data, patch and test, increment build numbers and submit a new signed release for review. Coordinate API changes with the mobile release owner. Never assume a store rollback is instantaneous.
5. Record incident owner, affected versions, mitigation, recovery verification and follow-up.

[Play staged rollout](https://support.google.com/googleplay/android-developer/answer/6346149?hl=en) · [Apple phased release](https://developer.apple.com/help/app-store-connect/update-your-app/release-a-version-update-in-phases/)
