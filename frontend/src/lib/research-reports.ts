import { apiFetch } from "./api";

export type ReportStatus = "draft" | "finalized";
export type Section = { id: string; title: string; body: string; edited: boolean };
export type Source = { number: number; title: string; url?: string | null; source_type: string; private: boolean;
  retrieved_at?: string | null; published_at?: string | null; document_id?: string | null; location?: string | null;
  chunk_index?: number | null; page_number?: number | null; provider?: string; excerpt?: string };
export type Report = { id: string; title: string; commodity: string; country: string; template: string; status: ReportStatus;
  sections: Section[]; sources: Source[]; version: number; owner_id: string; created_at: string; updated_at: string;
  role: "owner" | "editor" | "viewer"; grants: Record<string, "editor" | "viewer">;
  citation_review: Array<{ section_id: string; unknown: string[]; needs_review: boolean; has_references: boolean; stale_sources: string[] }> };
export type Template = { id: string; name: string; sections: string[] };
export type ReportList = { total: number; items: Array<Pick<Report, "id" | "title" | "commodity" | "country" | "status" | "version" | "updated_at" | "role"> & { owner: string | null }> };
export type SourceKind = "ask" | "market" | "suppliers" | "shipment";
export type ReportInput = Pick<Report, "title" | "commodity" | "country" | "status" | "sections" | "version"> & { review_confirmed?: boolean };
export const reportsApi = {
  templates: () => apiFetch<Template[]>("/research-reports/templates"),
  members: () => apiFetch<Array<{ id: string; name: string; can_edit: boolean }>>("/research-reports/members"),
  sources: (kind: SourceKind, q = "", offset = 0) => apiFetch<Array<{ id: string; title: string }>>(
    "/research-reports/sources?" + new URLSearchParams({ kind, q, offset: String(offset) })),
  list: (params: URLSearchParams) => apiFetch<ReportList>("/research-reports?" + params.toString()),
  get: (id: string) => apiFetch<Report>("/research-reports/" + encodeURIComponent(id)),
  create: (body: { title: string; template: string; commodity: string; country: string; source?: { kind: SourceKind; ids: string[] } }) =>
    apiFetch<Report>("/research-reports", { method: "POST", body: JSON.stringify(body) }),
  saveTemplate: (id: string, name: string, share: boolean) => apiFetch<Template>(
    "/research-reports/" + encodeURIComponent(id) + "/template", { method: "POST",
      body: JSON.stringify({ name, share_with_organization: share, confirm: share }) }),
  update: (id: string, body: ReportInput) => apiFetch<Report>("/research-reports/" + encodeURIComponent(id), { method: "PUT", body: JSON.stringify(body) }),
  versions: (id: string) => apiFetch<Array<{ version: number; actor_id: string | null; actor_name: string | null; created_at: string; snapshot: ReportInput }>>("/research-reports/" + encodeURIComponent(id) + "/versions"),
  restore: (id: string, version: number, current: number) => apiFetch<Report>(`/research-reports/${encodeURIComponent(id)}/versions/${version}/restore`,
    { method: "POST", body: JSON.stringify({ version: current }) }),
  share: (id: string, user_id: string, role: "viewer" | "editor" | null) => apiFetch<Report>("/research-reports/" + encodeURIComponent(id) + "/sharing",
    { method: "POST", body: JSON.stringify({ user_id, role, confirm: true }) }),
  export: (id: string, format: "pdf" | "csv" | "md") => apiFetch<Blob>(`/research-reports/${encodeURIComponent(id)}/export?format=${format}`, { responseType: "blob" }),
};

export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
