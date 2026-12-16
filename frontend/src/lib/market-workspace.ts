export interface MarketScope {
  commodity: string;
  hs: string;
  origin: string;
  destination: string;
  include_demo: boolean;
}

export interface MarketRow {
  id: string;
  commodity: string;
  hs_code: string;
  reporter: string;
  partner: string;
  flow: string;
  year: number;
  month?: number | null;
  quantity?: number | null;
  unit?: string | null;
  value_usd?: number | null;
  source: string;
  source_id: string;
  source_url: string;
  dataset_id: string;
  retrieved_at: string;
  published_at?: string | null;
  license?: string | null;
  is_demo: boolean;
}

export interface MarketReference {
  title: string;
  jurisdiction: string;
  note: string;
  url: string;
  checked_at: string;
  published_at?: string | null;
  status: string;
  documents?: string[];
}

export interface MarketResearch {
  job_id: string;
  goal?: string;
  answer?: string | null;
  citations: Array<{ title: string; url: string; retrieved_at?: string | null; source_type?: string }>;
  limitations: string[];
  provider?: string;
}

export interface MarketView {
  filters: MarketScope;
  rows: MarketRow[];
  compliance: MarketReference[];
  disclaimer: string;
  created_at?: string;
  research?: MarketResearch;
}

export interface MarketEntry {
  id: string;
  kind: "lane" | "report";
  title: string;
  created_at: string;
  data: MarketView;
}

export const INITIAL_MARKET_SCOPE: MarketScope = {
  commodity: "basmati", hs: "100630", origin: "IN", destination: "AE", include_demo: false,
};

export function safeMarketUrl(value?: string): string | null {
  try {
    const url = new URL(value || "");
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}

export function marketQuery(scope: MarketScope): string {
  return new URLSearchParams(Object.entries(scope).map(([key, value]) => [key, String(value)])).toString();
}
