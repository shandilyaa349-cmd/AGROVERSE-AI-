"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  CheckCircle2,
  ClipboardCheck,
  Mail,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Users,
} from "lucide-react";

import { ErrorBanner, EmptyState, LoadingSkeleton } from "@/components/StateFeedback";
import { StatusPill } from "@/components/StatusBadges";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

type Overview = {
  prospects: number;
  verified_contacts: number;
  campaigns: number;
  pending_approvals: number;
  sent_messages: number;
  unread_replies: number;
  policy: string;
};

type Prospect = {
  id: string;
  company_name: string;
  role: string;
  country: string | null;
  category_slug: string | null;
  contact_name: string | null;
  contact_email: string | null;
  contact_status: string;
  opt_in_verified: boolean;
  stage: string;
};

type Campaign = {
  id: string;
  name: string;
  product_context: string | null;
  category_slug: string | null;
  status: string;
};

type Draft = {
  id: string;
  prospect_id: string;
  recipient_email: string;
  subject: string;
  body: string;
  status: string;
  provider_used: string | null;
};

type Reply = {
  id: string;
  prospect_id: string;
  subject: string | null;
  body: string;
  intent: string | null;
  status: string;
  created_at: string;
};

const emptyOverview: Overview = {
  prospects: 0,
  verified_contacts: 0,
  campaigns: 0,
  pending_approvals: 0,
  sent_messages: 0,
  unread_replies: 0,
  policy: "",
};

export default function OutreachPage() {
  const { isAuthenticated, loading: authLoading } = useAuth();
  const [overview, setOverview] = useState<Overview>(emptyOverview);
  const [prospects, setProspects] = useState<Prospect[]>([]);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [replies, setReplies] = useState<Reply[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [companyName, setCompanyName] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [country, setCountry] = useState("");
  const [category, setCategory] = useState("rice");
  const [searchQuery, setSearchQuery] = useState("rice importer");
  const [campaignName, setCampaignName] = useState("");
  const [productContext, setProductContext] = useState("1121 basmati rice supply from India");
  const [selectedProspect, setSelectedProspect] = useState("");
  const [reviewedDraft, setReviewedDraft] = useState<Record<string, boolean>>({});

  const load = useCallback(async () => {
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [summary, people, campaignRows, draftRows, replyRows] = await Promise.all([
        apiFetch<Overview>("/outreach/overview"),
        apiFetch<Prospect[]>("/outreach/prospects"),
        apiFetch<Campaign[]>("/outreach/campaigns"),
        apiFetch<Draft[]>("/outreach/drafts"),
        apiFetch<Reply[]>("/outreach/replies"),
      ]);
      setOverview(summary);
      setProspects(people);
      setCampaigns(campaignRows);
      setDrafts(draftRows);
      setReplies(replyRows);
      if (!selectedProspect && people[0]) setSelectedProspect(people[0].id);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, selectedProspect]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) void load();
    });
    return () => {
      active = false;
    };
  }, [load]);

  const createProspect = async (event: React.FormEvent) => {
    event.preventDefault();
    setNotice(null);
    try {
      await apiFetch("/outreach/prospects", {
        method: "POST",
        body: JSON.stringify({
          company_name: companyName.trim(),
          contact_email: contactEmail.trim() || null,
          country: country.trim() || null,
          category_slug: category,
          role: "buyer",
        }),
      });
      setCompanyName("");
      setContactEmail("");
      setCountry("");
      setNotice("Prospect added. Add evidence and verify the address before approval or sending.");
      await load();
    } catch (err) {
      setError(err);
    }
  };

  const discover = async (event: React.FormEvent) => {
    event.preventDefault();
    setNotice(null);
    try {
      await apiFetch("/outreach/discover", {
        method: "POST",
        body: JSON.stringify({ q: searchQuery.trim(), category_slug: category, country: country.trim() || null }),
      });
      setNotice("Discovery completed from approved AGROVERSE marketplace listings. No contact was inferred.");
      await load();
    } catch (err) {
      setError(err);
    }
  };

  const createCampaign = async (event: React.FormEvent) => {
    event.preventDefault();
    try {
      await apiFetch("/outreach/campaigns", {
        method: "POST",
        body: JSON.stringify({ name: campaignName.trim(), product_context: productContext.trim(), category_slug: category }),
      });
      setCampaignName("");
      setNotice("Campaign created in draft mode. Every message remains individually approval-gated.");
      await load();
    } catch (err) {
      setError(err);
    }
  };

  const createDraft = async () => {
    if (!selectedProspect) return;
    try {
      await apiFetch("/outreach/drafts", {
        method: "POST",
        body: JSON.stringify({
          prospect_id: selectedProspect,
          campaign_id: campaigns[0]?.id || null,
        }),
      });
      setNotice("Personalized draft created from recorded prospect facts. Review it before approval.");
      await load();
    } catch (err) {
      setError(err);
    }
  };

  const updateDraft = async (id: string, action: "approve" | "send") => {
    try {
      await apiFetch(`/outreach/drafts/${id}/${action}`, {
        method: "POST",
        ...(action === "approve" ? { body: JSON.stringify({ approval_confirmed: true }) } : {}),
      });
      setNotice(action === "approve" ? "Draft approved by you; it is still one-recipient only." : "Approved message delivered through the configured email adapter.");
      await load();
    } catch (err) {
      setError(err);
    }
  };

  const createGmailDraft = async (draft: Draft) => {
    try {
      const result = await apiFetch<{ draft_id: string }>(`/outreach/drafts/${draft.id}/gmail-draft`, {
        method: "POST",
        body: JSON.stringify({ approval_confirmed: true }),
      });
      setNotice(`Copied to Gmail Drafts (draft ${result.draft_id}). No email was sent.`);
    } catch (err) {
      setError(err);
    }
  };

  if (authLoading || loading) {
    return <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6"><LoadingSkeleton rows={8} /></div>;
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16 text-center sm:px-6">
        <Users className="mx-auto h-10 w-10 text-[#00d084]" />
        <h1 className="mt-4 text-3xl font-bold text-white">Sales & Outreach workspace</h1>
        <p className="mt-2 text-sm text-slate-400">Sign in to research prospects, manage campaigns, and review approval-gated messages.</p>
        <Link href="/auth/login" className="btn-primary mt-6 inline-flex">Sign in</Link>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00d084]">AGROVERSE workspace</p>
          <h1 className="mt-2 text-3xl font-bold text-white">Agriculture Sales & Outreach</h1>
          <p className="mt-2 max-w-3xl text-sm text-slate-400">Discover page-backed agriculture buyers and suppliers, retain evidence, verify contact signals, and prepare one-to-one outreach without fabricated claims.</p>
        </div>
        <div className="flex gap-2">
          <Link href="/ask" className="btn-secondary inline-flex items-center gap-2"><ArrowUpRight className="h-4 w-4" /> Open ASK</Link>
          <button type="button" onClick={() => void load()} className="btn-secondary inline-flex items-center gap-2"><RefreshCw className="h-4 w-4" /> Refresh</button>
        </div>
      </div>

      {error ? <div className="mt-5"><ErrorBanner error={error} /></div> : null}
      {notice ? <div className="mt-5 rounded-lg border border-[#00d084]/30 bg-[#00d084]/10 px-4 py-3 text-sm text-[#a7f3d0]">{notice}</div> : null}

      <div className="mt-6 grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          ["Prospects", overview.prospects],
          ["Verified", overview.verified_contacts],
          ["Campaigns", overview.campaigns],
          ["To review", overview.pending_approvals],
          ["Sent", overview.sent_messages],
          ["Replies", overview.unread_replies],
        ].map(([label, value]) => <div key={label} className="panel p-4"><p className="text-xs text-slate-400">{label}</p><p className="mt-1 text-2xl font-semibold text-white">{value}</p></div>)}
      </div>

      <div className="mt-6 grid gap-5 lg:grid-cols-[1.1fr_0.9fr]">
        <section className="panel p-5">
          <div className="flex items-center gap-2"><Search className="h-5 w-5 text-[#00d084]" /><h2 className="text-lg font-semibold text-white">Discover from marketplace</h2></div>
          <p className="mt-1 text-xs text-slate-400">Only approved AGROVERSE listings are promoted. External research belongs in ASK and retains its own citations.</p>
          <form onSubmit={discover} className="mt-4 grid gap-3 sm:grid-cols-[1fr_140px_auto]">
            <input className="input-dark" value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} aria-label="Discovery query" placeholder="rice importer" />
            <input className="input-dark" value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Agriculture category" placeholder="rice" />
            <button className="btn-primary inline-flex items-center justify-center gap-2" type="submit"><Search className="h-4 w-4" /> Discover</button>
          </form>
        </section>

        <section className="panel p-5">
          <div className="flex items-center gap-2"><Plus className="h-5 w-5 text-[#00d084]" /><h2 className="text-lg font-semibold text-white">Add a known prospect</h2></div>
          <form onSubmit={createProspect} className="mt-4 grid gap-3 sm:grid-cols-2">
            <input required className="input-dark" value={companyName} onChange={(e) => setCompanyName(e.target.value)} aria-label="Company name" placeholder="Company name" />
            <input type="email" className="input-dark" value={contactEmail} onChange={(e) => setContactEmail(e.target.value)} aria-label="Contact email" placeholder="Published business email" />
            <input className="input-dark" value={country} onChange={(e) => setCountry(e.target.value)} aria-label="Country" placeholder="Country" />
            <button className="btn-secondary" type="submit">Save prospect</button>
          </form>
        </section>
      </div>

      <section className="panel mt-5 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-lg font-semibold text-white">CRM prospects</h2><p className="text-xs text-slate-400">Observed contacts are not treated as verified or opted in automatically.</p></div><button type="button" className="btn-primary inline-flex items-center gap-2" onClick={() => void createDraft()} disabled={!selectedProspect}><Mail className="h-4 w-4" /> Draft for selected</button></div>
        {prospects.length === 0 ? <EmptyState title="No prospects yet" description="Run a marketplace discovery or add a known buyer or supplier." /> : <div className="mt-4 overflow-x-auto"><table className="w-full min-w-[720px] text-left text-sm"><thead className="text-xs uppercase tracking-wide text-slate-500"><tr><th className="pb-3">Company</th><th className="pb-3">Contact</th><th className="pb-3">Evidence state</th><th className="pb-3">Stage</th></tr></thead><tbody className="divide-y divide-[#25334d]">{prospects.map((prospect) => <tr key={prospect.id} className={selectedProspect === prospect.id ? "bg-[#00d084]/5" : ""}><td className="py-3"><label className="flex items-center gap-3"><input type="radio" name="prospect" checked={selectedProspect === prospect.id} onChange={() => setSelectedProspect(prospect.id)} /><span><span className="block font-medium text-white">{prospect.company_name}</span><span className="text-xs text-slate-500">{prospect.country || "Country not recorded"} · {prospect.category_slug || "Agriculture"}</span></span></label></td><td className="py-3 text-slate-300">{prospect.contact_email || "No published email"}<span className="block text-xs text-slate-500">{prospect.contact_name || "Contact not asserted"}</span></td><td className="py-3"><StatusPill label={prospect.contact_status} /></td><td className="py-3 text-slate-300">{prospect.stage}</td></tr>)}</tbody></table></div>}
      </section>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <section className="panel p-5">
          <div className="flex items-center gap-2"><ClipboardCheck className="h-5 w-5 text-[#00d084]" /><h2 className="text-lg font-semibold text-white">Campaigns</h2></div>
          <form onSubmit={createCampaign} className="mt-4 grid gap-3"><input required className="input-dark" value={campaignName} onChange={(e) => setCampaignName(e.target.value)} aria-label="Campaign name" placeholder="Campaign name" /><input className="input-dark" value={productContext} onChange={(e) => setProductContext(e.target.value)} aria-label="Product context" placeholder="Product context" /><button className="btn-secondary" type="submit">Create draft campaign</button></form>
          <div className="mt-4 space-y-2">{campaigns.map((campaign) => <div key={campaign.id} className="rounded-lg border border-[#25334d] px-3 py-2"><div className="flex justify-between gap-2"><span className="font-medium text-white">{campaign.name}</span><span className="text-xs text-slate-500">{campaign.status}</span></div><p className="mt-1 text-xs text-slate-400">{campaign.product_context || "No product context"}</p></div>)}</div>
        </section>

        <section className="panel p-5">
          <div className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 text-[#00d084]" /><h2 className="text-lg font-semibold text-white">Approval outbox</h2></div>
          <p className="mt-1 text-xs text-slate-400">Review each message before approval. Copying to Gmail creates a Gmail Draft only; it does not send.</p>
          <div className="mt-4 space-y-3">{drafts.length === 0 ? <p className="text-sm text-slate-500">No message drafts yet.</p> : drafts.map((draft) => <div key={draft.id} className="rounded-lg border border-[#25334d] p-3"><div className="flex flex-wrap items-center justify-between gap-2"><div><p className="font-medium text-white">{draft.subject}</p><p className="text-xs text-slate-500">{draft.recipient_email}</p></div><StatusPill label={draft.status} /></div><p className="mt-2 line-clamp-3 whitespace-pre-line text-xs text-slate-300">{draft.body}</p>{draft.status === "pending_approval" && <label className="mt-3 flex items-center gap-2 text-xs text-slate-300"><input type="checkbox" checked={Boolean(reviewedDraft[draft.id])} onChange={(e) => setReviewedDraft((prev) => ({ ...prev, [draft.id]: e.target.checked }))} /> I reviewed this exact message</label>}<div className="mt-3 flex gap-2">{draft.status === "pending_approval" && <button type="button" disabled={!reviewedDraft[draft.id]} onClick={() => void updateDraft(draft.id, "approve")} className="btn-secondary inline-flex items-center gap-2"><CheckCircle2 className="h-4 w-4" /> Approve</button>}{["pending_approval", "approved"].includes(draft.status) && <button type="button" disabled={draft.status === "pending_approval" && !reviewedDraft[draft.id]} onClick={() => void createGmailDraft(draft)} className="btn-secondary inline-flex items-center gap-2"><Mail className="h-4 w-4" /> Create Gmail draft</button>}</div></div>)}</div>
        </section>
      </div>

      <section className="panel mt-5 p-5"><h2 className="text-lg font-semibold text-white">Replies</h2><p className="mt-1 text-xs text-slate-400">Inbound replies are retained for human review; no reply is auto-sent.</p><div className="mt-4 space-y-2">{replies.length === 0 ? <p className="text-sm text-slate-500">No replies recorded.</p> : replies.map((reply) => <div key={reply.id} className="rounded-lg border border-[#25334d] p-3"><div className="flex justify-between gap-2"><span className="font-medium text-white">{reply.subject || "Reply"}</span><span className="text-xs text-slate-500">{new Date(reply.created_at).toLocaleString()}</span></div><p className="mt-2 whitespace-pre-line text-sm text-slate-300">{reply.body}</p>{reply.intent && <span className="mt-2 inline-block text-xs text-[#00d084]">Intent: {reply.intent}</span>}</div>)}</div></section>
    </div>
  );
}
