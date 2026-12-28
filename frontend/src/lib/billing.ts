export type PlanId = "free" | "pro_buyer" | "pro_supplier" | "enterprise";
export type Currency = "INR" | "USD";
export type Interval = "monthly" | "annual";
export type Plan = {
  id: PlanId; name: string; seats: number; research: number; storage: number;
  features: string[]; support: string; prices?: Record<Currency, Record<Interval, number>>;
};
export type Subscription = {
  plan: PlanId; status: string; interval: Interval; currency: Currency; period_start: string; period_end: string;
  cancel_at_end: boolean; legacy: boolean; simulation: boolean; can_manage: boolean; can_view: boolean;
  payment_provider?: "simulated" | "stripe";
  revoked_reason?: string | null;
  stripe_enabled?: boolean;
  local_research_test_allowance?: number;
  limits: { seats: number; research: number; storage: number; features: string[]; support: string };
  usage: { research: number; documents: number; storage: number; seats: number };
};
export type Invoice = {
  id: string; number: string; currency: Currency; amount_minor: number; status: string;
  simulated: boolean; created_at: string; line_items: { description: string; amount_minor: number }[];
};
export function money(amount: number, currency: Currency) {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(amount / 100);
}
export function storage(bytes: number) {
  return bytes >= 1024 ** 3 ? (bytes / 1024 ** 3).toFixed(1) + " GiB" : (bytes / 1024 ** 2).toFixed(1) + " MiB";
}
