"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, Truck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { TRADE_DISCLAIMER } from "@/lib/constants";
import type { OrderOut, PaginatedResponse } from "@/lib/types";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { StatusPill } from "@/components/StatusBadges";

const MILESTONE_STATUSES = [
  "pending",
  "uploaded",
  "verified",
  "in_transit",
  "cleared",
  "delivered",
];

export default function OrdersPage() {
  const { isAuthenticated } = useAuth();
  const [orders, setOrders] = useState<OrderOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [recordTypeMap, setRecordTypeMap] = useState<Record<string, "shipment" | "document">>({});
  const [milestoneNameMap, setMilestoneNameMap] = useState<Record<string, string>>({});
  const [milestoneStatusMap, setMilestoneStatusMap] = useState<Record<string, string>>({});
  const [notesMap, setNotesMap] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<string | null>(null);

  const loadOrders = useCallback(async () => {
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const res = await apiFetch<PaginatedResponse<OrderOut> | OrderOut[]>("/orders");
      setOrders(Array.isArray(res) ? res : res.items || []);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadOrders();
    });
    return () => {
      active = false;
    };
  }, [loadOrders]);

  const handleAddShipmentMilestone = async (orderId: string) => {
    try {
      await apiFetch(`/orders/${orderId}/shipments`, {
        method: "POST",
        body: JSON.stringify({
          record_type: recordTypeMap[orderId] || "shipment",
          doc_or_milestone_name:
            milestoneNameMap[orderId]?.trim() || "Phytosanitary Certificate / Dispatch",
          status: milestoneStatusMap[orderId] || "pending",
          reference_note: notesMap[orderId]?.trim() || null,
        }),
      });
      setNotice("Shipment / document milestone recorded.");
      void loadOrders();
    } catch (err) {
      setError(err);
    }
  };

  const handleOrderStatus = async (orderId: string, status: string) => {
    try {
      await apiFetch(`/orders/${orderId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setNotice(`Order status updated to ${status}.`);
      void loadOrders();
    } catch (err) {
      setError(err);
    }
  };

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <Truck className="mx-auto h-10 w-10 text-[#00d084]" />
          <h1 className="mt-3 text-2xl font-bold text-white">Agreed Orders & Shipments</h1>
          <p className="mt-2 text-sm text-slate-300">
            Sign in to view agreed trade order records and manual shipment/document milestones.
          </p>
          <Link href="/auth/login" className="btn-primary mt-5 inline-block px-4 py-2 text-xs">
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-bold text-white sm:text-3xl">
        Agreed Orders & Shipment Milestones
      </h1>

      <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-200">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#f59e0b]" />
        <p>{TRADE_DISCLAIMER}</p>
      </div>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/10 px-4 py-2 text-xs text-[#00d084]">
          {notice}
        </div>
      )}
      {error ? <div className="mt-4"><ErrorBanner error={error} /></div> : null}

      <div className="mt-6 space-y-4">
        {loading ? (
          <LoadingSkeleton rows={3} />
        ) : orders.length === 0 ? (
          <EmptyState
            title="No agreed orders yet"
            description="Accept a supplier quotation in the RFQ Workspace to create an agreed order record."
            action={<Link href="/rfqs" className="btn-primary px-4 py-2 text-xs">Go to RFQs</Link>}
          />
        ) : (
          orders.map((order) => (
            <article key={order.id} className="panel p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-mono text-base font-bold text-white">
                    {order.order_number} · {order.product_title}
                  </h2>
                  <p className="text-xs text-slate-400">
                    {order.quantity} {order.unit} @ ${order.agreed_unit_price_usd}/{order.unit} · Total{" "}
                    <strong className="text-[#f59e0b]">${order.agreed_total_usd}</strong> · {order.incoterm}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <StatusPill label={order.status} tone="emerald" />
                  <select
                    aria-label={`Update status for ${order.order_number}`}
                    value={order.status}
                    onChange={(e) => void handleOrderStatus(order.id, e.target.value)}
                    className="rounded border border-[#25334d] bg-[#0a0f1e] px-2 py-1 text-xs text-slate-200"
                  >
                    <option value="agreed">agreed</option>
                    <option value="docs_pending">docs_pending</option>
                    <option value="in_preparation">in_preparation</option>
                    <option value="dispatched">dispatched</option>
                    <option value="delivered">delivered</option>
                    <option value="cancelled">cancelled</option>
                  </select>
                </div>
              </div>

              {order.payment_terms_note && (
                <p className="mt-2 text-xs text-slate-400">
                  Settlement Note: {order.payment_terms_note}
                </p>
              )}

              <div className="mt-4 border-t border-[#25334d] pt-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Document & Shipment Milestones
                </h3>
                {order.shipment_statuses && order.shipment_statuses.length > 0 ? (
                  <ul className="mt-2 space-y-1.5 text-xs">
                    {order.shipment_statuses.map((s) => (
                      <li key={s.id} className="rounded bg-[#0a0f1e] px-3 py-2 text-slate-200">
                        <strong className="uppercase text-[#00d084]">[{s.record_type}]</strong>{" "}
                        {s.doc_or_milestone_name} · <span className="text-[#f59e0b]">{s.status}</span>
                        {s.reference_note ? ` — ${s.reference_note}` : ""}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-1 text-xs text-slate-500">No shipment milestones logged yet.</p>
                )}

                <div className="mt-3 grid gap-2 sm:grid-cols-5">
                  <select
                    aria-label="Record type"
                    value={recordTypeMap[order.id] || "shipment"}
                    onChange={(e) =>
                      setRecordTypeMap((prev) => ({
                        ...prev,
                        [order.id]: e.target.value as "shipment" | "document",
                      }))
                    }
                    className="input-dark"
                  >
                    <option value="shipment">Shipment Milestone</option>
                    <option value="document">Trade Document</option>
                  </select>
                  <input
                    type="text"
                    placeholder="Milestone or Doc Name"
                    value={milestoneNameMap[order.id] || ""}
                    onChange={(e) =>
                      setMilestoneNameMap((prev) => ({ ...prev, [order.id]: e.target.value }))
                    }
                    className="input-dark"
                  />
                  <select
                    aria-label="Milestone status"
                    value={milestoneStatusMap[order.id] || "pending"}
                    onChange={(e) =>
                      setMilestoneStatusMap((prev) => ({ ...prev, [order.id]: e.target.value }))
                    }
                    className="input-dark"
                  >
                    {MILESTONE_STATUSES.map((m) => (
                      <option key={m} value={m}>{m.replaceAll("_", " ")}</option>
                    ))}
                  </select>
                  <input
                    type="text"
                    placeholder="Reference / BL / Note"
                    value={notesMap[order.id] || ""}
                    onChange={(e) =>
                      setNotesMap((prev) => ({ ...prev, [order.id]: e.target.value }))
                    }
                    className="input-dark"
                  />
                  <button
                    type="button"
                    onClick={() => void handleAddShipmentMilestone(order.id)}
                    className="btn-primary px-3 py-2 text-xs"
                  >
                    Log Milestone
                  </button>
                </div>
              </div>
            </article>
          ))
        )}
      </div>
    </div>
  );
}
