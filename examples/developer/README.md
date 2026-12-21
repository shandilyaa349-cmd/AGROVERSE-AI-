# Partner integration quickstart

Create a sandbox application in /developers, then issue a key with the
minimum scopes for your use case. Store the one-time secret in your server's
secret manager as AGROVERSE_API_KEY. Set AGROVERSE_BASE_URL to your API origin,
for example http://127.0.0.1:8001 for local development.

## Search products

~~~sh
curl --fail --show-error -H "X-API-Key: $AGROVERSE_API_KEY" \
  "$AGROVERSE_BASE_URL/api/partner/v1/products?q=basmati&limit=20&offset=0"
~~~

Use marketplace:read. Increase offset by the number of returned items until
it reaches total. Check synthetic before using any response in a report.

## Find suppliers and buyers

~~~sh
curl --fail -H "X-API-Key: $AGROVERSE_API_KEY" \
  "$AGROVERSE_BASE_URL/api/partner/v1/suppliers?limit=20&offset=0"
~~~

Use suppliers:read for suppliers or buyers:read for /buyers. These endpoints
return public projections only. A listing does not establish current stock
or buyer intent.

## Read RFQs and shipment milestones

~~~sh
curl --fail -H "X-API-Key: $AGROVERSE_API_KEY" \
  "$AGROVERSE_BASE_URL/api/partner/v1/rfqs?limit=20"
curl --fail -H "X-API-Key: $AGROVERSE_API_KEY" \
  "$AGROVERSE_BASE_URL/api/partner/v1/shipments?limit=20"
~~~

Use rfqs:read and shipments:read respectively. Live reads are limited to the
key's organization. Shipment status is manually recorded.

## Create a sandbox RFQ

~~~sh
curl --fail -X POST -H "X-API-Key: $AGROVERSE_API_KEY" \
  -H "Content-Type: application/json" -H "Idempotency-Key: synthetic-rfq-001" \
  --data '{"commodity":"Basmati rice","quantity":100,"unit":"MT","destination":"UAE"}' \
  "$AGROVERSE_BASE_URL/api/partner/v1/rfqs"
~~~

Use rfqs:write. Use a new idempotency key for each distinct operation and
reuse the same key and body for a retry. This does not publish a real RFQ.

## Research examples

~~~sh
curl --fail -X POST -H "X-API-Key: $AGROVERSE_API_KEY" \
  -H "Content-Type: application/json" -H "Idempotency-Key: synthetic-research-001" \
  --data '{"topic":"India–UAE basmati rice"}' \
  "$AGROVERSE_BASE_URL/api/partner/v1/research"
~~~

Use research:run to create a deterministic synthetic example. Use
research:read with GET /research to list examples. No live research is
performed and no paid provider is called.

## Errors and rotation

401 means the key is missing, expired or revoked. 403 means the operation
is not permitted. 409 means an idempotency conflict or full sandbox.
429 means the rate limit was reached. Honor Retry-After with bounded retries.
For network failures, retry only reads or writes with the original
idempotency key and body. Rotate in the portal, update the server secret,
and verify the new key. Rotation invalidates the previous key immediately.

## Server-side SDK examples

~~~python
import os
from client import PartnerClient

client = PartnerClient(os.environ["AGROVERSE_BASE_URL"], os.environ["AGROVERSE_API_KEY"])
for product in client.products("basmati"):
    print(product["title"])
~~~

~~~typescript
import { PartnerClient } from "./client";
const client = new PartnerClient(process.env.AGROVERSE_BASE_URL!, process.env.AGROVERSE_API_KEY!);
for await (const product of client.products("basmati")) console.log(product.title);
~~~

Use these workflows for exporter ERP, procurement, inventory read views,
trade intelligence and shipment monitoring. Inventory updates and live
research are unsupported. Never embed a key in a browser or mobile bundle.
The portal's sandbox explorer is intended for temporary synthetic testing.

