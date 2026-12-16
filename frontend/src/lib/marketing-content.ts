export type MarketingContent = {
  eyebrow: string;
  title: string;
  intro: string;
  image: string;
  imageAlt: string;
  action: { label: string; href: string };
  sections: { title: string; body: string }[];
  showScreens?: boolean;
};

export const marketingContent: Record<string, MarketingContent> = {
  features: {
    eyebrow: "Product overview",
    title: "From market research to a sourcing decision",
    intro: "Explore the tools for agricultural discovery, cited research, supplier comparison and bulk quotations.",
    image: "/agroverse-sourcing-detail.webp",
    imageAlt: "Illustrative sampling bowl of rice, turmeric and other spices",
    action: { label: "Explore the marketplace", href: "/products" },
    sections: [
      { title: "Research with sources", body: "ASK organizes available research and document evidence. Review source dates and limitations alongside each answer." },
      { title: "Compare suppliers", body: "Filter agricultural listings by commodity and origin. Review minimum orders, specifications and the scope of verification." },
      { title: "Coordinate quotations", body: "Save a shortlist, prepare an RFQ and review supplier quotations in your workspace." },
    ],
    showScreens: true,
  },
  buyers: {
    eyebrow: "Buyer solutions",
    title: "Build a clearer agricultural supplier shortlist",
    intro: "Research a commodity, compare available supplier details and prepare a bulk request for quotation.",
    image: "/commodity-rice.webp",
    imageAlt: "Illustrative long-grain rice",
    action: { label: "Find suppliers", href: "/suppliers" },
    sections: [
      { title: "Define your requirement", body: "Start with commodity, quantity, destination and specifications. Use ASK for sourced trade context where available." },
      { title: "Review the evidence", body: "Compare origin, minimum order and supplier-declared terms. Verification covers the evidence reviewed and its date." },
      { title: "Request quotations", body: "Save relevant suppliers and prepare an RFQ. Review responses before accepting an agreed order." },
    ],
  },
  suppliers: {
    eyebrow: "Supplier solutions",
    title: "Present your commodities to sourcing teams",
    intro: "Create an organization profile, list agricultural products and respond to relevant buying requirements.",
    image: "/commodity-turmeric.webp",
    imageAlt: "Illustrative turmeric commodity photograph",
    action: { label: "Create an account", href: "/auth/register" },
    sections: [
      { title: "Describe your supply", body: "Add commodity specifications, origin, minimum order and indicative terms where available." },
      { title: "Submit evidence", body: "Share documents for authorized review. Verification status describes the scope of that review." },
      { title: "Respond to RFQs", body: "Review relevant requests and submit quotations with quantity, currency and delivery terms." },
    ],
  },
  "trade-intelligence": {
    eyebrow: "Trade intelligence",
    title: "Research agricultural trade lanes with context",
    intro: "Explore source-backed trade statistics, official references and research for a selected commodity and country pair.",
    image: "/agroverse-sourcing-detail.webp",
    imageAlt: "Illustrative agricultural commodities used in sourcing research",
    action: { label: "Open trade intelligence", href: "/trade-intelligence" },
    sections: [
      { title: "Choose a trade lane", body: "Select commodity, origin, destination and HS code. India–UAE basmati is one example to explore." },
      { title: "Check the source", body: "Review reporting periods, units and references. Aggregate trade statistics do not prove an individual buyer’s intent." },
      { title: "Save research", body: "Use the research workspace to review findings and save supported reports for your organization." },
    ],
  },
  about: {
    eyebrow: "About AGROVERSE",
    title: "A sourcing workspace built for agricultural trade",
    intro: "Our focus is to connect India-first agricultural supply with international buying needs through research and structured sourcing workflows.",
    image: "/agroverse-sourcing-detail.webp",
    imageAlt: "Illustrative rice and spice sampling scene",
    action: { label: "Explore the platform", href: "/features" },
    sections: [
      { title: "Our mission", body: "Make agricultural sourcing easier to research and coordinate through clear evidence and accessible workflows." },
      { title: "Our approach", body: "Keep listings, verification evidence, trade statistics and buyer requests distinct so users can assess each on its own terms." },
      { title: "Our scope", body: "The platform records agreed orders and manual milestones. Live payments, escrow and freight booking are not enabled." },
    ],
  },
};
