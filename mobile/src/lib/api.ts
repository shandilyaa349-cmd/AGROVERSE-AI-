import { api, publicApi } from "./session";
import { idPath } from "./core";
import type { Page, Product, Rfq, Quote, Order, Shipment, Conversation, Message, Job, Notification, RecordData } from "./types";
const v = "/api/v1";
const ask = "/api/ask";
export const trade = {
  reportAnswer: (messageId: string, content: string) => api(v + "/support/requests", {
    method: "POST", body: { topic: "research", subject: "Report offensive AI content",
      message: "Reported ASK answer " + idPath(messageId) + "\n\n" + content.slice(0, 2000) }
  }),
  deleteAccount: (password: string) => api<{ retention_notice?: string }>(v + "/privacy/requests", {
    method: "POST", body: { request_type: "deletion", password }
  }),
  products: (q = "", country = "", category = "", page = 1, hs = "", verification = "") =>
    publicApi<Page<Product>>(v + "/products?" + new URLSearchParams({ q, origin_country: country, category, hs_code: hs,
      verification_status: verification, page: String(page), page_size: "20" })),
  companies: (q = "", country = "", category = "", page = 1, verification = "") =>
    publicApi<Page<{ id: string; display_name: string; country: string; verification_status?: string; is_demo?: boolean }>>(
      v + "/companies?" + new URLSearchParams({ q, country_code: country, category, company_type: "supplier",
        verification_status: verification, page: String(page), page_size: "20" })),
  company: (id: string) => publicApi<RecordData>(v + "/companies/" + idPath(id)),
  rfqs: (page = 1) => api<Page<Rfq>>(v + "/rfqs?page=" + page + "&page_size=20"),
  publicRfqs: (page = 1) => api<Page<Rfq>>(v + "/rfqs/public?page=" + page + "&page_size=20"),
  drafts: () => api<{ id: string; data: RecordData; published_rfq_id?: string }[]>(v + "/rfq-drafts"),
  saveDraft: (body: RecordData, id?: string) => api<{ id: string }>(v + "/rfq-drafts" + (id ? "/" + idPath(id) : ""), { method: id ? "PATCH" : "POST", body }),
  publish: (id: string) => api<Rfq>(v + "/rfq-drafts/" + idPath(id) + "/publish", { method: "POST", body: { confirmed: true } }),
  quotes: (id: string) => api<Quote[]>(v + "/rfqs/" + idPath(id) + "/quotes"),
  myQuotes: () => api<Page<Quote>>(v + "/quotes?page=1&page_size=20"),
  accept: (id: string) => api<Quote>(v + "/quotes/" + idPath(id), { method: "PATCH", body: { status: "accepted", confirmed: true } }),
  orders: () => api<Order[]>(v + "/orders"),
  order: (id: string) => api<Order>(v + "/orders/" + idPath(id)),
  shipments: () => api<Page<Shipment>>(v + "/trade-operations/shipments?limit=50"),
  shipment: (id: string) => api<Shipment>(v + "/trade-operations/shipments/" + idPath(id)),
  uploadShipment: (id: string, body: FormData) => api(v + "/trade-operations/shipments/" + idPath(id) + "/documents", { method: "POST", body }),
  leads: () => api<{ id: string; target_id: string; target_title?: string; target_type: string }[]>(v + "/leads"),
  saveCompany: (id: string) => api(v + "/leads", { method: "POST", body: { target_type: "company", target_id: idPath(id), status: "shortlisted" } }),
  removeLead: (id: string) => api(v + "/leads/" + idPath(id), { method: "DELETE" }),
  notifications: () => api<Notification[]>(v + "/notifications"),
  read: (id: string) => api(v + "/notifications/" + idPath(id) + "/read", { method: "POST" }),
  conversations: (q = "", offset = 0) => api<Conversation[]>(ask + "/conversations?" + new URLSearchParams({ q, limit: "50", offset: String(offset) })),
  createConversation: (title: string) => api<Conversation>(ask + "/conversations", { method: "POST", body: { title: title.slice(0, 80), default_mode: "auto", default_depth: "quick" } }),
  messages: (id: string, before?: string) => api<Message[]>(ask + "/conversations/" + idPath(id) + "/messages?limit=50" +
    (before ? "&before=" + idPath(before) : "")),
  send: (id: string, content: string, mode: string, key: string, documentId?: string) =>
    api<{ message: Message; job: Job }>(ask + "/conversations/" + idPath(id) + "/messages", { method: "POST",
      headers: { "Idempotency-Key": key }, body: { content, mode, depth: "quick", extra_params: { policy_mode: "local_only" },
        attachments: documentId ? [{ document_id: documentId }] : [] } }),
  job: (id: string) => api<Job>(ask + "/jobs/" + idPath(id)),
  cancelJob: (id: string) => api<Job>(ask + "/jobs/" + idPath(id) + "/cancel", { method: "POST" }),
  upload: (body: FormData) => api<{ id: string; status: string; original_filename: string }>(ask + "/documents", { method: "POST", body }),
  documents: () => api<{ id: string; status: string; original_filename: string }[]>(ask + "/documents"),
  deleteDocument: (id: string) => api(ask + "/documents/" + idPath(id), { method: "DELETE" })
};
