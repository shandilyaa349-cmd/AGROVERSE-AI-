function resolveApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (!configured && process.env.NODE_ENV === "production") {
    throw new Error(
      "NEXT_PUBLIC_API_URL must be configured for production builds; refusing to call localhost."
    );
  }
  const raw = (configured || "http://127.0.0.1:8001/api/v1").replace(/\/$/, "");
  return raw.endsWith("/api/v1") ? raw : `${raw}/api/v1`;
}

export const API_BASE_URL = resolveApiBaseUrl();

export const TRADE_DISCLAIMER =
  "An agreed order records the parties' accepted terms; it is not proof that goods, funds, customs clearance, or freight are complete. Payment processing, escrow, trade finance, customs filing, freight booking, carrier tracking, insurance, and document automation are not active or connected.";

export const OUTREACH_DISCLAIMER =
  "Outreach drafts require explicit per-draft human approval before any manual export or individual send. Automated bulk outreach and cold calling are disabled.";

export const AGRI_CERTIFICATIONS = [
  "Phytosanitary Certificate",
  "APEDA e-RCMC",
  "FSSAI",
  "HACCP",
  "ISO 22000",
  "NPOP / USDA Organic",
  "GLOBALG.A.P.",
];

export interface AgCategoryMeta {
  slug: string;
  name: string;
  hsPrefixes: string[];
  examples: string;
  allowedUnits: string[];
}

export const AG_CATEGORIES: AgCategoryMeta[] = [
  {
    slug: "grains",
    name: "Grains & Cereals",
    hsPrefixes: ["10 (excl. 1006)"],
    examples: "1001 Wheat, 1003 Barley, 1005 Maize, 1007 Sorghum, 1008 Millets",
    allowedUnits: ["kg", "mt", "quintal", "fcl", "bag_50kg"],
  },
  {
    slug: "rice",
    name: "Rice (Basmati & Non-Basmati)",
    hsPrefixes: ["1006"],
    examples: "100610 Paddy, 100620 Husked, 100630 Basmati/Milled, 100640 Broken",
    allowedUnits: ["kg", "mt", "quintal", "fcl", "bag_25kg", "bag_50kg"],
  },
  {
    slug: "pulses",
    name: "Pulses & Legumes",
    hsPrefixes: ["0713"],
    examples: "071320 Chickpeas, 071331 Mung/Urad, 071340 Lentils, 071360 Tur",
    allowedUnits: ["kg", "mt", "quintal", "fcl", "bag_50kg"],
  },
  {
    slug: "spices",
    name: "Spices & Culinary Herbs",
    hsPrefixes: ["0904–0910"],
    examples: "0904 Pepper/Chillies, 0908 Cardamom, 0909 Cumin/Coriander, 0910 Turmeric/Ginger",
    allowedUnits: ["kg", "mt", "bag_25kg", "carton"],
  },
  {
    slug: "fruits",
    name: "Fresh & Dried Fruits",
    hsPrefixes: ["08 (excl. 0801, 0802)"],
    examples: "0803 Bananas, 0804 Mangoes/Dates, 0805 Citrus, 0806 Grapes, 0810 Pomegranates",
    allowedUnits: ["kg", "mt", "crate", "carton"],
  },
  {
    slug: "vegetables",
    name: "Fresh & Preserved Vegetables",
    hsPrefixes: ["07 (excl. 0713)"],
    examples: "0701 Potatoes, 0702 Tomatoes, 0703 Onions/Garlic, 0709 Okra, 0710 Frozen Veg",
    allowedUnits: ["kg", "mt", "crate", "bag_50kg"],
  },
  {
    slug: "oilseeds",
    name: "Oilseeds & Oleaginous Fruits",
    hsPrefixes: ["1201–1208"],
    examples: "1201 Soybeans, 1202 Groundnuts, 1205 Rapeseed, 1206 Sunflower, 1207 Sesame",
    allowedUnits: ["kg", "mt", "quintal", "bag_50kg"],
  },
  {
    slug: "nuts",
    name: "Tree Nuts & Edible Kernels",
    hsPrefixes: ["0801", "0802"],
    examples: "080111 Coconut, 080131/080132 Cashew Nuts, 080211 Almonds, 080231 Walnuts",
    allowedUnits: ["kg", "mt", "carton", "tin"],
  },
  {
    slug: "seeds",
    name: "Planting Seeds & Sowing Material",
    hsPrefixes: ["1209"],
    examples: "120921 Forage Seeds, 120991 Vegetable Seeds, 120999 Sowing Seeds",
    allowedUnits: ["kg", "packet", "bag_25kg"],
  },
  {
    slug: "other_agricultural_produce",
    name: "Other Lawful Agricultural Produce",
    hsPrefixes: ["06", "0901–0903", "11", "1211", "1301–1302", "1404", "1701", "1801", "5201"],
    examples: "0901 Coffee, 0902 Tea, 130232 Guar Gum, 1701 Raw Cane Sugar, 5201 Cotton",
    allowedUnits: ["kg", "mt", "bale", "carton", "drum"],
  },
];

export const COMMON_UNITS = [
  "kg",
  "mt",
  "quintal",
  "fcl",
  "bag_25kg",
  "bag_50kg",
  "carton",
  "crate",
  "tin",
  "packet",
  "bale",
  "drum",
];

export const COMMON_COUNTRIES = [
  { code: "IN", name: "India" },
  { code: "AE", name: "United Arab Emirates" },
  { code: "SA", name: "Saudi Arabia" },
  { code: "US", name: "United States" },
  { code: "GB", name: "United Kingdom" },
  { code: "DE", name: "Germany" },
  { code: "NL", name: "Netherlands" },
  { code: "SG", name: "Singapore" },
  { code: "MY", name: "Malaysia" },
  { code: "ID", name: "Indonesia" },
  { code: "VN", name: "Vietnam" },
  { code: "EG", name: "Egypt" },
  { code: "KE", name: "Kenya" },
  { code: "BR", name: "Brazil" },
  { code: "AU", name: "Australia" },
  { code: "JP", name: "Japan" },
];
