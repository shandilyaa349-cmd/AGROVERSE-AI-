"use client";
import { WorkspaceShareButton } from "@/components/WorkspaceShareButton";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Bookmark, Download, ExternalLink, Save, Trash2 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/components/LocaleProvider";
import { getCountryName } from "@/lib/constants";
import { inferCompanyRoleFromLead, resolveLeadHref } from "@/lib/lead-utils";
import type { PaginatedResponse, SavedLeadOut, ProductOut } from "@/lib/types";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { StatusPill, VerificationBadge } from "@/components/StatusBadges";
import { PremiumServicesBanner } from "@/components/PremiumServicesBanner";
import { downloadCsvRows, downloadMarkdownReport } from "@/lib/export-utils";
import { SupplierComparison } from "@/components/finder/SupplierComparison";
import { DemoBadge } from "@/components/StatusBadges";

type ShortlistTab = "all" | "product" | "supplier" | "buyer" | "rfq";
const LEAD_STATUSES = ["shortlisted", "contacted", "evaluating", "archived"] as const;
function isSupplierSelection(lead: SavedLeadOut) {
  return lead.target_type === "product" || (lead.target_type === "company" &&
    (lead.company_type === "both" || inferCompanyRoleFromLead(lead) === "supplier"));
}

export default function ShortlistPage() {
  const { t } = useI18n();
  const { isAuthenticated, loading: authLoading } = useAuth();
  const [leads, setLeads] = useState<SavedLeadOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [tab, setTab] = useState<ShortlistTab>("all");
  const [statusFilter, setStatusFilter] = useState("");
  const [notesDrafts, setNotesDrafts] = useState<Record<string, string>>({});
  const [savingId, setSavingId] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [comparison, setComparison] = useState<ProductOut[]>([]);
  const [comparisonLeads, setComparisonLeads] = useState<Record<string, string>>({});
  const [comparing, setComparing] = useState(false);

  const loadLeads = useCallback(async () => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const res = await apiFetch<SavedLeadOut[] | PaginatedResponse<SavedLeadOut>>("/leads");
      const list = Array.isArray(res) ? res : res.items || [];
      setLeads(list);
      const drafts: Record<string, string> = {};
      for (const item of list) {
        drafts[item.id] = item.notes || "";
      }
      setNotesDrafts(drafts);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, authLoading]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadLeads();
    });
    return () => {
      active = false;
    };
  }, [loadLeads]);

  const filteredLeads = useMemo(() => {
    return leads.filter((lead) => {
      const leadStatus = lead.status || "shortlisted";
      if (statusFilter && leadStatus !== statusFilter) return false;
      if (tab === "all") return true;
      if (tab === "product") return lead.target_type === "product";
      if (tab === "rfq") return lead.target_type === "rfq";
      if (tab === "supplier") {
        return lead.target_type === "company" && inferCompanyRoleFromLead(lead) !== "buyer";
      }
      if (tab === "buyer") {
        return lead.target_type === "company" && inferCompanyRoleFromLead(lead) === "buyer";
      }
      return true;
    });
  }, [leads, tab, statusFilter]);

  const handlePatchLead = async (
    leadId: string,
    patch: { status?: string; notes?: string }
  ) => {
    setSavingId(leadId);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiFetch<SavedLeadOut>(`/leads/${leadId}`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      });
      setLeads((prev) => prev.map((l) => (l.id === leadId ? { ...l, ...updated } : l)));
      setNotice("Shortlist entry updated.");
    } catch (err) {
      setError(err);
    } finally {
      setSavingId(null);
    }
  };

  const handleDelete = async (leadId: string) => {
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/leads/${leadId}`, { method: "DELETE" });
      setLeads((prev) => prev.filter((l) => l.id !== leadId));
      setSelected(prev => prev.filter(id => id !== leadId));
      setComparison([]);
      setNotice("Removed item from shortlist.");
    } catch (err) {
      setError(err);
    }
  };

  async function compareSelected() {
    setComparing(true);
    setError(null);
    try {
      const records = await Promise.all(selected.map(async id => {
        const lead = leads.find(l => l.id === id);
        if (!lead) return null;
        if (lead.target_type === "product") return apiFetch<ProductOut>("/products/" + lead.target_id);
        const response = await apiFetch<PaginatedResponse<ProductOut>>("/products?company_id=" + encodeURIComponent(lead.target_id) + "&page_size=1");
        return response.items[0] || null;
      }));
      const unique = records.filter((p): p is ProductOut => Boolean(p)).filter((p, i, all) =>
        all.findIndex(item => item.company_id === p.company_id) === i);
      setComparison(unique);
      setComparisonLeads(Object.fromEntries(records.flatMap((product, index) =>
        product ? [[product.id, selected[index]]] : []
      )));
      setNotice(unique.length < selected.length ? "Some selections have no public listing or represent the same supplier." : "Comparison ready.");
    } catch (err) { setError(err); } finally { setComparing(false); }
  }

  const handleExportCsv = () => {
    downloadCsvRows(
      "agroverse-shortlist.csv",
      ["Type", "Title", "Country", "Verification", "Status", "Notes", "Tags", "Link"],
      filteredLeads.map((l) => [
        l.target_type,
        l.target_title || l.notes || l.target_id,
        l.target_country || "",
        l.target_verification_status || "",
        l.status || "shortlisted",
        l.notes || "",
        (l.tags || []).join("; "),
        resolveLeadHref(l),
      ])
    );
    setNotice(`Exported ${filteredLeads.length} shortlisted items to CSV.`);
  };

  const handleExportMarkdown = () => {
    const lines = filteredLeads
      .map(
        (l) =>
          `- **${l.target_title || l.notes || `Saved ${l.target_type}`}** (${l.target_type} · ${l.status || "shortlisted"}${l.target_country ? ` · ${getCountryName(l.target_country)}` : ""}${l.target_verification_status ? ` · ${l.target_verification_status}` : ""})${l.notes ? `\n  - Notes: ${l.notes}` : ""}`
      )
      .join("\n");
    const md = [
      `# AGROVERSE Shortlist Report`,
      ``,
      `Filter: ${tab} · Status: ${statusFilter || "all"} · Items: ${filteredLeads.length}`,
      ``,
      lines || "- No shortlisted items in this view.",
    ].join("\n");
    downloadMarkdownReport("agroverse-shortlist-report.md", md);
    setNotice(`Downloaded Markdown report for ${filteredLeads.length} shortlisted items.`);
  };

  if (authLoading) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <Bookmark className="mx-auto h-10 w-10 text-brand" />
          <h1 className="mt-3 text-2xl font-bold text-ink">{t("Favorites & Shortlist")}</h1>
          <p className="mt-2 text-sm text-muted">
            Sign in to save products, suppliers, buyers, and RFQs into your persistent organization shortlist.
          </p>
          <div className="mt-5 flex justify-center gap-3">
            <Link href="/auth/login?next=/shortlist" className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
              Sign In
            </Link>
            <Link href="/auth/register" className="btn-secondary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
              Join Free
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink sm:text-3xl">
            Favorites &amp; Shortlist
          </h1>
          <p className="mt-1 text-xs text-muted">
            Persistent organization shortlist across products, suppliers, buyers, and buying leads.
          </p>
        </div>
        {filteredLeads.length > 0 && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={handleExportCsv}
              className="btn-amber inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 px-3.5 py-2 text-xs"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Export Shortlist CSV ({filteredLeads.length})
            </button>
            <button
              type="button"
              onClick={handleExportMarkdown}
              className="btn-secondary inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 px-3.5 py-2 text-xs"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Report MD
            </button>
          </div>
        )}
      </div>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/12 px-4 py-2 text-xs font-medium text-brand">
          {notice}
        </div>
      )}
      {error ? (
        <div className="mt-4">
          <ErrorBanner error={error} onRetry={() => void loadLeads()} />
        </div>
      ) : null}

      {/* Tabs & Status Filter */}
      <div className="panel mt-6 flex flex-wrap items-center justify-between gap-3 p-3">
        <div role="tablist" aria-label="Shortlist category" className="flex flex-wrap gap-1.5 text-xs">
          {(
            [
              ["all", "All"],
              ["product", "Products"],
              ["supplier", "Suppliers"],
              ["buyer", "Buyers"],
              ["rfq", "RFQs"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={`min-h-[44px] sm:min-h-[34px] rounded-md px-3 py-1.5 font-semibold transition-colors ${
                tab === key
                  ? "border border-[#00d084]/40 bg-[#00d084]/15 text-brand"
                  : "border border-transparent text-muted hover:bg-elevated hover:text-ink"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <select
          aria-label="Filter by shortlist status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="input-dark max-w-[180px] text-xs"
        >
          <option value="">All Statuses</option>
          {LEAD_STATUSES.map((st) => (
            <option key={st} value={st}>
              {st}
            </option>
          ))}
        </select>
      </div>

      {selected.length > 0 && <div className="finder-actions mt-4">
        <button className="btn-primary" disabled={comparing} onClick={() => void compareSelected()}>
          {comparing ? "Loading comparison…" : "Compare selected (" + selected.length + "/4)"}
        </button>
        <button className="btn-secondary" onClick={() => { setSelected([]); setComparison([]); }}>Clear selection</button>
        <span className="text-sm text-muted">Company selections use their newest visible listing.</span>
      </div>}
      <SupplierComparison products={comparison} onRemove={id => {
        setComparison(prev => prev.filter(p => p.id !== id));
        setSelected(prev => prev.filter(leadId => leadId !== comparisonLeads[id]));
      }}
        onSave={() => setNotice("This listing is already available in the comparison. Save it from Supplier Finder.")} />

      <div className="mt-6 space-y-3">
        {loading ? (
          <LoadingSkeleton rows={3} />
        ) : filteredLeads.length === 0 ? (
          <EmptyState
            title="No shortlisted items in this view"
            description="Use Save on any product, supplier, buyer, or RFQ to track it here with evaluation notes."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                <Link href="/products" className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
                  Browse Products
                </Link>
                <Link href="/rfqs" className="btn-secondary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
                  Browse RFQs
                </Link>
              </div>
            }
          />
        ) : (
          filteredLeads.map((lead) => {
            const href = resolveLeadHref(lead);
            const currentStatus = lead.status || "shortlisted";
            return (
              <article key={lead.id} className="panel p-4 text-xs">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusPill label={lead.target_type} tone="emerald" />
                      <StatusPill label={currentStatus} tone="amber" />
                      <DemoBadge isDemo={Boolean(lead.target_is_demo)} />
                      {lead.target_verification_status && (
                        <VerificationBadge status={lead.target_verification_status} />
                      )}
                      {lead.target_country && (
                        <span className="rounded border border-line bg-canvas px-2 py-0.5 text-[11px] text-muted">
                          {getCountryName(lead.target_country)}
                        </span>
                      )}
                    </div>
                    <h2 className="mt-2 text-sm font-semibold text-ink">
                      <Link href={href} className="inline-flex items-center gap-1.5 hover:text-brand hover:underline">
                        {lead.target_title || lead.notes || `Saved ${lead.target_type}`}
                        <ExternalLink className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      </Link>
                    </h2>
                    {lead.target_subtitle && (
                      <p className="mt-0.5 text-muted">{lead.target_subtitle}</p>
                    )}
                    {lead.tags && lead.tags.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {lead.tags.map((t) => (
                          <span
                            key={t}
                            className="rounded border border-line bg-canvas px-2 py-0.5 text-[11px] text-muted"
                          >
                            {t}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    {isSupplierSelection(lead) && (
                      <label className="inline-flex items-center gap-1">
                        <input type="checkbox" checked={selected.includes(lead.id)} disabled={selected.length >= 4 && !selected.includes(lead.id)}
                          onChange={event => { setSelected(prev => event.target.checked ? [...prev, lead.id] : prev.filter(id => id !== lead.id)); setComparison([]); }} />
                        Compare
                      </label>
                    )}
                    <select
                      aria-label="Shortlist workflow status"
                      value={currentStatus}
                      disabled={savingId === lead.id}
                      onChange={(e) =>
                        void handlePatchLead(lead.id, { status: e.target.value })
                      }
                      className="input-dark max-w-[140px] text-xs"
                    >
                      {LEAD_STATUSES.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      aria-label="Remove from shortlist"
                      onClick={() => void handleDelete(lead.id)}
                      className="inline-flex min-h-[44px] min-w-[44px] sm:min-h-[34px] sm:min-w-[34px] items-center justify-center rounded-md border border-rose-500/40 bg-rose-950/50 p-2 text-rose-200 hover:bg-rose-900/50"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
                  <WorkspaceShareButton kind="shortlist" id={lead.id} title={lead.target_title || "Saved shortlist item"} />
                  {isSupplierSelection(lead) && (
                    <Link className="btn-secondary" href={"/rfqs?" + new URLSearchParams({
                      compose: "1", title: lead.target_type === "product" ? (lead.target_title || "Agricultural sourcing request") : "Agricultural sourcing request",
                      ...(lead.target_category ? { category: lead.target_category } : {}),
                      supplier: lead.target_type === "product"
                        ? (lead.target_subtitle?.split(" • ")[1] || lead.target_title || "")
                        : (lead.target_title || ""),
                      ...(lead.target_type === "product" && lead.target_subtitle?.match(/^HS (\d{4,10})/)
                        ? { hs_code: lead.target_subtitle.match(/^HS (\d{4,10})/)![1] } : {}),
                    }).toString()}>Create RFQ</Link>
                  )}
                  <input
                    type="text"
                    aria-label="Shortlist notes"
                    value={notesDrafts[lead.id] ?? ""}
                    onChange={(e) =>
                      setNotesDrafts((prev) => ({ ...prev, [lead.id]: e.target.value }))
                    }
                    placeholder="Add evaluation notes, target MOQ, or follow-up details..."
                    className="input-dark min-w-[200px] flex-1 text-xs"
                  />
                  <button
                    type="button"
                    disabled={savingId === lead.id}
                    onClick={() =>
                      void handlePatchLead(lead.id, {
                        notes: (notesDrafts[lead.id] || "").trim(),
                      })
                    }
                    className="btn-secondary inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1 px-3 py-1 text-xs"
                  >
                    <Save className="h-3.5 w-3.5" aria-hidden="true" />
                    Save Note
                  </button>
                </div>
              </article>
            );
          })
        )}
      </div>

      <PremiumServicesBanner context="Persistent shortlists across products, suppliers, buyers, and RFQs—including CSV and Markdown exports—are 100% free." />
    </div>
  );
}
