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

## Voice

Use direct, specific trade language. Name the action and the information shown. Do not imply verification, transaction completion, live logistics, or market statistics that the product does not support.

## Commodity image mapping

`CommodityImage` maps product titles to single-commodity reference photos: turmeric, rice, chickpeas, cumin, sesame, mango, cashews, wheat and lentils. Cards, company product listings and product detail pages use the same mapping and square crop. Unknown commodities show a photo-pending state, never a random substitute. Generated reference photography is illustrative, not evidence of supplier stock or grade.

Design review used the requested Web Design Guidelines, Impeccable, Design Taste, UI UX Pro Max and both installed copies of Unslop (the same workflow). Unslop attribution: Damir Sokolovsky, https://github.com/heydamir/unslop, CC BY 4.0.
