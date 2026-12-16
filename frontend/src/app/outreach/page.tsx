"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  CheckCircle2,
  ClipboardCheck,
  Download,
  Edit3,
  Inbox,
  Mail,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Users,
  XCircle,
} from "lucide-react";

import { ErrorBanner, EmptyState, LoadingSkeleton } from "@/components/StateFeedback";
import { StatusPill } from "@/components/StatusBadges";
import { PremiumServicesBanner } from "@/components/PremiumServicesBanner";
import { downloadCsvRows, downloadMarkdownReport } from "@/lib/export-utils";
import { GmailConnectModal } from "@/components/outreach/GmailConnectModal";
import {
  LocalInboxModal,
  ProspectVerifyModal,
  type OutreachProspectRow,
} from "@/components/outreach/OutreachModals";
import { AG_CATEGORIES } from "@/lib/constants";
import { apiFetch } from "@/lib/api";
import { askApi } from "@/lib/ask-api";
import type { GmailConnectionStatus } from "@/lib/ask-types";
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

type Prospect = OutreachProspectRow;

type Campaign = {
  id: string;
  name: string;
  product_context: string | null;
  category_slug: string | null;
  status: string;
};

type Draft = {
  id: string;
  content_hash: string;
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
  const [prospectTotal, setProspectTotal] = useState(0);
  const [prospectOffset, setProspectOffset] = useState(0);
  const prospectLimit = 10;

  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [replies, setReplies] = useState<Reply[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [discovering, setDiscovering] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [companyName, setCompanyName] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [country, setCountry] = useState("");
  const [category, setCategory] = useState("");
  const [searchQuery, setSearchQuery] = useState("Coriander");
  const [discoverCountry, setDiscoverCountry] = useState("");
  const [discoverRole, setDiscoverRole] = useState<"" | "buyer" | "supplier">("");
  const [discoverHsCode, setDiscoverHsCode] = useState("");

  const [crmSearch, setCrmSearch] = useState("");
  const [crmCountry, setCrmCountry] = useState("");
  const [crmRole, setCrmRole] = useState("all");

  const [campaignName, setCampaignName] = useState("");
  const [productContext, setProductContext] = useState("1121 basmati rice supply from India");
  const [selectedProspect, setSelectedProspect] = useState("");
  const [reviewedDraft, setReviewedDraft] = useState<Record<string, string>>({});
  const [editingDraftId, setEditingDraftId] = useState<string | null>(null);
  const [editSubject, setEditSubject] = useState("");
  const [editBody, setEditBody] = useState("");

  const [verifyProspect, setVerifyProspect] = useState<Prospect | null>(null);
  const [gmailModalOpen, setGmailModalOpen] = useState(false);
  const [gmailStatus, setGmailStatus] = useState<GmailConnectionStatus | null>(null);
  const [localInboxOpen, setLocalInboxOpen] = useState(false);
  const [localInboxAvailable, setLocalInboxAvailable] = useState(false);

  const load = useCallback(async () => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const qs = new URLSearchParams({
        limit: String(prospectLimit),
        offset: String(prospectOffset),
      });
      if (crmSearch.trim()) qs.set("q", crmSearch.trim());
      if (crmCountry.trim()) qs.set("country", crmCountry.trim());
      if (crmRole && crmRole !== "all") qs.set("role", crmRole);

      const [summary, paged, campaignRows, draftRows, replyRows, gmailState] = await Promise.all([
        apiFetch<Overview>("/outreach/overview"),
        apiFetch<{ items: Prospect[]; total: number }>(`/outreach/prospects/page?${qs.toString()}`),
        apiFetch<Campaign[]>("/outreach/campaigns"),
        apiFetch<Draft[]>("/outreach/drafts"),
        apiFetch<Reply[]>("/outreach/replies"),
        askApi.getGmailStatus().catch(() => null),
      ]);
      setOverview(summary);
      setProspects(paged.items);
      setProspectTotal(paged.total);
      setCampaigns(campaignRows);
      setDrafts(draftRows);
      setReplies(replyRows);
      if (gmailState) setGmailStatus(gmailState);
      if (paged.items[0]) {
        setSelectedProspect((prev) => prev || paged.items[0].id);
      }
      void apiFetch<{ messages: unknown[] }>("/outreach/local-inbox?limit=1")
        .then(() => setLocalInboxAvailable(true))
        .catch(() => setLocalInboxAvailable(false));
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [authLoading, crmCountry, crmRole, crmSearch, isAuthenticated, prospectOffset]);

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
          category_slug: category || null,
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
    if (discovering) return;
    setDiscovering(true);
    setNotice(null);
    setError(null);
    try {
      const found = await apiFetch<Prospect[]>("/outreach/discover", {
        method: "POST",
        body: JSON.stringify({
          q: searchQuery.trim() || null,
          category_slug: category || null,
          country: discoverCountry.trim() || null,
          role: discoverRole || null,
          hs_code: discoverHsCode.trim() || null,
        }),
      });
      setProspectOffset(0);
      setNotice(found.length
        ? `Found ${found.length} approved marketplace prospect${found.length === 1 ? "" : "s"}. Review each profile before drafting.`
        : "No approved marketplace listings matched this search. Try clearing the category filter or run external discovery in ASK.");
      await load();
    } catch (err) {
      setError(err);
    } finally {
      setDiscovering(false);
    }
  };

  const createCampaign = async (event: React.FormEvent) => {
    event.preventDefault();
    try {
      await apiFetch("/outreach/campaigns", {
        method: "POST",
        body: JSON.stringify({ name: campaignName.trim(), product_context: productContext.trim(), category_slug: category || null }),
      });
      setCampaignName("");
      setNotice("Campaign created in draft mode. Every message remains individually approval-gated.");
      await load();
    } catch (err) {
      setError(err);
    }
  };

  const createDraft = async () => {
    if (!selectedProspect || drafting) return;
    setDrafting(true);
    setError(null);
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
    } finally {
      setDrafting(false);
    }
  };

  const updateDraft = async (id: string, action: "approve" | "reject" | "send") => {
    if (action === "send" && !window.confirm("Send this approved message to its single recipient?")) return;
    try {
      await apiFetch(`/outreach/drafts/${id}/${action}`, {
        method: "POST",
        ...(action === "approve" ? { body: JSON.stringify({ approval_confirmed: true,
          content_hash: drafts.find(draft => draft.id === id)?.content_hash }) } : {}),
      });
      setNotice(
        action === "approve"
          ? "Draft approved by you; it is still one-recipient only."
          : action === "reject"
          ? "Draft rejected and retained in audit history."
          : "Approved message delivered through the configured email adapter."
      );
      await load();
    } catch (err) {
      setError(err);
    }
  };

  const saveEditedDraft = async (id: string) => {
    try {
      await apiFetch(`/outreach/drafts/${id}`, {
        method: "PATCH",
        body: JSON.stringify({
          subject: editSubject.trim(),
          body: editBody.trim(),
        }),
      });
      setEditingDraftId(null);
      setNotice("Draft updated and queued for review.");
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
      if (!gmailStatus?.connected) {
        setGmailModalOpen(true);
      }
    }
  };

  const handleExportProspectsCsv = () => {
    downloadCsvRows(
      "agroverse-outreach-prospects.csv",
      ["Company", "Role", "Country", "Category", "HS Code", "Contact Name", "Contact Email", "Contact Status", "Opt-In Verified", "Stage"],
      prospects.map((p) => [
        p.company_name,
        p.role,
        p.country || "",
        p.category_slug || "",
        p.hs_code || "",
        p.contact_name || "",
        p.contact_email || "",
        p.contact_status,
        p.opt_in_verified ? "yes" : "no",
        p.stage,
      ])
    );
    setNotice(`Exported ${prospects.length} outreach prospects to CSV.`);
  };

  const handleExportOutreachMarkdown = () => {
    const prospectLines = prospects
      .map(
        (p) =>
          `- **${p.company_name}** (${p.role}, ${p.country || "N/A"}) · ${p.contact_email || "No email"} · Contact: ${p.contact_status} · Opt-in: ${p.opt_in_verified ? "verified" : "pending"} · Stage: ${p.stage}`
      )
      .join("\n");
    const md = [
      `# AGROVERSE Outreach & CRM Report`,
      ``,
      `Prospects Total: ${overview.prospects} · Verified Contacts: ${overview.verified_contacts} · Pending Approvals: ${overview.pending_approvals} · Sent: ${overview.sent_messages}`,
      ``,
      `## CRM Prospects (${prospects.length} shown)`,
      prospectLines || "- No prospects in current view.",
    ]
      .filter(Boolean)
      .join("\n");
    downloadMarkdownReport("agroverse-outreach-report.md", md);
    setNotice("Downloaded Outreach CRM Markdown report.");
  };

  if (authLoading || loading) {
    return <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6"><LoadingSkeleton rows={8} /></div>;
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16 text-center sm:px-6">
        <Users className="mx-auto h-10 w-10 text-brand" />
        <h1 className="mt-4 text-3xl font-bold text-ink">Sales & Outreach workspace</h1>
        <p className="mt-2 text-sm text-muted">Sign in to research prospects, manage campaigns, and review approval-gated messages.</p>
        <Link href="/auth/login" className="btn-primary mt-6 inline-flex">Sign in</Link>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-brand">AGROVERSE workspace</p>
          <h1 className="mt-2 text-3xl font-bold text-ink">Agriculture Sales & Outreach</h1>
          <p className="mt-2 max-w-3xl text-sm text-muted">Discover page-backed agriculture buyers and suppliers, retain evidence, verify contact signals, and prepare one-to-one outreach without fabricated claims.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setGmailModalOpen(true)}
            className="btn-secondary inline-flex items-center gap-2"
          >
            <Mail className="h-4 w-4 text-brand" />
            {gmailStatus?.connected ? "Gmail Connected" : "Connect Gmail"}
          </button>
          {localInboxAvailable && (
            <button
              type="button"
              onClick={() => setLocalInboxOpen(true)}
              className="btn-secondary inline-flex items-center gap-2"
            >
              <Inbox className="h-4 w-4 text-brand" />
              Local Email Inbox
            </button>
          )}
          <Link href="/ask" className="btn-secondary inline-flex items-center gap-2"><ArrowUpRight className="h-4 w-4" /> Open ASK</Link>
          <button
            type="button"
            disabled={prospects.length === 0}
            onClick={handleExportProspectsCsv}
            className="btn-secondary inline-flex items-center gap-2 disabled:opacity-50"
          >
            <Download className="h-4 w-4" /> Export CSV
          </button>
          <button
            type="button"
            onClick={handleExportOutreachMarkdown}
            className="btn-secondary inline-flex items-center gap-2"
          >
            <Download className="h-4 w-4" /> Report MD
          </button>
          <button type="button" onClick={() => void load()} className="btn-secondary inline-flex items-center gap-2"><RefreshCw className="h-4 w-4" /> Refresh</button>
        </div>
      </div>

      {error ? <div className="mt-5"><ErrorBanner error={error} /></div> : null}
      {notice ? <div className="mt-5 rounded-lg border border-[#00d084]/40 bg-[#00d084]/12 px-4 py-3 text-sm font-medium text-brand">{notice}</div> : null}

      <div className="mt-6 grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          ["Prospects", overview.prospects],
          ["Verified", overview.verified_contacts],
          ["Campaigns", overview.campaigns],
          ["To review", overview.pending_approvals],
          ["Sent", overview.sent_messages],
          ["Replies", overview.unread_replies],
        ].map(([label, value]) => <div key={label} className="panel p-4"><p className="text-xs text-muted">{label}</p><p className="mt-1 text-2xl font-semibold text-ink">{value}</p></div>)}
      </div>

      <div className="mt-6 grid gap-5 lg:grid-cols-[1.1fr_0.9fr]">
        <section className="panel p-5">
          <div className="flex items-center gap-2"><Search className="h-5 w-5 text-brand" /><h2 className="text-lg font-semibold text-ink">Discover from marketplace</h2></div>
          <p className="mt-1 text-xs text-muted">Only approved AGROVERSE listings are promoted. External research belongs in ASK and retains its own citations.</p>
          <form onSubmit={discover} className="mt-4 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            <input className="input-dark" value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} aria-label="Discovery query" placeholder="e.g. Coriander, Basmati, Turmeric" />
            <select className="input-dark" value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Agriculture category">
              <option value="">All categories</option>
              {AG_CATEGORIES.map((cat) => (
                <option key={cat.slug} value={cat.slug}>{cat.name}</option>
              ))}
            </select>
            <input className="input-dark" value={discoverCountry} onChange={(e) => setDiscoverCountry(e.target.value)} aria-label="Discovery country filter" placeholder="Country (e.g. India, AE)" />
            <select className="input-dark" value={discoverRole} onChange={(e) => setDiscoverRole(e.target.value as "" | "buyer" | "supplier")} aria-label="Discovery role filter">
              <option value="">All roles</option>
              <option value="buyer">Buyers</option>
              <option value="supplier">Suppliers</option>
            </select>
            <input className="input-dark font-mono" value={discoverHsCode} onChange={(e) => setDiscoverHsCode(e.target.value)} aria-label="Discovery HS code" placeholder="HS Code (e.g. 100630)" />
            <button className="btn-primary inline-flex items-center justify-center gap-2" type="submit" disabled={discovering}><Search className="h-4 w-4" /> {discovering ? "Searching…" : "Discover"}</button>
          </form>
        </section>

        <section className="panel p-5">
          <div className="flex items-center gap-2"><Plus className="h-5 w-5 text-brand" /><h2 className="text-lg font-semibold text-ink">Add a known prospect</h2></div>
          <form onSubmit={createProspect} className="mt-4 grid gap-3 sm:grid-cols-2">
            <input required className="input-dark" value={companyName} onChange={(e) => setCompanyName(e.target.value)} aria-label="Company name" placeholder="Company name" />
            <input type="email" className="input-dark" value={contactEmail} onChange={(e) => setContactEmail(e.target.value)} aria-label="Contact email" placeholder="Published business email" />
            <input className="input-dark" value={country} onChange={(e) => setCountry(e.target.value)} aria-label="Country" placeholder="Country" />
            <button className="btn-secondary" type="submit">Save prospect</button>
          </form>
        </section>
      </div>

      <section className="panel mt-5 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-ink">CRM prospects ({prospectTotal})</h2>
            <p className="text-xs text-muted">Observed contacts are not treated as verified or opted in automatically.</p>
          </div>
          <button type="button" className="btn-primary inline-flex items-center gap-2" onClick={() => void createDraft()} disabled={!selectedProspect || drafting}><Mail className="h-4 w-4" /> {drafting ? "Drafting…" : "Draft for selected"}</button>
        </div>

        {/* CRM Filters */}
        <div className="mt-4 grid gap-2 sm:grid-cols-3">
          <input
            className="input-dark text-xs"
            aria-label="Filter CRM prospects"
            placeholder="Search company, email, or domain..."
            value={crmSearch}
            onChange={(e) => { setCrmSearch(e.target.value); setProspectOffset(0); }}
          />
          <input
            className="input-dark text-xs"
            aria-label="Filter CRM country"
            placeholder="Filter country (e.g. India, AE)"
            value={crmCountry}
            onChange={(e) => { setCrmCountry(e.target.value); setProspectOffset(0); }}
          />
          <select
            className="input-dark text-xs"
            aria-label="Filter CRM role"
            value={crmRole}
            onChange={(e) => { setCrmRole(e.target.value); setProspectOffset(0); }}
          >
            <option value="all">All roles</option>
            <option value="buyer">Buyers</option>
            <option value="supplier">Suppliers</option>
            <option value="unknown">Unknown</option>
          </select>
        </div>

        {prospects.length === 0 ? <EmptyState title="No prospects match" description="Run a marketplace discovery, import from ASK, or clear CRM filters." /> : (
          <>
            <div className="mt-4 overflow-x-auto"><table className="w-full min-w-[780px] text-left text-sm"><thead className="text-xs uppercase tracking-wide text-muted"><tr><th className="pb-3">Company</th><th className="pb-3">Contact</th><th className="pb-3">Evidence &amp; Opt-In</th><th className="pb-3">Stage</th><th className="pb-3">Actions</th></tr></thead><tbody className="divide-y divide-[#25334d]">{prospects.map((prospect) => <tr key={prospect.id} className={selectedProspect === prospect.id ? "bg-[#00d084]/5" : ""}><td className="py-3"><label className="flex items-center gap-3"><input type="radio" name="prospect" checked={selectedProspect === prospect.id} onChange={() => setSelectedProspect(prospect.id)} /><span><span className="block font-medium text-ink">{prospect.company_name}</span><span className="text-xs text-muted">{prospect.country || "Country not recorded"} · {prospect.role} · {prospect.category_slug || "Agriculture"}</span></span></label></td><td className="py-3 text-muted">{prospect.contact_email || "No published email"}<span className="block text-xs text-muted">{prospect.contact_name || "Contact not asserted"}</span></td><td className="py-3"><div className="flex flex-wrap items-center gap-1.5"><StatusPill label={prospect.contact_status} /><span className={`rounded px-2 py-0.5 text-[11px] font-medium ${prospect.opt_in_verified ? "border border-[#00d084]/40 bg-[#00d084]/12 text-brand" : "border border-line bg-elevated text-muted"}`}>{prospect.opt_in_verified ? "Opt-in verified" : "Opt-in pending"}</span></div></td><td className="py-3 text-muted">{prospect.stage}</td><td className="py-3"><button type="button" onClick={() => setVerifyProspect(prospect)} className="btn-secondary min-h-[40px] sm:min-h-[32px] px-2.5 py-1 text-xs">Verify / Evidence</button></td></tr>)}</tbody></table></div>
            <div className="mt-3 flex items-center justify-between border-t border-line pt-3 text-xs text-muted">
              <span>Showing {prospectOffset + 1}-{Math.min(prospectOffset + prospects.length, prospectTotal)} of {prospectTotal}</span>
              <div className="flex gap-2">
                <button type="button" disabled={prospectOffset === 0} onClick={() => setProspectOffset((o) => Math.max(0, o - prospectLimit))} className="btn-secondary px-2.5 py-1 text-xs disabled:opacity-40">Prev</button>
                <button type="button" disabled={prospectOffset + prospectLimit >= prospectTotal} onClick={() => setProspectOffset((o) => o + prospectLimit)} className="btn-secondary px-2.5 py-1 text-xs disabled:opacity-40">Next</button>
              </div>
            </div>
          </>
        )}
      </section>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <section className="panel p-5">
          <div className="flex items-center gap-2"><ClipboardCheck className="h-5 w-5 text-brand" /><h2 className="text-lg font-semibold text-ink">Campaigns</h2></div>
          <form onSubmit={createCampaign} className="mt-4 grid gap-3"><input required className="input-dark" value={campaignName} onChange={(e) => setCampaignName(e.target.value)} aria-label="Campaign name" placeholder="Campaign name" /><input className="input-dark" value={productContext} onChange={(e) => setProductContext(e.target.value)} aria-label="Product context" placeholder="Product context" /><button className="btn-secondary" type="submit">Create draft campaign</button></form>
          <div className="mt-4 space-y-2">{campaigns.map((campaign) => <div key={campaign.id} className="rounded-lg border border-line px-3 py-2"><div className="flex justify-between gap-2"><span className="font-medium text-ink">{campaign.name}</span><span className="text-xs text-muted">{campaign.status}</span></div><p className="mt-1 text-xs text-muted">{campaign.product_context || "No product context"}</p></div>)}</div>
        </section>

        <section className="panel p-5">
          <div className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 text-brand" /><h2 className="text-lg font-semibold text-ink">Approval outbox</h2></div>
          <p className="mt-1 text-xs text-muted">Edit, approve, reject, copy to Gmail Drafts, or send verified opted-in messages.</p>
          <div className="mt-4 space-y-3">{drafts.length === 0 ? <p className="text-sm text-muted">No message drafts yet.</p> : drafts.map((draft) => {
            const linkedProspect = prospects.find((p) => p.id === draft.prospect_id);
            const canSend = linkedProspect ? (linkedProspect.contact_status === "verified" && linkedProspect.opt_in_verified) : true;
            const isEditing = editingDraftId === draft.id;
            return (
            <div key={draft.id} className="rounded-lg border border-line p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-medium text-ink">{draft.subject}</p>
                  <p className="text-xs text-muted">{draft.recipient_email}{draft.provider_used ? ` · via ${draft.provider_used}` : ""}</p>
                </div>
                <StatusPill label={draft.status} />
              </div>

              {isEditing ? (
                <div className="mt-3 space-y-2">
                  <input
                    className="input-dark text-xs"
                    aria-label="Edit draft subject"
                    value={editSubject}
                    onChange={(e) => setEditSubject(e.target.value)}
                  />
                  <textarea
                    rows={4}
                    className="input-dark text-xs"
                    aria-label="Edit draft body"
                    value={editBody}
                    onChange={(e) => setEditBody(e.target.value)}
                  />
                  <div className="flex gap-2">
                    <button type="button" onClick={() => void saveEditedDraft(draft.id)} className="btn-primary px-3 py-1.5 text-xs">Save Draft</button>
                    <button type="button" onClick={() => setEditingDraftId(null)} className="btn-secondary px-3 py-1.5 text-xs">Cancel</button>
                  </div>
                </div>
              ) : (
                <p className="mt-2 whitespace-pre-line text-xs text-muted">{draft.body}</p>
              )}

              {draft.status === "pending_approval" && (
                <label className="mt-3 flex items-center gap-2 text-xs text-muted">
                  <input type="checkbox" checked={reviewedDraft[draft.id] === draft.content_hash} onChange={(e) => setReviewedDraft((prev) => ({ ...prev, [draft.id]: e.target.checked ? draft.content_hash : "" }))} /> I reviewed this exact message
                </label>
              )}

              <div className="mt-3 flex flex-wrap gap-2">
                {["draft", "pending_approval", "rejected", "failed"].includes(draft.status) && !isEditing && (
                  <button
                    type="button"
                    onClick={() => { setEditingDraftId(draft.id); setEditSubject(draft.subject); setEditBody(draft.body); }}
                    className="btn-secondary inline-flex items-center gap-1.5 text-xs"
                  >
                    <Edit3 className="h-3.5 w-3.5" /> Edit
                  </button>
                )}
                {draft.status === "pending_approval" && (
                  <button type="button" disabled={reviewedDraft[draft.id] !== draft.content_hash} onClick={() => void updateDraft(draft.id, "approve")} className="btn-secondary inline-flex items-center gap-1.5 text-xs">
                    <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                  </button>
                )}
                {["draft", "pending_approval", "approved", "failed"].includes(draft.status) && (
                  <button type="button" onClick={() => void updateDraft(draft.id, "reject")} className="inline-flex min-h-[40px] sm:min-h-[34px] items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-900/50">
                    <XCircle className="h-3.5 w-3.5" /> Reject
                  </button>
                )}
                {draft.status === "approved" && (
                  <button
                    type="button"
                    onClick={() => void updateDraft(draft.id, "send")}
                    title={canSend ? "Deliver approved email" : "Requires verified email and opt-in basis on the prospect"}
                    className="btn-primary inline-flex min-h-[40px] sm:min-h-[34px] items-center gap-1.5 text-xs"
                  >
                    <Send className="h-3.5 w-3.5" /> Send
                  </button>
                )}
                {draft.status === "approved" && (
                  <button type="button" onClick={() => void createGmailDraft(draft)} className="btn-secondary inline-flex min-h-[40px] sm:min-h-[34px] items-center gap-1.5 text-xs">
                    <Mail className="h-3.5 w-3.5" /> {gmailStatus?.connected ? "Create Gmail draft" : "Create Gmail draft (Connect)"}
                  </button>
                )}
              </div>
              {draft.status === "approved" && !canSend && (
                <p className="mt-2 text-[11px] font-medium text-warning">Verify this prospect&apos;s email and opt-in basis in CRM before clicking Send.</p>
              )}
            </div>
            );
          })}</div>
        </section>
      </div>

      <section className="panel mt-5 p-5"><h2 className="text-lg font-semibold text-ink">Replies</h2><p className="mt-1 text-xs text-muted">Inbound replies are retained for human review; no reply is auto-sent.</p><div className="mt-4 space-y-2">{replies.length === 0 ? <p className="text-sm text-muted">No replies recorded.</p> : replies.map((reply) => <div key={reply.id} className="rounded-lg border border-line p-3"><div className="flex justify-between gap-2"><span className="font-medium text-ink">{reply.subject || "Reply"}</span><span className="text-xs text-muted">{new Date(reply.created_at).toLocaleString()}</span></div><p className="mt-2 whitespace-pre-line text-sm text-muted">{reply.body}</p>{reply.intent && <span className="mt-2 inline-block text-xs text-brand">Intent: {reply.intent}</span>}</div>)}</div></section>

      <ProspectVerifyModal
        prospect={verifyProspect}
        onClose={() => setVerifyProspect(null)}
        onUpdated={async () => {
          await load();
        }}
        onNotice={(m) => setNotice(m)}
        onError={(e) => setError(e)}
      />

      <GmailConnectModal
        open={gmailModalOpen}
        onClose={() => setGmailModalOpen(false)}
        onStatusChange={(s) => setGmailStatus(s)}
        onNotice={(m) => setNotice(m)}
        onError={(e) => setError(e)}
      />

      <LocalInboxModal
        open={localInboxOpen}
        onClose={() => setLocalInboxOpen(false)}
        onError={(e) => setError(e)}
      />

      <PremiumServicesBanner context="Marketplace prospect discovery, evidence tracking, human-approved single-recipient outreach drafting, and CSV/Markdown exports are 100% free." />
    </div>
  );
}
