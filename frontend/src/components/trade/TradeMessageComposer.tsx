"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useTradeSubmission } from "./useTradeSubmission";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { InquiryOut, OrderOut, RFQOut } from "@/lib/types";
import { ErrorBanner } from "@/components/StateFeedback";
import { TURNSTILE_ENABLED, TurnstileField } from "@/components/TurnstileField";

export function TradeMessageComposer({ orderId, rfqId, supplierId }: {
  orderId: string | null; rfqId: string | null; supplierId: string | null;
}) {
  const { org } = useAuth();
  const router = useRouter();
  const [party, setParty] = useState<{ buyer_org_id?: string; supplier_org_id?: string } | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [error, setError] = useState<unknown>(null);
  const { busy, run } = useTradeSubmission();
  const [navigating, setNavigating] = useState(false);
  const [token, setToken] = useState("");
  useEffect(() => {
    let active = true;
    async function load() {
      await Promise.resolve();
      if (!active) return;
      setParty(null); setError(null); setToken("");
      try {
        if (orderId) {
          const order = await apiFetch<OrderOut>("/orders/" + encodeURIComponent(orderId));
          if (!active) return;
          if (org?.id !== order.buyer_org_id && org?.id !== order.supplier_org_id) throw new Error("Order access denied.");
          setParty(org?.id === order.buyer_org_id ? { supplier_org_id: order.supplier_org_id } : { buyer_org_id: order.buyer_org_id });
          setSubject("Order " + order.order_number);
        } else if (rfqId) {
          const rfq = await apiFetch<RFQOut>("/rfqs/" + encodeURIComponent(rfqId));
          if (!active) return;
          if (org?.id === rfq.buyer_org_id && supplierId) setParty({ supplier_org_id: supplierId });
          else if (org?.id !== rfq.buyer_org_id) setParty({ buyer_org_id: rfq.buyer_org_id });
          else throw new Error("Select a supplier from the RFQ first.");
          setSubject("RFQ: " + rfq.title);
        } else throw new Error("Open a conversation from an RFQ or order.");
      } catch (e) { if (active) setError(e); }
    }
    void load();
    return () => { active = false; };
  }, [orderId, rfqId, supplierId, org?.id]);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!party || (TURNSTILE_ENABLED && !token)) return;
    if (subject.trim().length < 2 || !body.trim()) {
      setError(new Error("Enter a subject of at least 2 characters and a message.")); return;
    }
    await run(async () => {
      setError(null);
      try {
        const thread = await apiFetch<InquiryOut>("/inquiries", { method: "POST", body: JSON.stringify({
          ...party, order_id: orderId || undefined, rfq_id: rfqId || undefined,
          subject: subject.trim(), initial_message: body.trim(), turnstile_token: token || undefined,
        }) });
        setNavigating(true);
        router.push("/inquiries?thread=" + encodeURIComponent(thread.id));
      } catch (e) { setError(e); setToken(""); }
    });
  }
  return <section className="panel mt-5 p-5">
    <h2 className="text-lg font-semibold text-brand">Start a private trade conversation</h2>
    {error ? <ErrorBanner error={error} /> : null}
    {!party && !error ? <p role="status">Loading trade context…</p> : null}
    {party && <form onSubmit={submit} className="mt-3 space-y-3">
      <label className="block">Subject<input className="input-dark" required minLength={2} maxLength={220} value={subject} onChange={e => setSubject(e.target.value)} /></label>
      <label className="block">Message<textarea className="input-dark" required maxLength={4000} rows={4} value={body} onChange={e => setBody(e.target.value)} /></label>
      <TurnstileField value={token} onChange={setToken} action="inquiry" />
      <button className="btn-primary" disabled={busy || navigating || (TURNSTILE_ENABLED && !token)}>{busy ? "Sending…" : "Send private message"}</button>
    </form>}
  </section>;
}
