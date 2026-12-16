"""Frozen initial help articles for the support migration. Edit articles in the knowledge base."""

CATEGORIES = (
    "Getting Started", "Buyer Guide", "Supplier Guide", "ASK AI", "RFQs and Quotations",
    "Orders and Milestones", "Company Verification", "Account and Privacy", "Troubleshooting",
)

ARTICLES = (
    ("getting-started", "Getting started with AGROVERSE", "Getting Started",
     "Create an account and complete your organization profile in onboarding. Choose your buyer or supplier role. "
     "Use the dashboard to open marketplace search, ASK AI and your trade workspace."),
    ("buyer-search", "Find and shortlist suppliers", "Buyer Guide",
     "Open Suppliers or Products and filter by commodity and origin. Review the minimum order, available specifications "
     "and verification scope. Save relevant records to your shortlist for later review."),
    ("supplier-start", "Set up a supplier profile", "Supplier Guide",
     "Complete your organization profile and add your commodity listings with origin, minimum order and available "
     "specifications. Submit verification evidence for review from Verification."),
    ("supplier-quote", "Submit your first quotation", "Supplier Guide",
     "Open RFQs and review the commodity, quantity, destination and requested terms. If your account has supplier "
     "access and the RFQ is open, use the quotation action to enter price, currency, quantity and delivery terms."),
    ("ask-research", "Research with ASK AI", "ASK AI",
     "Open ASK AI and describe the commodity, countries and question. Review source links, dates and limitations in "
     "the answer. Provider availability varies. A public trade statistic does not confirm a company's buying intent."),
    ("create-rfq", "Create an RFQ", "RFQs and Quotations",
     "Open RFQs and choose the option to create a request. Enter the commodity, quantity, unit, destination, "
     "specifications and trade terms. Review the details before publishing. Suppliers can then submit quotations "
     "for eligible open requests. Compare the terms before accepting a quotation."),
    ("compare-quotes", "Compare and accept quotations", "RFQs and Quotations",
     "Open your RFQ to review received quotations. Compare price, currency, quantity, delivery and specifications. "
     "Confirm your selection before accepting. An accepted quotation creates an agreed order record."),
    ("order-milestones", "Review order milestones", "Orders and Milestones",
     "Open Orders to review the agreed terms and status history. Authorized participants can record shipment and "
     "document milestones manually. Live freight booking, payments and customs filing are unavailable."),
    ("verification", "Submit company verification evidence", "Company Verification",
     "Open Verification and submit the requested business evidence for authorized review. Review status describes "
     "the evidence checked and its date. Verification does not guarantee product stock, price or delivery."),
    ("account-privacy", "Manage account privacy", "Account and Privacy",
     "Open Privacy from your account controls to review data export or deletion requests. Sensitive requests may "
     "require password confirmation. Some trade and audit records can be retained under applicable obligations."),
    ("account-recovery", "Recover access to your account", "Account and Privacy",
     "Use the account recovery page with your registered email. Follow the recovery instructions when available. "
     "Never share passwords, recovery tokens or API keys with support."),
    ("connection-help", "Troubleshoot connection errors", "Troubleshooting",
     "Check your internet connection and retry the page. If the issue continues, note the time, page and request ID "
     "shown in the error. Submit a private support request without credentials or sensitive documents."),
)
