import { apiFetch } from "./api";

export const documentKinds = ["commercial_invoice", "proforma_invoice", "packing_list", "certificate_of_origin",
  "bill_of_lading", "purchase_order", "supplier_quotation", "trade_contract", "shipment_record",
  "certificate_of_analysis"] as const;
export const fieldNames = ["invoice_number", "invoice_date", "seller", "buyer", "commodity", "quantity", "unit",
  "unit_price", "currency", "subtotal", "tax", "charges", "total", "payment_terms", "trade_terms", "shipment_reference"];
export const itemFields = ["commodity", "quantity", "unit", "unit_price", "currency", "total"];
export const human = (s: string) => s.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
export type Field = { original: string | null; value: string | null; page: number | null };
export type Extracted = { fields: Record<string, Field>; line_items: Array<Record<string, string | number | null>> };
export type DocumentRow = { id: string; filename: string; kind: string; status: string; version: number;
  progress_stage: string; created_at: string; updated_at: string; error: string | null; attempts: number; ask_document_id: string | null };
export type DocumentDetail = DocumentRow & { pages: Array<{ page: number; text: string; method: string; location?: string }>;
  extracted: Extracted; reviewed: Extracted | null; warnings: string[];
  history: Array<{ version: number; actor_id: string; at: string; decision: string }>; reviewer_id: string | null;
  reviewed_at: string | null };
export type Difference = { field: string; left: unknown; right: unknown; status: string };
export const documentApi = {
  list: (params: URLSearchParams) => apiFetch<{ items: DocumentRow[]; total: number }>("/document-intelligence?" + params),
  get: (id: string) => apiFetch<DocumentDetail>("/document-intelligence/" + id),
  upload: (file: File, kind: string) => {
    const body = new FormData(); body.append("file", file); body.append("kind", kind);
    return apiFetch<DocumentRow>("/document-intelligence", { method: "POST", body });
  },
  original: (id: string) => apiFetch<Blob>(`/document-intelligence/${id}/original`, { responseType: "blob" }),
  retry: (id: string) => apiFetch<DocumentRow>(`/document-intelligence/${id}/retry`, { method: "POST" }),
  review: (id: string, body: { version: number; values: Record<string, string | null>;
    line_items: Array<Record<string, string | null>>; decision: string; confirm: boolean }) =>
    apiFetch<DocumentDetail>(`/document-intelligence/${id}/review`, { method: "PUT", body: JSON.stringify(body) }),
  compare: (a: string, b: string) => apiFetch<Difference[]>(`/document-intelligence/compare/${a}/${b}`),
  index: (id: string) => apiFetch<{ document_id: string }>(`/document-intelligence/${id}/ask`, { method: "POST" }),
  export: (id: string, format: string) => apiFetch<Blob>(`/document-intelligence/${id}/export?format=${format}`, { responseType: "blob" }),
  targets: (kind: string, offset = 0) => apiFetch<Array<{ id: string; label: string }>>(`/document-intelligence/targets/${kind}?offset=${offset}`),
  links: (id: string) => apiFetch<Array<{ record_type: string; record_id: string; created_at: string }>>(
    `/document-intelligence/${id}/links`),
  link: (id: string, record_type: string, record_id: string, confirm: boolean) =>
    apiFetch<{ record?: string; effect?: string; reviewed?: Extracted; linked?: boolean }>(
      `/document-intelligence/${id}/link`, { method: "POST", body: JSON.stringify({ record_type, record_id, confirm }) }),
  remove: (id: string) => apiFetch<void>(`/document-intelligence/${id}?confirm=true`, { method: "DELETE" }),
};
export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a"); a.href = url; a.download = name; a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
