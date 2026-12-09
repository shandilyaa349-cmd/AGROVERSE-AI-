# Trade execution integrations

AGROVERSE AI currently supports the commercial workflow through RFQs,
quotations, accepted order records, and manually entered shipment/document
milestones. It does not execute money movement, government filings, logistics,
insurance, or carrier operations.

The read-only endpoint `GET /api/v1/orders/integrations` exposes six capability
descriptors. Every capability is `not_connected` and disabled:

1. Payment processing
2. Escrow and trade finance
3. Freight and shipping booking
4. Customs and trade documents
5. Cargo insurance
6. Carrier shipment tracking

An integration may only become active after the operator has selected a
provider, completed provider onboarding, reviewed legal/compliance obligations,
defined scopes and webhooks, added secret management, and approved a separate
implementation. No UI action currently submits a payment, booking, filing,
insurance policy, document filing, or tracking request.

The order disclaimer must remain visible:

> An agreed order records the parties' accepted terms; it is not proof that
> goods, funds, customs clearance, or freight are complete.
