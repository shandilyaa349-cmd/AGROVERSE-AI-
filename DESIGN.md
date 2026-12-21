# AGROVERSE AI design system

## Direction

An agricultural sourcing desk: calm, bright, evidence-led, and practical. Alibaba informs the search and directory utility; Apple informs the restraint, spacious type, and focused photography. Use those principles without copying their page layouts or brand assets.

## Palette

- Canvas: #F7F6F1
- Surface: #FFFEFA
- Raised surface: #F1F0E8
- Primary text: #20291F
- Secondary text: #586254
- Hairline: #DEDFD4
- Forest action: #254B35
- Deep forest: #183B29
- Leaf tint: #DCE9D8
- Saffron detail: #C18328

Use forest for primary actions and meaningful navigation states. Reserve saffron for agricultural details and small emphasis. Keep cards quiet with one hairline and minimal shadow.

## Type and layout

Use the existing self-hosted Geist Sans and Geist Mono. Sans carries product and reading copy; mono is only for HS codes and measured values. Use a restrained type scale, moderate heading weights, balanced wrapping, and a 4px spacing base. Keep content edges aligned and make layouts collapse cleanly for mobile.

## Components and interaction

Buttons use forest fill for the single main action and a white outlined secondary. Inputs remain high contrast with visible focus rings. Cards use 12px corners and subtle borders. Respect reduced motion; avoid decorative loops and hover scaling. State labels, demo markers, and verification statuses retain their meaning.

## Photography

Use specific agricultural commodity photography where it helps buyers understand the material. Keep headings and controls as real page content, never baked into images. The current generated hero photograph is a visual stand-in for the commodity sourcing context.

The homepage uses `agroverse-sourcing-scene.webp` as a continuous desktop backdrop, with a warm stone tint behind the search controls. Smaller screens place the full `agroverse-sourcing-detail.webp` composition beneath the controls. Commodity images remain illustrative and do not establish supplier stock or grade.

## Navigation and feedback

Signed-out desktop navigation uses one row with an expandable marketplace search. The install action lives in the footer when the browser offers installation. Error feedback uses a light, high-contrast red surface. Research quotations use a full border and readable body type.

## Review sequence

1. UI UX Pro Max — reviewed marketplace, responsive image and Next.js guidance. Kept search prominent and used responsive image sizing.
2. Web Design Guidelines — reviewed keyboard focus, labels, navigation and feedback. The expandable search exposes its state and closes on Escape.
3. Impeccable — checked the product brief and rendered layouts. Integrated the panoramic scene with the existing forest and ivory palette.
4. Design Taste Frontend — reviewed spacing, copy and responsive composition. Simplified the buyer and supplier action area.
5. Unslop — reviewed spacing, color, icons, copy, type, layout, details, visuals and motion. Removed the intrusive install banner and replaced the workspace sparkle icon.
6. Unslop, second installation — uses the same workflow and attribution as the first installation.

## Voice

Use direct, specific trade language. Name the action and the information shown. Do not imply verification, transaction completion, live logistics, or market statistics that the product does not support.

## Commodity image mapping

`CommodityImage` maps product titles to single-commodity reference photos: turmeric, rice, chickpeas, cumin, sesame, mango, cashews, wheat and lentils. Cards, company product listings and product detail pages use the same mapping and square crop. Unknown commodities show a photo-pending state, never a random substitute. Generated reference photography is illustrative, not evidence of supplier stock or grade.

Design review used the requested Web Design Guidelines, Impeccable, Design Taste, UI UX Pro Max and both installed copies of Unslop (the same workflow). Unslop attribution: Damir Sokolovsky, https://github.com/heydamir/unslop, CC BY 4.0.

## Shared interface system

The source of truth for colors and spacing is `frontend/src/app/design-tokens.css`. Shared component rules live in `frontend/src/app/globals.css`. Use semantic roles for new components so both themes work.

| Role | Light | Dark |
| --- | --- | --- |
| Canvas | #F7F6F1 | #151C17 |
| Surface | #FFFEFA | #1E2820 |
| Raised surface | #F1F0E8 | #27342A |
| Text | #20291F | #EDF2E9 |
| Secondary text | #4B5548 | #C0CCBD |
| Primary action | #254B35 | #ADD6AD |
| Selected surface | #DCE9D8 | #304A35 |
| Control border | #798675 | #718771 |
| Focus | #356743 | #B6E5B4 |

The spacing scale uses 4, 8, 12, 16, 24 and 32 pixels. Controls use 8px corners and cards use 12px corners. Use Geist Sans for reading and Geist Mono for codes and measured values. The Latin font files are served locally with the SIL Open Font License in `frontend/src/app/fonts/LICENSE.txt`. Other scripts use the system fallback.

The appearance selector offers System, Light and Dark and saves the choice on the device. System follows the operating system. The installed PWA uses the same preference. The offline page explains that live data requires a connection and does not cache private navigation responses.

Primary buttons use the action and action-text tokens. Secondary buttons use a surface and border. Inputs use the control border and visible focus. Selected navigation uses the leaf surface. Errors and warnings pair their text and surface tokens with a written status. Disable controls while a request is pending and show success only after confirmation.

Menus and dialogs use short opacity and movement transitions. Reduced-motion settings suppress them. Dialogs return focus to their trigger and keep keyboard navigation inside the overlay. Wide tables scroll within their own container. Commodity photography remains illustrative and does not establish stock, grade or verification.

## Catalogue and directory review

Product and company cards lead with the item or company name. Product details show the full illustrative image alongside key trade terms on desktop, with a direct inquiry link on smaller screens. Missing specifications and websites are labeled as unavailable. Directory introductions describe the available information and preserve verification labels.

## Interface reference review

The following official guidance informed this refinement. AGROVERSE retains its own colors, assets and layouts.

| Reference | Pattern applied to AGROVERSE |
| --- | --- |
| [OpenAI](https://help.openai.com/en/articles/20001354-choosing-a-model-in-chatgpt) | Keep model selection close to the conversation. |
| [Apple](https://developer.apple.com/design/human-interface-guidelines/typography) | Use a readable hierarchy and responsive text. |
| [Linear](https://linear.app/changelog/2021-03-25-keyboard-shortcuts-help) | Keep navigation predictable and keyboard accessible. |
| [Stripe](https://docs.stripe.com/stripe-apps/design) | Present financial information with explicit units and status. |
| [Notion](https://www.notion.com/help/search) | Make saved work easy to find. |
| [Shopify](https://shopify.dev/docs/storefronts/themes/navigation-search/filtering/storefront-filtering) | Keep applied catalogue filters visible and shareable. |
| [Vercel](https://vercel.com/docs/observability) | Surface actionable operational status. |
| [GitHub](https://docs.github.com/en/search-github/getting-started-with-searching-on-github/about-searching-on-github) | Use clear search filters and result context. |
| [Figma](https://www.figma.com/best-practices/component-architecture/) | Reuse consistent components and contextual controls. |
| [Microsoft](https://learn.microsoft.com/en-us/windows/apps/design/) | Adapt navigation to screen size and input. |
| [Google](https://developers.google.com/search/docs/appearance/core-web-vitals) | Measure loading and layout stability. |

The checked text and action token pairs range from 5.90:1 to 14.88:1 in light mode and 9.14:1 to 13.39:1 in dark mode. Error text pairs exceed 8:1 in both themes. These checks cover the listed tokens only. Full WCAG conformance requires screen and assistive-technology testing.
