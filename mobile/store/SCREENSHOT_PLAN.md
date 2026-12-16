# Screenshot inventory

Status — NOT TESTED. No signed build, simulator or device was available on the Windows host. No fabricated screenshots have been created. Capture the installed release candidate with synthetic accounts against an isolated staging API. Remove credentials, personal data, private documents and notification previews. Label demo records.

| Screen | Caption draft | Setup |
| --- | --- | --- |
| Home | Your agricultural trade workspace | Synthetic buyer dashboard |
| ASK AI | Research with visible sources | Completed sourced research with dates |
| Marketplace | Search agricultural listings | Synthetic basmati rice results |
| Supplier profile | Review supplier details | Synthetic listing and actual evidence status |
| Comparison | Compare sourcing options | Open only if comparison is available in the candidate build; otherwise omit |
| RFQ | Prepare a request for quotation | Draft with synthetic fields |
| Trade Intelligence | Explore sourced trade observations | Show reporting period and source |
| Shipment | Review recorded milestones | Label updates as manual |

## Capture specifications

- Google Play requires at least two screenshots. Capture portrait phone screenshots at 1080 × 1920 or another supported resolution. Google accepts JPEG or 24-bit PNG without alpha, 320–3840 px per dimension, with the longest dimension no more than twice the shortest. Additional form factors have separate requirements. Feature graphic is 1024 × 500.
- Apple accepts PNG or JPEG without alpha. Use actual iPhone Dynamic Island large screenshots at 1320 × 2868, or an accepted medium size such as 1179 × 2556. Since supportsTablet is enabled, also capture iPad 13-inch at 2064 × 2752 or 2048 × 2732. Apple allows up to 10 screenshots per device size.
- Recheck the store console requirements at submission. Do not stretch screenshots to fit. Use actual device or simulator captures and retain originals.

## Capture procedure

1. Build a signed internal candidate only after authorization. Set an isolated HTTPS staging API and seed synthetic organizations.
2. Capture each supported screen on iPhone and iPad simulators or devices, and Android phones. Use system screenshot tools.
3. Review visual fidelity, data labels and privacy. Omit unavailable features and rerun capture after material changes.
4. Export opaque RGB files in accepted sizes. Store only approved, sanitized captures in the release asset folder.

[Google Play assets](https://support.google.com/googleplay/android-developer/answer/9866151?hl=en) · [Apple screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/)
