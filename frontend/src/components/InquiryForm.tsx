"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Loader2, MessageSquare } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { apiFetch, buildQueryString } from "@/lib/api";
import { ErrorBanner } from "./StateFeedback";
import { TURNSTILE_ENABLED, TurnstileField } from "./TurnstileField";

type RfqPrefill = {
  title?: string;
  category?: string;
  hs_code?: string;
  quantity?: string | number;
  unit?: string;
};

type Props = {
  targetId: string;
  organizationId: string;
  companyType: "buyer" | "supplier" | "both";
  initialSubject: string;
  product?: boolean;
  rfqPrefill?: RfqPrefill;
};

export function InquiryForm({
  targetId,
  organizationId,
  companyType,
  initialSubject,
  product,
  rfqPrefill,
}: Props) {
  const { isAuthenticated, org, role, canBuy, canSupply } = useAuth();
  const router = useRouter();
  const [subject, setSubject] = useState(initialSubject.slice(0, 220));
  const [message, setMessage] = useState("");
  const [token, setToken] = useState("");
  const [sending, setSending] = useState(false);
  const [approved, setApproved] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [tradeRequest, setTradeRequest] = useState({ quantity: "", unit: "", destination: "", incoterm: "" });
  const [confirmItems, setConfirmItems] = useState(["Available stock", "Price and currency", "GST applicability", "Shipping and payment terms"]);
  const confirmationOptions = ["Available stock", "Price and currency", "GST applicability", "Shipping and payment terms"];
  const requestLines = product ? [
    tradeRequest.quantity && `Requested quantity: ${tradeRequest.quantity} ${tradeRequest.unit}`.trim(),
    tradeRequest.destination && `Delivery destination: ${tradeRequest.destination}`,
    tradeRequest.incoterm && `Preferred Incoterm / place: ${tradeRequest.incoterm}`,
    confirmItems.length > 0 && `Please confirm: ${confirmItems.join(", ")}`,
  ].filter(Boolean).join("\n") : "";
  const fullMessage = [message.trim(), requestLines].filter(Boolean).join("\n\n");
  const returnPath = `/${product ? "products" : "companies"}/${targetId}?draft=1#inquiry`;

  const actAsSupplier =
    (role === "supplier" || (org?.org_type === "both" && companyType === "buyer")) &&
    canSupply &&
    companyType !== "supplier";
  const actAsBuyer = canBuy && companyType !== "buyer";
  const canContact = org?.id !== organizationId && (actAsSupplier || actAsBuyer);
  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (active && new URLSearchParams(window.location.search).get("draft") === "1") {
        setMessage(product
          ? "Hello, please share your quotation, available quantity, specifications and delivery terms."
          : "Hello, I would like to discuss your agricultural trade requirements. Please share the commodity, quantity and delivery terms.");
      }
    });
    return () => { active = false; };
  }, [product]);

  const rfqHref = `/rfqs${buildQueryString({
    compose: 1,
    title: rfqPrefill?.title,
    category: rfqPrefill?.category,
    hs_code: rfqPrefill?.hs_code,
    quantity: rfqPrefill?.quantity,
    unit: rfqPrefill?.unit,
  })}`;

  async function send(event: React.FormEvent) {
    event.preventDefault();
    if (!canContact || !approved || sending || !fullMessage || fullMessage.length > 4000 || (TURNSTILE_ENABLED && !token)) return;
    setSending(true);
    setError(null);
    try {
      const sendAsSupplier = actAsSupplier && !actAsBuyer;
      const thread = await apiFetch<{ id: string }>("/inquiries", {
        method: "POST",
        body: JSON.stringify({
          [sendAsSupplier ? "buyer_org_id" : "supplier_org_id"]: organizationId,
          product_id: product ? targetId : undefined,
          subject: subject.trim(),
          initial_message: fullMessage,
          turnstile_token: token || undefined,
        }),
      });
      router.push(`/inquiries?thread=${encodeURIComponent(thread.id)}`);
    } catch (err) {
      setError(err);
      setSending(false);
      setToken("");
    }
  }

  return (
    <section id={product ? "inquiry" : undefined} className="panel space-y-3 p-5">
      <h2 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
        <MessageSquare className="h-4 w-4 text-brand" aria-hidden="true" /> Send Direct Inquiry
      </h2>
      {!isAuthenticated ? (
        <Link
          className="btn-primary w-full py-2 text-xs"
          href={`/auth/login?next=${encodeURIComponent(returnPath)}`}
        >
          Sign In to Send Inquiry
        </Link>
      ) : !canContact ? (
        <p className="text-sm text-muted">
          {org?.id === organizationId
            ? "This is your own organization."
            : `Sign in as a ${companyType === "buyer" ? "supplier" : "buyer"} to contact this organization.`}
        </p>
      ) : (
        <form onSubmit={send} className="space-y-3">
          {product && <fieldset className="space-y-3 rounded-lg border border-line bg-canvas p-3">
            <legend className="px-1 text-xs font-semibold text-ink">Trade inquiry details</legend>
            {([
              ["quantity", "Requested quantity", "number"],
              ["unit", "Unit (e.g. MT or kg)", "text"],
              ["destination", "Delivery destination / port", "text"],
              ["incoterm", "Preferred Incoterm and place", "text"],
            ] as const).map(([field, label, type]) => <label key={field} className="block text-xs text-muted">
              {label}
              <input type={type} min={type === "number" ? "0.001" : undefined} step={type === "number" ? "any" : undefined}
                maxLength={120} className="input-dark mt-1" value={tradeRequest[field]}
                onChange={e => { setTradeRequest(prev => ({ ...prev, [field]: e.target.value })); setApproved(false); }} />
            </label>)}
            <p className="text-xs font-medium text-muted">Ask supplier to confirm</p>
            {confirmationOptions.map(item => <label key={item} className="flex items-center gap-2 text-xs text-ink">
              <input type="checkbox" checked={confirmItems.includes(item)} onChange={e => {
                setConfirmItems(prev => e.target.checked ? [...prev, item] : prev.filter(value => value !== item));
                setApproved(false);
              }} />{item}
            </label>)}
          </fieldset>}
          <label className="block text-xs text-muted">
            Subject
            <input
              id="inq-subject"
              className="input-dark mt-1"
              required
              minLength={2}
              maxLength={220}
              value={subject}
              onChange={(event) => { setSubject(event.target.value); setApproved(false); }}
            />
          </label>
          <label className="block text-xs text-muted">
            Quantity, destination port &amp; requirements
            <textarea
              id="inq-msg"
              rows={4}
              required={!product}
              maxLength={4000}
              className="input-dark mt-1"
              value={message}
              onChange={(event) => { setMessage(event.target.value); setApproved(false); }}
            />
          </label>
          {fullMessage.length > 4000 && <p role="alert" className="text-xs text-danger">Please shorten the inquiry to 4,000 characters.</p>}
          <TurnstileField value={token} onChange={setToken} action="inquiry" />
          <label className="flex items-start gap-2 text-sm text-muted">
            <input type="checkbox" checked={approved} onChange={event => setApproved(event.target.checked)} />
            I have reviewed and approve sending this inquiry to this organization.
          </label>
          {error ? <ErrorBanner error={error} /> : null}
          <button
            type="submit"
            className="btn-primary inline-flex w-full items-center justify-center gap-2 py-2 text-xs"
            aria-busy={sending}
            disabled={
              sending ||
              subject.trim().length < 2 ||
              !fullMessage ||
              fullMessage.length > 4000 ||
              !approved ||
              (TURNSTILE_ENABLED && !token)
            }
          >
            {sending ? <><Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Sending…</> : "Send Inquiry"}
          </button>
        </form>
      )}
      {product && (
        <Link href={rfqHref} className="btn-amber block w-full py-2 text-center text-xs">
          Or Create Formal RFQ
        </Link>
      )}
    </section>
  );
}
