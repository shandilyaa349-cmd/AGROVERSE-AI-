# Alibaba and AGROVERSE sourcing review

## Scope and evidence

This review compares public Alibaba buyer guidance with the existing AGROVERSE code. Alibaba account-only workflows and commercial terms were not tested. The review covers sourcing and quotation workflows, with particular attention to agricultural prices.

| Area | Alibaba public guidance | AGROVERSE implementation | Remaining gap |
| --- | --- | --- | --- |
| Product discovery | Search products and inspect supplier profiles and badges | Product search, HS, origin, destination, price, MOQ, certification and verification filters in `frontend/src/app/products/page.tsx` | Listings depend on participating suppliers. External public research has different coverage. |
| Price and MOQ | Check quantity breaks, MOQ and quote details | Public price-list retrieval now provides source, currency, unit, basis and retrieval date. Matching listings can be compared with a quantity-based goods estimate. | No live Alibaba feed or guaranteed quote. Missing MOQ, unknown units and conflicting specifications need confirmation. |
| Supplier checks | Review badge scope, legal identity, sample and documents | Existing verification status, public evidence and contact sources are displayed in marketplace and ASK workflows | A badge or published contact does not establish capacity, product quality or current demand. |
| RFQ and quotes | Define specifications and request comparable quotations | Existing RFQ drafts and quote workflow support quantity, currency, MOQ, Incoterm, lead time and validity in `backend/app/schemas/trade.py`. Public price results can prefill a draft. | Drafts require user review and publication. A public listing does not establish a binding offer. |
| Comparison | Compare like-for-like specifications, quantity, delivery and exclusions | ASK comparison limits selection to identical listed product, currency, unit and basis; unusual values are flagged. | Freight, insurance, tax and other missing costs are excluded. No automatic currency conversion. |
| Payments and protection | Alibaba describes Trade Assurance and supported payment workflows | AGROVERSE records agreed terms and manual milestones. | Live payments, escrow and freight booking remain disabled. No equivalent protection is claimed. |

## Public references

- [Alibaba buyer guide](https://activity.alibaba.com/page/how_to_source.html)
- [Alibaba pricing and MOQ help](https://helpcenter.alibaba.com/s/buyer/knowledge?categoryId=275875306&m_station=buyer&questionId=1beca5c5cc5643fca1a2ca6919c13c34sgvpc278077001)
- [Alibaba RFQ help](https://helpcenter.alibaba.com/s/buyer/knowledge?category=9207638&categoryId=9207638&knowledge=20111414&language=en&pageId=128&questionId=ff589db60ef341ec837e5f33fe6ecddbsgvpc278077001&questionId2=20111414)
- [Alibaba quotation comparison guide](https://www.alibaba.com/resources/sourcing-quotations.html)
- [Alibaba product sourcing guide](https://www.alibaba.com/resources/product-sourcing.html)
- [Alibaba seller FAQ](https://seller.alibaba.com/us/faq)

## Local workflow

1. In ASK, enter `Show latest basmati rice supplier prices in UAE`.
2. Select **Check public supplier prices · no paid AI**.
3. Review the sources, product form, crop, currency, unit and price basis.
4. Select matching listings and enter a quantity in the displayed unit to estimate goods value.
5. Use **Draft RFQ** to open the existing RFQ form for review. The draft includes the source as a reference and does not send an inquiry.

Price retrieval reads permitted public supplier pages and bypasses the local page cache for this check. Restricted directories are excluded. A retrieval date records when the page was fetched, not when the supplier last updated its offer. A listing with an unusual value requires manual review. Unknown or conflicting commercial terms remain unconfirmed.
