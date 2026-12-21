import { apiFetch } from "./api";

export type Filters = {
  start: string; end: string; commodity: string; supplier: string | null; buyer: string | null;
  origin: string; destination: string; order_status: string; rfq_status: string; include_demo: boolean;
};
export const widgets = ["overview", "procurement", "suppliers", "lanes", "documents", "research", "financial", "alerts"] as const;
export type Widget = typeof widgets[number];
export type Metric = number | null | Record<string, number>;
export type Dashboard = {
  filters: Filters; generated_at: string; definitions: Record<string, string>;
  metrics: Record<string, Metric>; trend: { week: string; rfqs: number }[];
  volume: { commodity: string; unit: string; quantity: string; observations: number }[];
  alerts: { key: string; rule: string; url: string; acknowledged: boolean }[];
  external_trade: { source: string; source_url: string | null; year: number; month: number | null;
    flow: string; reporter: string; partner: string; value_usd: number | null; quantity: number | null;
    unit: string | null; retrieved_at: string; is_demo: boolean; is_estimate: boolean | null }[];
  financial: Record<string, { currency: string; commodity?: string; amount?: string; amount_minor?: number; estimated?: string;
    basis?: string; simulated?: boolean; observations: number }[] | null>;
};
export type Supplier = { id: string; name: string; verification_status: string | null; quotation_observations: number; accepted_quotations: number;
  response_hours: number | null; response_observations: number; orders: number; delivered_orders: number;
  delivery_observations: number; on_time_pct: number | null; document_observations: number | null;
  verified_documents: number | null; recorded_quantity_issues: number };
export type Artifact = { id: string; name: string; status: string; visibility: string; can_edit?: boolean;
  kind?: string; data: { filters?: Filters; widgets?: Widget[]; cadence?: string; insight?: string;
    metrics?: Record<string, Metric>; suppliers?: Supplier[]; external_trade?: Dashboard["external_trade"];
    generated_at?: string; last_error?: string }; next_at: string | null };
export type RecordItem = { id: string; title: string; status: string; created_at: string; url: string };
export type Page<T> = { items: T[]; total: number };

export function defaultFilters(): Filters {
  const end = new Date();
  const start = new Date(end);
  start.setUTCDate(start.getUTCDate() - 89);
  return { start: start.toISOString().slice(0, 10), end: end.toISOString().slice(0, 10), commodity: "",
    supplier: null, buyer: null, origin: "", destination: "", order_status: "", rfq_status: "", include_demo: false };
}
export function query(filters: Filters, extra: Record<string, string | number> = {}) {
  const p = new URLSearchParams();
  for (const [key, value] of Object.entries({ ...filters, ...extra })) {
    if (value !== null && value !== "" && value !== false) p.set(key, String(value));
  }
  return "?" + p.toString();
}
export const biApi = {
  get: <T,>(path: string, signal?: AbortSignal) => apiFetch<T>("/business-intelligence" + path, { signal }),
  send: <T,>(path: string, method: string, body?: unknown) => apiFetch<T>("/business-intelligence" + path, {
    method, ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  }),
  download: (path: string) => apiFetch<Blob>("/business-intelligence" + path, { responseType: "blob" }),
};
