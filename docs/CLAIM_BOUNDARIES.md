# AGROVERSE AI — Claim Boundaries

AGROVERSE AI keeps six kinds of records separate. A badge or source label must
never imply a stronger claim than the underlying record supports.

| Record | What it means | What it does not prove |
|---|---|---|
| Marketplace listing | A platform/supplier-published product description, HS code, MOQ, price, and availability claim | Ownership, current stock, real price, export licence, shipment capacity, or government verification |
| Supplier verification | Manual review of a company record and submitted evidence for a stated scope/date | That every product is authentic, in stock, priced as shown, or able to ship |
| Government trade statistics | Aggregate production/import/export/HS/country data with source provenance | A buyer, supplier, product listing, shipment, or private contact |
| Manual evidence | A private uploaded document associated with a verification record | Automatic truth of claims outside the document's scope and validity period |
| Buyer demand / RFQ | A buyer's sourcing request and target terms | A genuine buyer, available funds, purchase commitment, or completed order |
| Agreed order | Accepted buyer/supplier terms recorded by the platform | Payment, customs clearance, freight completion, or delivery unless separately evidenced |

Product API responses expose this boundary through `disclosure`:

- `listing_type=marketplace_listing`
- `availability_basis=supplier_declared`
- `price_basis=supplier_indicative_or_quote`
- `government_record_status=not_automatically_verified`

The frontend mirrors those values with “Marketplace listing”, “Supplier
verified”, aggregate-data notices, evidence-scope notices, RFQ notices, and
the agreed-order disclaimer.
