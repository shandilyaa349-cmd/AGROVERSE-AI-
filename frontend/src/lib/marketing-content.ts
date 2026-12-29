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
    eyebrow: "Features",
    title: "Trade research and sourcing tools",
    intro: "Tools for commodity discovery, cited research, supplier checks, and bulk quotes.",
    image: "/agroverse-sourcing-detail.webp",
    imageAlt: "Illustrative sampling bowl of rice, turmeric and other spices",
    action: { label: "Browse products", href: "/products" },
    sections: [
      { title: "Research with sources", body: "ASK cites available research and documents with source dates and limits." },
      { title: "Compare suppliers", body: "Filter by commodity and origin. Review MOQs, specs, and verification scope." },
      { title: "Manage quotations", body: "Build a shortlist, post an RFQ, and compare supplier quotes." },
    ],
    showScreens: true,
  },
  buyers: {
    eyebrow: "For buyers",
    title: "Source agricultural suppliers",
    intro: "Compare suppliers, review evidence, and request bulk quotes.",
    image: "/commodity-rice.webp",
    imageAlt: "Illustrative long-grain rice",
    action: { label: "Find suppliers", href: "/suppliers" },
    sections: [
      { title: "Define your order", body: "Set commodity, quantity, destination, and specs. Use ASK for sourced context." },
      { title: "Review evidence", body: "Check origin, MOQ, and terms. Verification covers only reviewed files and dates." },
      { title: "Request quotes", body: "Shortlist suppliers, post an RFQ, and compare offers before confirming." },
    ],
  },
  suppliers: {
    eyebrow: "For suppliers",
    title: "Sell agricultural products",
    intro: "List products, share compliance records, and quote buying leads.",
    image: "/commodity-turmeric.webp",
    imageAlt: "Illustrative turmeric commodity photograph",
    action: { label: "Create account", href: "/auth/register" },
    sections: [
      { title: "List your supply", body: "Add specs, origin, MOQ, and indicative pricing." },
      { title: "Submit evidence", body: "Upload documents for review. Badges reflect the exact review scope." },
      { title: "Quote RFQs", body: "Send quotes with quantity, currency, and delivery terms." },
    ],
  },
  "trade-intelligence": {
    eyebrow: "Trade intelligence",
    title: "Agricultural trade lane data",
    intro: "Statistics and official references by commodity and route.",
    image: "/agroverse-sourcing-detail.webp",
    imageAlt: "Illustrative agricultural commodities used in sourcing research",
    action: { label: "Open trade data", href: "/trade-intelligence" },
    sections: [
      { title: "Pick a lane", body: "Select commodity, origin, destination, and HS code, such as India to UAE basmati." },
      { title: "Check sources", body: "Review periods, units, and citations. Macro trade data does not confirm individual buyer intent." },
      { title: "Save reports", body: "Store findings and source links in your organization workspace." },
    ],
  },
  about: {
    eyebrow: "About",
    title: "About AGROVERSE AI",
    intro: "India-first agricultural supply connected to global buyers through research and structured RFQs.",
    image: "/agroverse-sourcing-detail.webp",
    imageAlt: "Illustrative rice and spice sampling scene",
    action: { label: "View features", href: "/features" },
    sections: [
      { title: "Mission", body: "Make bulk agricultural sourcing easier to research and coordinate." },
      { title: "Evidence first", body: "Keep listings, verification files, trade stats, and RFQs clearly separated." },
      { title: "Current scope", body: "Tracks agreed orders and manual milestones. Live payments, escrow, and freight booking are not enabled." },
    ],
  },
};
