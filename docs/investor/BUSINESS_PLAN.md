# AGROVERSE AI business plan

Internal investor preparation · 16 December 2026 · Draft for founder review

## Executive summary

AGROVERSE AI is an agriculture-focused B2B sourcing and trade intelligence workspace connecting Indian suppliers with international buyers. Its first proposed commercial test is Indian basmati rice sourcing for UAE buyers. The product brings discovery, source-backed research, shortlists, RFQs, quotations and agreed-order records into one workflow. The hypothesis is that evidence and coordination save procurement time and improve the relevance of introductions.

The application has locally tested workflows. Commercial traction, paid customers, revenue, partnerships and fundraising terms are unverified and remain TBD. The latest [integration audit](../FINAL_INTEGRATION_AUDIT_2026-12-16.md) records staging and production NO-GO. Live providers, deployment, payments and logistics require separate authorization and verification.

## Mission and vision

The mission is to make agricultural sourcing easier to research and coordinate through clear evidence and structured trade workflows. The vision is a trusted workspace for cross-border agricultural trade decisions. Trust depends on independently reviewed evidence, accurate source labels and responsive dispute handling.

## Customer problems and product

Importers compare specifications, origin, minimum order quantities and supplier evidence across fragmented sources. Exporters need relevant requests and a practical way to prepare quotations. Research teams need dated sources and reusable reports. These are hypotheses to validate through interviews and observed workflows.

The product includes public catalogues, company directories, search, shortlists, RFQs, quotation comparison, private messaging, manual order milestones and human verification workflows. ASK can organize research and document evidence, subject to provider availability. Government statistics describe trade flows and do not verify an individual supplier or active buyer. Listings remain supplier claims. Payments, escrow, customs submission and live shipping are outside the current offer.

## Market and competitors

The [market sizing and competitor analysis](MARKET_AND_COMPETITORS.md) separates trade value from software revenue. Alibaba provides broad sourcing and RFQs, Tridge advertises agricultural intelligence and trade discovery, and ImportGenius sells trade-data access. The proposed differentiation is a focused India–UAE sourcing workflow with visible evidence scope. Its effectiveness remains unproven.

## Revenue model

Test free discovery alongside proposed organization subscriptions. Draft monthly prices are INR 4,999–9,999 for Pro Buyer, INR 2,999–7,999 for Pro Supplier and INR 25,000–75,000 for Enterprise. The base model uses INR 6,999, 4,999 and 35,000 respectively, with a 45% / 50% / 5% paid mix. Prices are unapproved. Team limits, metering, support and billing require implementation and approval. Optional AI usage revenue is disabled in the base model. No transaction commission is assumed.

## Acquisition and operations

Start with an opt-in pilot of 10 exporters and 10 UAE buyers after staging approval. Observe a complete sourcing task and record shortlist completion, relevant responses and repeat usage. Use reviewed commodity education, association introductions and voluntary referrals before paid advertising. No outreach is authorized by this plan.

Assign owners for product, engineering, evidence review, customer support and privacy. Maintain moderation and verification queues, research cost limits, incident handling and data-retention procedures. Track the cost per useful introduction and support time per organization. The [growth strategy](../BUSINESS_GROWTH_STRATEGY.md) contains the acquisition plan, KPI definitions and editorial calendar.

## Technology architecture

The following describes the implemented architecture and optional adapters. Deployment remains unverified.

```mermaid
flowchart LR
  U[Buyer or supplier] --> W[Next.js web and PWA]
  W --> A[FastAPI service]
  A --> D[(PostgreSQL with tenant isolation)]
  A --> S[Private document storage]
  A --> J[Durable research jobs]
  J --> P[Configured research and AI adapters]
  J --> D
```

The local stack uses PostgreSQL, optional local AI and source adapters. Cloudflare and Neon staging configuration is prepared locally with unresolved bindings and approvals. Provider credentials stay server-side. See [architecture](../ARCHITECTURE.md), [security and privacy](../SECURITY_PRIVACY.md) and [integration matrix](../INTEGRATION_MATRIX.md).

## Three-year strategy

| Year | Proposed focus | Evidence gate |
| --- | --- | --- |
| 1 | Validate India–UAE basmati, stabilize onboarding and sourcing, test pricing. | Authorized staging acceptance, repeat use and useful introductions. |
| 2 | Extend proven rice workflows and test turmeric or Saudi basmati. | Cohort retention, cost per successful job and sustainable acquisition costs. |
| 3 | Expand only validated lanes and assess enterprise workspace needs. | Repeatable unit economics, support capacity and security readiness. |

The [36-month model](AGROVERSE_36M_MODEL.xlsx) contains hypothetical scenarios. It excludes tax, payment fees, working capital and financing. Its opening cash is illustrative.

## Risks and mitigation

Cold-start risk is addressed by a small two-sided pilot. Stale or incomplete evidence needs dated source labels and human review. Provider costs require usage caps and cost monitoring. Existing relationships and competitors may reduce willingness to pay. Legal, privacy and licensing obligations require qualified review. Release and operational risk require staging acceptance, backup rehearsals and named incident owners.

## Founder inputs

Confirm legal entity, ownership, team biographies, actual financials, customer evidence, budget, target financing and contact details. No customer, revenue, partner or valuation claim is verified by this document.
