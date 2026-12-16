export type HelpArticle = {
  slug: string; title: string; category: string; body: string;
  state: "draft" | "published"; audience: "public" | "internal"; revision: number; updated_at: string;
};
export type TicketStatus = "open" | "in_progress" | "waiting_customer" | "resolved" | "closed";
export type Priority = "low" | "normal" | "high" | "urgent";
export type SupportTicket = {
  id: string; topic: string; subject: string; message: string; status: TicketStatus; priority: Priority;
  reply: string | null; assigned_to: string | null; feedback_type: string | null; rating: number | null;
  first_response_at: string | null; resolved_at: string | null; created_at: string; updated_at: string;
};
export type TicketDetail = SupportTicket & {
  messages: { id: string; body: string; staff: boolean; internal: boolean; created_at: string }[];
  attachments: { id: string; filename: string; size_bytes: number }[];
};
export const topics = [
  ["getting_started", "Getting Started"], ["buyer", "Buyer Guide"], ["supplier", "Supplier Guide"],
  ["research", "ASK AI"], ["rfq", "RFQs and Quotations"], ["orders", "Orders and Milestones"],
  ["verification", "Company Verification"], ["account", "Account"], ["privacy", "Privacy"],
  ["troubleshooting", "Troubleshooting"], ["feedback", "Product feedback"], ["other", "Other"],
] as const;
export const statusLabel = (value: string) => value.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
export const formatDate = (value: string) => new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export const topicLabel = (value: string) => topics.find(([key]) => key === value)?.[1] || statusLabel(value);
