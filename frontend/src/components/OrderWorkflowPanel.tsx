"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  ClipboardCheck,
  Download,
  FileText,
  Plus,
  Upload,
} from "lucide-react";
import { useTradeSubmission } from "@/components/trade/useTradeSubmission";
import { apiFetch } from "@/lib/api";
import { WorkspaceShareButton } from "@/components/WorkspaceShareButton";
import { getCountryName } from "@/lib/constants";
import type { OrderOut, ShipmentStatusOut } from "@/lib/types";
import { DemoBadge, StatusPill } from "@/components/StatusBadges";

export const MILESTONE_STATUSES = [
  "pending",
  "uploaded",
  "verified",
  "in_transit",
  "cleared",
  "delivered",
] as const;

const NEXT_MILESTONE_OPTIONS: Record<string, string[]> = {
  pending: ["uploaded", "verified", "in_transit", "cleared", "delivered"],
  uploaded: ["verified", "in_transit", "cleared", "delivered"],
  verified: ["in_transit", "cleared", "delivered"],
  in_transit: ["cleared", "delivered"],
  cleared: ["delivered"],
  delivered: [],
};

export const ORDER_TRANSITIONS: Record<string, string[]> = {
  agreed: ["docs_pending", "in_preparation", "cancelled"],
  docs_pending: ["in_preparation", "cancelled"],
  in_preparation: ["dispatched", "cancelled"],
  dispatched: ["delivered", "cancelled"],
  delivered: [],
  cancelled: [],
};

function getExportChecklistForIncoterm(incoterm: string) {
  const upper = (incoterm || "FOB").toUpperCase();
  const freightOwner =
    upper === "CIF" || upper === "CFR" || upper === "DDP"
      ? "Exporter-arranged freight"
      : "Buyer-nominated carrier / port";
  return [
    { name: "Commercial Invoice", type: "document" as const, note: `Incoterm ${upper}` },
    { name: "Packing List", type: "document" as const, note: "Net/gross weights & bags" },
    { name: "Certificate of Origin", type: "document" as const, note: "Chamber / Export body" },
    { name: "Phytosanitary Certificate", type: "document" as const, note: "Plant quarantine clearance" },
    { name: "Bill of Lading / Air Waybill", type: "document" as const, note: freightOwner },
    { name: "Shipping Bill / Customs Clearance", type: "document" as const, note: "HS customs declaration" },
    { name: "Pre-Shipment Quality Inspection", type: "shipment" as const, note: "Moisture & grade check" },
    { name: "Port Gate-In & Vessel Dispatch", type: "shipment" as const, note: freightOwner },
  ];
}

export function OrderWorkflowPanel({
  order,
  compact = false,
  onUpdated,
  onNotice,
  onError,
}: {
  order: OrderOut;
  compact?: boolean;
  onUpdated: () => void | Promise<void>;
  onNotice: (msg: string) => void;
  onError: (err: unknown) => void;
}) {
  const { busy, run } = useTradeSubmission();
  const [statusDraft, setStatusDraft] = useState("");
  const [savingOrderStatus, setSavingOrderStatus] = useState(false);

  const [recordType, setRecordType] = useState<"shipment" | "document">("shipment");
  const [milestoneName, setMilestoneName] = useState("");
  const [milestoneStatus, setMilestoneStatus] = useState("pending");
  const [referenceNote, setReferenceNote] = useState("");
  const [savingMilestone, setSavingMilestone] = useState(false);

  const [milestoneNextStatus, setMilestoneNextStatus] = useState<Record<string, string>>({});
  const [busyMilestoneId, setBusyMilestoneId] = useState<string | null>(null);
  const [uploadingChecklist, setUploadingChecklist] = useState<string | null>(null);

  const checklist = getExportChecklistForIncoterm(order.incoterm);
  const loggedStatuses = order.shipment_statuses || [];
  const transitions = ORDER_TRANSITIONS[order.status] || [];

  const handleOrderStatus = async () => {
    if (!statusDraft) return;
    setSavingOrderStatus(true);
    try {
      await apiFetch(`/orders/${order.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status: statusDraft }),
      });
      setStatusDraft("");
      onNotice(`Order ${order.order_number} status updated to ${statusDraft.replaceAll("_", " ")}.`);
      await onUpdated();
    } catch (err) {
      onError(err);
    } finally {
      setSavingOrderStatus(false);
    }
  };

  const handleAddMilestone = async (
    name: string,
    type: "shipment" | "document",
    status: string,
    note?: string,
    fileId?: string
  ) => {
    if (!name.trim()) {
      onError(new Error("Enter a milestone or document name before saving."));
      return;
    }
    setSavingMilestone(true);
    try {
      await apiFetch(`/orders/${order.id}/shipments`, {
        method: "POST",
        body: JSON.stringify({
          record_type: type,
          doc_or_milestone_name: name.trim(),
          status,
          reference_note: note?.trim() || null,
          file_id: fileId || null,
        }),
      });
      setMilestoneName("");
      setReferenceNote("");
      onNotice(`Recorded "${name.trim()}" milestone.`);
      await onUpdated();
    } catch (err) {
      onError(err);
    } finally {
      setSavingMilestone(false);
    }
  };

  const handlePatchMilestone = async (milestone: ShipmentStatusOut, nextStatus: string) => {
    if (!nextStatus) return;
    setBusyMilestoneId(milestone.id);
    try {
      await apiFetch(`/orders/${order.id}/shipments/${milestone.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
      setMilestoneNextStatus((prev) => {
        const next = { ...prev };
        delete next[milestone.id];
        return next;
      });
      onNotice(`Updated "${milestone.doc_or_milestone_name}" to ${nextStatus.replaceAll("_", " ")}.`);
      await onUpdated();
    } catch (err) {
      onError(err);
    } finally {
      setBusyMilestoneId(null);
    }
  };

  const uploadTradeDoc = async (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return apiFetch<{
      file_id: string;
      original_filename: string;
    }>(`/orders/${order.id}/documents`, {
      method: "POST",
      body: formData,
    });
  };

  const handleChecklistUpload = async (
    itemName: string,
    existingMilestone: ShipmentStatusOut | undefined,
    file: File | null
  ) => {
    if (!file) return;
    setUploadingChecklist(itemName);
    try {
      const uploaded = await uploadTradeDoc(file);
      if (existingMilestone) {
        await apiFetch(`/orders/${order.id}/shipments/${existingMilestone.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            status: existingMilestone.status === "pending" ? "uploaded" : existingMilestone.status,
            file_id: uploaded.file_id,
            reference_note: uploaded.original_filename,
          }),
        });
      } else {
        await apiFetch(`/orders/${order.id}/shipments`, {
          method: "POST",
          body: JSON.stringify({
            record_type: "document",
            doc_or_milestone_name: itemName,
            status: "uploaded",
            reference_note: uploaded.original_filename,
            file_id: uploaded.file_id,
          }),
        });
      }
      onNotice(`Uploaded ${uploaded.original_filename} for ${itemName}.`);
      await onUpdated();
    } catch (err) {
      onError(err);
    } finally {
      setUploadingChecklist(null);
    }
  };

  const handleDownloadTradeDoc = async (fileId: string, label: string) => {
    try {
      const blob = await apiFetch<Blob>(`/orders/${order.id}/documents/${fileId}`, {
        responseType: "blob",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = label.replace(/[^a-zA-Z0-9._-]+/g, "_");
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      onError(err);
    }
  };

  return (
    <article className="panel p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill label={order.status} tone="emerald" />
            <StatusPill label={order.category_slug} tone="neutral" />
            {order.hs_code && (
              <span className="rounded border border-line bg-canvas px-2 py-0.5 font-mono text-[11px] text-ink">
                HS {order.hs_code}
              </span>
            )}
            <DemoBadge isDemo={order.is_demo} />
          </div>
          <h2 className="mt-2 font-mono text-base font-bold text-ink sm:text-lg">
            {compact ? (
              <Link href={`/orders/${order.id}`} className="hover:text-brand hover:underline">
                {order.order_number} · {order.product_title}
              </Link>
            ) : (
              `${order.order_number} · ${order.product_title}`
            )}
          </h2>
          <p className="mt-1 text-xs text-muted">
            {order.quantity} {order.unit} @ {order.currency || "USD"} {order.agreed_unit_price ?? order.agreed_unit_price_usd}/{order.unit} · Total{" "}
            <strong className="text-warning">{order.currency || "USD"} {order.agreed_total ?? order.agreed_total_usd}</strong> · {order.incoterm}
            {order.destination_country
              ? ` · Dest ${getCountryName(order.destination_country)}`
              : ""}
          </p>
          {(order.buyer_company_name || order.supplier_company_name || order.rfq_id) && (
            <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
              {order.buyer_company_name && (
                <span>
                  Buyer: <strong className="text-ink">{order.buyer_company_name}</strong>
                </span>
              )}
              {order.supplier_company_name && (
                <span>
                  Supplier: <strong className="text-ink">{order.supplier_company_name}</strong>
                </span>
              )}
              {order.rfq_id && (
                <Link href={`/rfqs/${order.rfq_id}`} className="font-semibold text-brand hover:underline">
                  {order.rfq_title ? `RFQ: ${order.rfq_title}` : "View RFQ →"}
                </Link>
              )}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link href={`/inquiries?compose=1&order_id=${order.id}`} className="btn-secondary">Message counterparty</Link>
          <Link href="/trade-operations" className="btn-secondary">Trade operations</Link>
          {compact && (
            <Link href={`/orders/${order.id}`} className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1 text-xs">
              Open Record
            </Link>
          )}
          {transitions.length > 0 && (
            <>
              <select
                aria-label={`Next status for ${order.order_number}`}
                value={transitions.includes(statusDraft) ? statusDraft : ""}
                disabled={busy}
                onChange={(e) => setStatusDraft(e.target.value)}
                className="min-h-[44px] sm:min-h-[34px] rounded-lg border border-line bg-canvas px-2.5 py-1.5 text-xs text-ink"
              >
                <option value="">Choose next status</option>
                {transitions.map((st) => (
                  <option key={st} value={st}>
                    {st.replaceAll("_", " ")}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={busy || !transitions.includes(statusDraft) || savingOrderStatus}
                onClick={() => void run(handleOrderStatus)}
                className="btn-secondary min-h-[44px] sm:min-h-[34px] px-3 py-1 text-xs disabled:opacity-40"
              >
                {savingOrderStatus ? "Saving…" : "Update status"}
              </button>
            </>
          )}
        </div>
      </div>

      {order.payment_terms_note && (
        <p className="mt-2 text-xs text-muted">
          <strong className="text-ink">Settlement Note:</strong> {order.payment_terms_note}
        </p>
      )}
      {!compact && <section className="mt-4 border-t border-line pt-4">
        <h3 className="font-semibold text-brand">Order status history</h3>
        <ol className="mt-2 space-y-1 text-sm">
          <li>Agreed · {order.created_at ? new Date(order.created_at).toLocaleString() : "Date unavailable"}</li>
          {order.status_history?.map((entry, index) => <li key={index}>
            {entry.status?.replaceAll("_", " ")} · {new Date(entry.at).toLocaleString()}
          </li>)}
        </ol>
      </section>}

      {/* Incoterm-aware Export-Import Document & Customs Checklist */}
      <div className="mt-4 border-t border-line pt-4">
        <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-brand">
            <ClipboardCheck className="h-4 w-4" aria-hidden="true" />
            Export-Import Document &amp; Customs Checklist ({order.incoterm})
          </h3>
          <span className="text-[11px] text-muted">
            {checklist.filter((c) => loggedStatuses.some((s) => s.doc_or_milestone_name === c.name)).length}/
            {checklist.length} logged
          </span>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          {checklist.map((item) => {
            const match = loggedStatuses.find(
              (s) => s.doc_or_milestone_name.toLowerCase() === item.name.toLowerCase()
            );
            return (
              <div
                key={item.name}
                className={`flex flex-col justify-between rounded-lg border p-3 text-xs ${
                  match
                    ? "border-[#00d084]/40 bg-[#00d084]/8"
                    : "border-line bg-canvas/80"
                }`}
              >
                <div>
                  <div className="flex items-start justify-between gap-1.5">
                    <span className="font-semibold text-ink">{item.name}</span>
                    {match && (
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden="true" />
                    )}
                  </div>
                  <p className="mt-0.5 text-[11px] text-muted">{item.note}</p>
                </div>

                <div className="mt-2.5 flex flex-wrap items-center gap-1.5 pt-1">
                  {match ? (
                    <StatusPill
                      label={match.status}
                      tone={match.status === "verified" || match.status === "delivered" ? "emerald" : "amber"}
                    />
                  ) : (
                    <button
                      type="button"
                      disabled={busy || savingMilestone}
                      onClick={() =>
                        void run(() => handleAddMilestone(item.name, item.type, "pending", item.note))
                      }
                      className="btn-secondary min-h-[44px] sm:min-h-[30px] inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                    >
                      <Plus className="h-3 w-3" aria-hidden="true" />
                      Add
                    </button>
                  )}

                  {item.type === "document" && (
                    <label className="btn-secondary min-h-[44px] sm:min-h-[30px] inline-flex cursor-pointer items-center gap-1 px-2.5 py-1 text-[11px]">
                      <Upload className="h-3 w-3" aria-hidden="true" />
                      {uploadingChecklist === item.name ? "Uploading…" : match?.file_id ? "Replace" : "Upload"}
                      <input
                        type="file"
                        accept=".pdf,.png,.jpg,.jpeg,.webp"
                        disabled={busy || uploadingChecklist === item.name}
                        className="sr-only"
                        onChange={(e) => {
                          const file = e.target.files?.[0] || null;
                          e.target.value = "";
                          void run(() => handleChecklistUpload(item.name, match, file));
                        }}
                      />
                    </label>
                  )}

                  {match?.file_id && (
                    <button
                      type="button"
                      onClick={() =>
                        void handleDownloadTradeDoc(
                          match.file_id!,
                          match.attachment_filename || item.name
                        )
                      }
                      className="inline-flex min-h-[44px] sm:min-h-[30px] items-center gap-1 rounded-lg border border-[#00d084]/40 bg-[#00d084]/12 px-2.5 py-1 text-[11px] font-medium text-brand hover:bg-[#00d084]/20"
                    >
                      <Download className="h-3 w-3" aria-hidden="true" />
                      File
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Logged Milestones & Inline Progression */}
      <div className="mt-4 border-t border-line pt-4">
        <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
          <FileText className="h-3.5 w-3.5 text-brand" aria-hidden="true" />
          Logged Milestones &amp; Trade Documents ({loggedStatuses.length})
        </h3>
        <p className="mt-1 text-sm text-muted">Updates are entered manually and do not include live carrier tracking.</p>
        {loggedStatuses.length > 0 ? (
          <ul className="mt-2 space-y-2 text-xs">
            {loggedStatuses.map((s) => {
              const nextOpts = NEXT_MILESTONE_OPTIONS[s.status] || [];
              return (
                <li
                  key={s.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-canvas px-3 py-2.5 text-ink"
                >
                  <div className="min-w-0">
                    <strong className="uppercase text-brand">[{s.record_type}]</strong>{" "}
                    <span className="font-semibold text-ink">{s.doc_or_milestone_name}</span> ·{" "}
                    <span className="font-semibold text-warning">{s.status.replaceAll("_", " ")}</span>
                    {s.reference_note ? ` — ${s.reference_note}` : ""}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {s.file_id && s.record_type === "document" && <WorkspaceShareButton kind="trade_document"
                      id={s.file_id} title={s.attachment_filename || s.doc_or_milestone_name} />}
                    {s.file_id && (
                      <button
                        type="button"
                        onClick={() =>
                          void handleDownloadTradeDoc(
                            s.file_id!,
                            s.attachment_filename || s.doc_or_milestone_name
                          )
                        }
                        className="btn-secondary min-h-[44px] sm:min-h-[30px] inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                      >
                        <Download className="h-3 w-3" aria-hidden="true" />
                        {s.attachment_filename || "Download"}
                      </button>
                    )}
                    {nextOpts.length > 0 && (
                      <>
                        <select
                          aria-label={`Progress ${s.doc_or_milestone_name}`}
                          value={milestoneNextStatus[s.id] || ""}
                          onChange={(e) =>
                            setMilestoneNextStatus((prev) => ({
                              ...prev,
                              [s.id]: e.target.value,
                            }))
                          }
                          className="min-h-[44px] sm:min-h-[30px] rounded-lg border border-line bg-paper px-2 py-1 text-[11px] text-ink"
                        >
                          <option value="">Advance status…</option>
                          {nextOpts.map((opt) => (
                            <option key={opt} value={opt}>
                              {opt.replaceAll("_", " ")}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          disabled={busy || !nextOpts.includes(milestoneNextStatus[s.id]) || busyMilestoneId === s.id}
                          onClick={() =>
                            void run(() => handlePatchMilestone(s, milestoneNextStatus[s.id]))
                          }
                          className="btn-secondary min-h-[44px] sm:min-h-[30px] px-2.5 py-1 text-[11px] disabled:opacity-40"
                        >
                          {busyMilestoneId === s.id ? "Saving…" : "Save"}
                        </button>
                      </>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="mt-1 text-xs text-muted">
            No shipment milestones logged yet. Use the checklist above or add a custom entry below.
          </p>
        )}

        <div className="mt-3 grid gap-2 sm:grid-cols-5">
          <select
            aria-label="Record type"
            value={recordType}
            onChange={(e) => setRecordType(e.target.value as "shipment" | "document")}
            className="input-dark"
          >
            <option value="shipment">Shipment Milestone</option>
            <option value="document">Trade Document</option>
          </select>
          <input
            type="text"
            maxLength={120}
            aria-label="Milestone or document name"
            placeholder="Custom milestone or doc name"
            value={milestoneName}
            onChange={(e) => setMilestoneName(e.target.value)}
            className="input-dark"
          />
          <select
            aria-label="Milestone status"
            value={milestoneStatus}
            onChange={(e) => setMilestoneStatus(e.target.value)}
            className="input-dark"
          >
            {MILESTONE_STATUSES.map((m) => (
              <option key={m} value={m}>
                {m.replaceAll("_", " ")}
              </option>
            ))}
          </select>
          <input
            type="text"
            maxLength={500}
            aria-label="Reference or note"
            placeholder="Reference / BL / Note"
            value={referenceNote}
            onChange={(e) => setReferenceNote(e.target.value)}
            className="input-dark"
          />
          <button
            type="button"
            disabled={busy || savingMilestone}
            onClick={() =>
              void run(() => handleAddMilestone(milestoneName, recordType, milestoneStatus, referenceNote))
            }
            className="btn-primary px-3 py-2 text-xs"
          >
            {savingMilestone ? "Saving…" : "Log Milestone"}
          </button>
        </div>
        <p className="mt-2 text-xs text-muted">
          Entries are reported by an order party. A reference or milestone status is not a live carrier or customs check.
        </p>
      </div>
    </article>
  );
}
