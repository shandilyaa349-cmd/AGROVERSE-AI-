"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { MessageSquare } from "lucide-react";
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
    if (!canContact || !approved || sending || (TURNSTILE_ENABLED && !token)) return;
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
          initial_message: message.trim(),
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
              required
              maxLength={4000}
              className="input-dark mt-1"
              value={message}
              onChange={(event) => { setMessage(event.target.value); setApproved(false); }}
            />
          </label>
          <TurnstileField value={token} onChange={setToken} action="inquiry" />
          <label className="flex items-start gap-2 text-sm text-muted">
            <input type="checkbox" checked={approved} onChange={event => setApproved(event.target.checked)} />
            I have reviewed and approve sending this inquiry to this organization.
          </label>
          {error ? <ErrorBanner error={error} /> : null}
          <button
            type="submit"
            className="btn-primary w-full py-2 text-xs"
            disabled={
              sending ||
              subject.trim().length < 2 ||
              !message.trim() ||
              !approved ||
              (TURNSTILE_ENABLED && !token)
            }
          >
            {sending ? "Sending…" : "Send Inquiry"}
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
