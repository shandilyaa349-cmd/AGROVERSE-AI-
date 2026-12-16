# RFQ and order workflow

Buyers can start an RFQ from the RFQ workspace, a product inquiry, or the latest
ASK question. Review the prefilled commodity, HS code and trade terms before
publishing. Drafts are private to the organization and can be saved, edited or
deleted. Publishing requires `confirmed: true` on both the draft publish and
direct RFQ creation endpoints. Quote acceptance requires the same flag.

Suppliers can quote public, open requirements. A supplier can revise its active
quotation using the latest revision number. Buyers compare specifications,
delivery, verification and prices grouped by currency, unit and trade term.
Accepting a quotation requires confirmation and declines other pending quotes.
The buyer can then create the agreed order record.

Order parties can record status changes and manual document or shipment
milestones. Private conversations can be linked to an RFQ or order. In-app
notifications cover quotation changes, awards and order updates.

Description suggestions use local Ollama only when `AI_PROVIDER=ollama` and
`OLLAMA_BASE_URL` points to loopback. If unavailable, the UI labels the
template fallback. Suggestions require review and never publish an RFQ.
Comparison summaries use submitted values and do not convert currencies.

The Alembic revision `c3d4e5f6a7b8` adds drafts, delivery dates, linked order
conversations and currency-aware prices. Existing USD amounts are backfilled.
Apply migrations to the intended environment before starting the updated API.
Downgrade is blocked while non-USD trades exist.

For local regression testing, run `python run_trade_workspace_local.py` from
`backend` with the project virtual environment active. It requires local
PostgreSQL on port 5439 and creates and removes a uniquely named test database.
Payments, escrow and live logistics remain disabled.
# Shipment operations workspace

The signed-in [Trade operations workspace](TRADE_OPERATIONS.md) extends agreed orders with private, manually recorded shipment timelines, documents, costs and issues. Live carrier tracking and customs filing remain disabled.

