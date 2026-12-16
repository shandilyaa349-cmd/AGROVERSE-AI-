export type SourcingKind = "products" | "suppliers" | "buyers" | "rfqs";
export type Criteria = {
  category?: string; hs_code?: string; keyword?: string; origin?: string; destination?: string;
  quantity?: string; unit?: "kg" | "mt" | "g" | "lb"; specifications?: string;
  currency?: "USD" | "INR" | "AED" | "EUR" | "GBP"; max_price?: string;
  require_verified?: boolean; prefer_verified?: boolean; include_demo?: boolean; weights?: Record<string, number>;
};
export type MatchFactor = { factor: string; state: "match" | "unknown" | "conflict"; reason: string; weight: number };
export type Recommendation = {
  id: string; product_id?: string; title: string; subtitle: string; href: string; updated_at: string;
  verification_checked_at?: string | null; verification: string; is_demo: boolean;
  evidence?: Array<{ scope: string; status: string; checked_at: string; source_url?: string | null }>;
  feedback?: string | null; details: Record<string, string | string[] | null>;
  match: { eligible: boolean; score: number | null; coverage: number; factors: MatchFactor[] };
};
export type RecommendationPage = { items: Recommendation[]; total: number; truncated: boolean; checked_at: string };
export type SavedSearch = {
  id: string; name: string; kind: SourcingKind; criteria: Criteria; paused: boolean;
  new_count: number; checked_at: string | null; next_run_at: string;
  new_ids: string[]; last_error?: string | null;
};
export const sourcingKinds: SourcingKind[] = ["suppliers", "buyers", "rfqs", "products"];
export const sourcingLabels: Record<SourcingKind, string> = {
  suppliers: "Recommended suppliers", buyers: "Recommended buyers", rfqs: "Public RFQs", products: "Products",
};
export const defaultWeights: Record<string, number> = {
  commodity: 35, location: 20, quantity: 20, specification: 15, verification: 10, price: 10,
};
