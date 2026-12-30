"use client";

import React, { useEffect, useState } from "react";
import {
  type CompanyCandidate,
  type ComplianceChecklistResult,
  type ProviderStatus,
  type PublicApiCatalogItem,
  discoverCompanies,
  getCompaniesExportUrl,
  getCompanyIntelProviders,
  getComplianceChecklist,
  getIntelStatsOverview,
  getTradeSummary,
  listDemandSignals,
  listStoredCompanies,
  matchSupplyToBuyers,
  refreshDemandSignals,
  runAutonomousAgents,
  saveCompanyToCrm,
  validateContactEmail,
} from "@/lib/company-intelligence";

const STATUS_BADGE: Record<string, string> = {
  available: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
  preview: "bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30",
  verified: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
  estimated: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
  unverified: "bg-slate-500/15 text-slate-700 dark:text-slate-300 border-slate-500/30",
  degraded: "bg-orange-500/15 text-orange-700 dark:text-orange-300 border-orange-500/30",
  unavailable: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30",
};

const QUICK_SEARCHES = [
  { label: "UAE banana importers", q: "banana", country: "AE", product: "banana", role: "importer" },
  { label: "NL onion importers", q: "onion", country: "NL", product: "onion", role: "importer" },
  { label: "UK rice importers", q: "rice", country: "GB", product: "rice", role: "importer" },
  { label: "IN agri exporters", q: "agro exports", country: "IN", product: "rice", role: "exporter" },
  { label: "SA fruit distributors", q: "fruit", country: "SA", product: "fruit", role: "supplier" },
];

export default function CompanyIntelligencePage() {
  const [query, setQuery] = useState("rice");
  const [country, setCountry] = useState("");
  const [product, setProduct] = useState("");
  const [industry, setIndustry] = useState("");
  const [role, setRole] = useState("all");
  const [verificationState, setVerificationState] = useState("all");
  const [hasWebsite, setHasWebsite] = useState(false);
  const [hasEmail, setHasEmail] = useState(false);
  const [hasPhone, setHasPhone] = useState(false);
  const [demandSignals, setDemandSignals] = useState<Array<{ id: string; source_type: string; source_name: string; title: string; deadline: string | null; source_url: string }>>([]);

  const [providers, setProviders] = useState<ProviderStatus[]>([]);
  const [catalog, setCatalog] = useState<PublicApiCatalogItem[]>([]);
  const [results, setResults] = useState<CompanyCandidate[]>([]);
  const [storedTotal, setStoredTotal] = useState(0);
  const [selected, setSelected] = useState<CompanyCandidate | null>(null);
  const [tradePreview, setTradePreview] = useState<{ status: string; rows: number; message: string } | null>(null);
  const [compliance, setCompliance] = useState<ComplianceChecklistResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [emailInput, setEmailInput] = useState("");
  const [emailResult, setEmailResult] = useState<{ status: string; note: string; mx_records: string[] } | null>(null);
  const [agentTrace, setAgentTrace] = useState<Array<{ agent: string; status: string }>>([]);
  const [stats, setStats] = useState<{ total_companies: number; verified_legal: number; with_website: number; with_emails: number; total_evidence: number } | null>(null);
  const [matchProduct, setMatchProduct] = useState("rice");
  const [matchDest, setMatchDest] = useState("GB");
  const [matches, setMatches] = useState<Array<{ company_id: string; company_name: string; country: string | null; match_score: number; tier: string }>>([]);

  useEffect(() => {
    let cancelled = false;
    void Promise.all([
      getCompanyIntelProviders(),
      getIntelStatsOverview().catch(() => null),
    ])
      .then(([data, st]) => {
        if (cancelled) return;
        setProviders(data.providers || []);
        setCatalog(data.discovered_public_apis || []);
        if (st) {
          setStats(st);
          setStoredTotal(st.total_companies);
        }
      })
      .catch((e) => {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : "Sign in to access Company Intelligence providers.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function loadStored() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const data = await listStoredCompanies({
        q: query.trim() || undefined,
        country: country.trim().toUpperCase() || undefined,
        product: product.trim() || undefined,
        industry: industry.trim() || undefined,
        role,
        verification_state: verificationState,
        ...(hasWebsite ? { has_website: true } : {}),
        ...(hasEmail ? { has_email: true } : {}),
        ...(hasPhone ? { has_phone: true } : {}),
        limit: 50,
      });
      setResults(data.items || []);
      setStoredTotal(data.total || 0);
      setNotice(`Loaded ${data.items.length} of ${data.total} persisted record(s) from PostgreSQL.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load stored companies.");
    } finally {
      setBusy(false);
    }
  }

  async function runLiveSearch(override?: { q: string; country: string; product: string; role: string }) {
    const q = (override?.q ?? query).trim();
    const cc = (override?.country ?? country).trim().toUpperCase();
    const prod = (override?.product ?? product).trim();
    const r = override?.role ?? role;
    if (q.length < 2) {
      setError("Enter at least 2 characters to search live providers.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const data = await discoverCompanies({
        query: q,
        country: cc || undefined,
        product: prod || undefined,
        industry: industry.trim() || undefined,
        role_hint: r !== "all" ? r : undefined,
        limit: 12,
        persist: true,
      });
      setResults(data.candidates || []);
      setSelected(data.candidates?.[0] || null);
      setNotice(`Live search returned ${data.candidates.length} deduplicated sourced record(s) and persisted them with evidence.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Live search failed.");
    } finally {
      setBusy(false);
    }
  }

  async function checkTradeAndCompliance() {
    setError("");
    try {
      const [trade, comp] = await Promise.all([
        getTradeSummary("100630", country.trim().toUpperCase() || "IN", "GB", "2023"),
        getComplianceChecklist(country.trim().toUpperCase() || "IN", "GB", "100630"),
      ]);
      setTradePreview({
        status: trade.status,
        rows: trade.trade_rows?.length || 0,
        message: trade.message,
      });
      setCompliance(comp);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to load trade preview.");
    }
  }

  return (
    <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 space-y-6">
      <header className="space-y-2 border-b border-slate-200 dark:border-slate-800 pb-5">
        <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
          AGROVERSE AI · Free-First Intelligence Engine
        </p>
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">Company Intelligence & Trade Discovery</h1>
        <p className="text-sm text-slate-600 dark:text-slate-400 max-w-3xl">
          Search verified public registries (GLEIF, SEC EDGAR, Wikidata, UN Comtrade preview, World Bank) and inspect
          source evidence URLs, license terms, and verification confidence scores. Missing credentials are explicitly
          reported as unavailable — never fabricated.
        </p>
      </header>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-800 dark:text-emerald-200">
          {notice}
        </div>
      )}

      {/* Live PostgreSQL KPI Strip */}
      {stats && (
        <section className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {[
            { label: "Total Companies", value: stats.total_companies },
            { label: "Legal Verified (LEI/CIK)", value: stats.verified_legal },
            { label: "With Website", value: stats.with_website },
            { label: "With Public Email", value: stats.with_emails },
            { label: "Evidence Rows", value: stats.total_evidence },
          ].map((kpi) => (
            <div key={kpi.label} className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-3">
              <div className="text-[11px] uppercase tracking-wide text-slate-500">{kpi.label}</div>
              <div className="text-xl font-bold tabular-nums">{kpi.value}</div>
            </div>
          ))}
        </section>
      )}

      {/* Search & Filter Controls */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-4 sm:p-5 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
          <input
            aria-label="Search query"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Company or commodity..."
            className="lg:col-span-2 rounded-md border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
          <input
            aria-label="Country ISO-2"
            value={country}
            onChange={(e) => setCountry(e.target.value.toUpperCase().slice(0, 2))}
            placeholder="Country (IN, AE, NL, GB, SA)"
            className="rounded-md border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
          <input
            aria-label="Product or commodity"
            value={product}
            onChange={(e) => setProduct(e.target.value)}
            placeholder="Product (rice, onion...)"
            className="rounded-md border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
          <input
            aria-label="Industry"
            value={industry}
            onChange={(e) => setIndustry(e.target.value)}
            placeholder="Industry"
            className="rounded-md border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
          <select
            aria-label="Trade role"
            value={role}
            onChange={(e) => setRole(e.target.value)}
            className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm"
          >
            <option value="all">All roles</option>
            <option value="buyer">Buyer</option>
            <option value="supplier">Supplier</option>
            <option value="importer">Importer</option>
            <option value="exporter">Exporter</option>
            <option value="company">Company</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Verification state"
            value={verificationState}
            onChange={(e) => setVerificationState(e.target.value)}
            className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-1.5 text-xs"
          >
            <option value="all">Any verification state</option>
            <option value="verified">Verified</option>
            <option value="estimated">Estimated / Preview</option>
            <option value="unverified">Unverified</option>
          </select>

          <label className="flex items-center gap-1 text-xs">
            <input type="checkbox" checked={hasWebsite} onChange={(e) => setHasWebsite(e.target.checked)} />
            Website
          </label>
          <label className="flex items-center gap-1 text-xs">
            <input type="checkbox" checked={hasEmail} onChange={(e) => setHasEmail(e.target.checked)} />
            Email
          </label>
          <label className="flex items-center gap-1 text-xs">
            <input type="checkbox" checked={hasPhone} onChange={(e) => setHasPhone(e.target.checked)} />
            Phone
          </label>

          <button
            type="button"
            disabled={busy}
            onClick={() => void runLiveSearch()}
            className="rounded-md bg-emerald-700 hover:bg-emerald-800 text-white px-4 py-1.5 text-sm font-medium disabled:opacity-50"
          >
            {busy ? "Searching..." : "Run Live Search & Persist"}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void loadStored()}
            className="rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 px-4 py-1.5 text-sm font-medium disabled:opacity-50"
          >
            Load Stored ({storedTotal})
          </button>
          <button
            type="button"
            onClick={() => void checkTradeAndCompliance()}
            className="rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 px-3 py-1.5 text-sm"
          >
            UN Comtrade & Compliance
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              setError("");
              void runAutonomousAgents({
                query: query.trim() || "agro exports",
                country: country.trim().toUpperCase() || undefined,
                product: product.trim() || undefined,
                hs_code: "100630",
                limit: 10,
                check_email_mx: true,
              })
                .then((res) => {
                  setResults(res.records.map((r) => r.company));
                  setSelected(res.records[0]?.company || null);
                  setAgentTrace(res.agent_trace);
                  setNotice(`8-agent pipeline completed: ${res.records.length} deduplicated candidate(s).`);
                })
                .catch((e) => setError(e instanceof Error ? e.message : "Agent pipeline failed."))
                .finally(() => setBusy(false));
            }}
            className="rounded-md border border-emerald-600 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/10 px-3 py-1.5 text-sm font-medium disabled:opacity-50"
          >
            Run 8-Agent Pipeline
          </button>
          <a
            href={getCompaniesExportUrl("csv", {
              ...(country ? { country } : {}),
              ...(product ? { product } : {}),
              ...(role !== "all" ? { role } : {}),
            })}
            className="rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 px-3 py-1.5 text-sm"
          >
            Export CSV
          </a>
          <a
            href={getCompaniesExportUrl("xlsx", {
              ...(country ? { country } : {}),
              ...(product ? { product } : {}),
              ...(role !== "all" ? { role } : {}),
            })}
            className="rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 px-3 py-1.5 text-sm"
          >
            Export Excel
          </a>
        </div>

        <div className="flex flex-wrap gap-2 pt-1">
          {QUICK_SEARCHES.map((qs) => (
            <button
              key={qs.label}
              type="button"
              onClick={() => {
                setQuery(qs.q);
                setCountry(qs.country);
                setProduct(qs.product);
                setRole(qs.role);
                void runLiveSearch(qs);
              }}
              className="rounded-full border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1 text-xs hover:border-emerald-500"
            >
              {qs.label}
            </button>
          ))}
        </div>
      </section>

      {/* Results & Evidence Split */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <section className="lg:col-span-2 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden bg-white dark:bg-slate-950">
          <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
            <h2 className="font-semibold text-sm">Sourced Company Records ({results.length})</h2>
            <span className="text-xs text-slate-500">Click a row to inspect evidence</span>
          </div>
          {results.length === 0 ? (
            <p className="p-6 text-sm text-slate-500">
              No records loaded yet. Run a live search or click &ldquo;Load Stored&rdquo; to inspect persisted PostgreSQL records.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 dark:bg-slate-900 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-2.5">Company</th>
                    <th className="px-3 py-2.5">Country</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Confidence</th>
                    <th className="px-3 py-2.5">Identifiers</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {results.map((c, idx) => (
                    <tr
                      key={`${c.lei || c.cik || c.name}-${idx}`}
                      onClick={() => setSelected(c)}
                      className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-900/60"
                    >
                      <td className="px-4 py-2.5 font-medium">{c.name}</td>
                      <td className="px-3 py-2.5">{c.country || "—"}</td>
                      <td className="px-3 py-2.5">
                        <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${STATUS_BADGE[c.verification_state || "unverified"]}`}>
                          {c.verification_state || "unverified"}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 tabular-nums">{c.confidence_score ?? 0}%</td>
                      <td className="px-3 py-2.5 text-xs text-slate-500">
                        {c.lei ? `LEI:${c.lei.slice(0, 8)}… ` : ""}
                        {c.cik ? `CIK:${c.cik} ` : ""}
                        {!c.lei && !c.cik ? c.registration_number || "—" : ""}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Evidence Drawer */}
        <aside className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-4 space-y-4">
          <h2 className="font-semibold text-sm">Evidence & Contact Details</h2>
          {!selected ? (
            <p className="text-xs text-slate-500">Select a company record to view source URLs, license terms, and published contacts.</p>
          ) : (
            <div className="space-y-3 text-sm">
              <div>
                <div className="font-semibold">{selected.name}</div>
                <div className="text-xs text-slate-500">{selected.address || selected.country || "Address unavailable"}</div>
              </div>
              <div className="text-xs space-y-1">
                <div><strong>Website:</strong> {selected.website ? <a className="underline text-emerald-700 dark:text-emerald-400" href={selected.website} target="_blank" rel="noreferrer">{selected.website}</a> : "Unavailable"}</div>
                <div><strong>Public Emails:</strong> {selected.public_emails?.length ? selected.public_emails.join(", ") : "None published"}</div>
                <div><strong>Public Phones:</strong> {selected.public_phones?.length ? selected.public_phones.join(", ") : "None published"}</div>
              </div>
              {"id" in selected && typeof (selected as { id?: string }).id === "string" && (
                <button
                  type="button"
                  onClick={() => {
                    const id = String((selected as { id?: string }).id);
                    setError("");
                    void saveCompanyToCrm(id)
                      .then((res) => setNotice(`Saved "${res.company_name}" to CRM (${res.lifecycle_stage}). No email sent.`))
                      .catch((e) => setError(e instanceof Error ? e.message : "Failed to save to CRM."));
                  }}
                  className="w-full rounded-md bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 px-3 py-1.5 text-xs font-medium"
                >
                  Save to CRM Draft (No Auto-Send)
                </button>
              )}
              <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-slate-800">
                <div className="text-xs font-semibold uppercase text-slate-500">Source Evidence ({selected.evidence?.length || 0})</div>
                {(selected.evidence || []).map((ev, i) => (
                  <div key={i} className="rounded-md bg-slate-50 dark:bg-slate-900 p-2.5 text-xs space-y-1">
                    <div className="font-medium">{ev.source_name}</div>
                    <div className="text-slate-500">{ev.snippet}</div>
                    <a href={ev.url} target="_blank" rel="noreferrer" className="text-emerald-700 dark:text-emerald-400 underline break-all">
                      {ev.url}
                    </a>
                    <div className="text-[11px] text-slate-400">{ev.license_note}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </aside>
      </div>

      {/* Email MX Validator & Agent Trace */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-4 space-y-2">
          <h2 className="font-semibold text-sm">Email Syntax & DNS/MX Validator</h2>
          <div className="flex gap-2">
            <input
              aria-label="Email to validate"
              value={emailInput}
              onChange={(e) => setEmailInput(e.target.value)}
              placeholder="trade@company.com"
              className="flex-1 rounded-md border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 text-sm"
            />
            <button
              type="button"
              onClick={() => {
                setError("");
                void validateContactEmail(emailInput.trim())
                  .then((r) => setEmailResult(r))
                  .catch((e) => setError(e instanceof Error ? e.message : "Email validation failed."));
              }}
              className="rounded-md border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-sm hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              Validate MX
            </button>
          </div>
          {emailResult && (
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Status: <strong>{emailResult.status}</strong> · MX: {emailResult.mx_records.join(", ") || "none"} — {emailResult.note}
            </p>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-4 space-y-2">
          <h2 className="font-semibold text-sm">Autonomous Agent Telemetry</h2>
          {agentTrace.length === 0 ? (
            <p className="text-xs text-slate-500">Click &ldquo;Run 8-Agent Pipeline&rdquo; to inspect step-by-step agent execution.</p>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {agentTrace.map((t) => (
                <span key={t.agent} className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs">
                  {t.agent}: {t.status}
                </span>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Trade & Compliance Summary */}
      {(tradePreview || compliance) && (
        <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-4 space-y-3">
          <h2 className="font-semibold text-sm">UN Comtrade Preview & Export Compliance</h2>
          {tradePreview && (
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Status: <strong>{tradePreview.status}</strong> · Rows: <strong>{tradePreview.rows}</strong> · {tradePreview.message}
            </p>
          )}
          {compliance && (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
              {compliance.items.map((item) => (
                <div key={item.id} className="rounded-md border border-slate-200 dark:border-slate-800 p-2.5 text-xs">
                  <div className="font-medium">{item.title}</div>
                  <div className="text-slate-500">{item.authority} · {item.status}</div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Farmer-to-Buyer Matcher */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold text-sm">Farmer-to-Buyer Explainable Matcher</h2>
          <div className="flex gap-2">
            <input
              aria-label="Offer product"
              value={matchProduct}
              onChange={(e) => setMatchProduct(e.target.value)}
              placeholder="Product (rice, onion...)"
              className="rounded-md border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1 text-xs"
            />
            <input
              aria-label="Target destination"
              value={matchDest}
              onChange={(e) => setMatchDest(e.target.value.toUpperCase().slice(0, 2))}
              placeholder="Dest ISO-2"
              className="w-24 rounded-md border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1 text-xs"
            />
            <button
              type="button"
              onClick={() => {
                setError("");
                void matchSupplyToBuyers({ product: matchProduct.trim(), destination_country: matchDest.trim(), limit: 8 })
                  .then((r) => setMatches(r.matches || []))
                  .catch((e) => setError(e instanceof Error ? e.message : "Matching failed."));
              }}
              className="rounded-md bg-emerald-700 text-white px-3 py-1 text-xs font-medium hover:bg-emerald-800"
            >
              Find Buyer Matches
            </button>
          </div>
        </div>
        {matches.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2">
            {matches.map((m) => (
              <div key={m.company_id} className="rounded-md border border-slate-200 dark:border-slate-800 p-2.5 text-xs space-y-0.5">
                <div className="font-medium truncate">{m.company_name}</div>
                <div className="text-slate-500">{m.country || "—"} · Score: <strong>{m.match_score}</strong> ({m.tier})</div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Live Buyer Demand Signals */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-semibold text-sm">Live Buyer Demand Signals ({demandSignals.length})</h2>
            <p className="text-[11px] text-slate-500">Real active RFQs and public procurement notices — strictly separated from general trade statistics.</p>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => {
                setError("");
                void listDemandSignals()
                  .then((r) => setDemandSignals(r.signals || []))
                  .catch((e) => setError(e instanceof Error ? e.message : "Failed to load demand signals."));
              }}
              className="rounded-md border border-slate-300 dark:border-slate-700 px-3 py-1 text-xs"
            >
              Load Demand
            </button>
            <button
              type="button"
              onClick={() => {
                setError("");
                void refreshDemandSignals()
                  .then((r) => {
                    setNotice(`Demand refreshed (+${r.added} new, total ${r.total_demand_signals}, UNGM=${r.ungm_status}).`);
                    return listDemandSignals();
                  })
                  .then((r) => setDemandSignals(r.signals || []))
                  .catch((e) => setError(e instanceof Error ? e.message : "Failed to refresh demand signals."));
              }}
              className="rounded-md bg-emerald-700 text-white px-3 py-1 text-xs font-medium"
            >
              Refresh Demand
            </button>
          </div>
        </div>
        {demandSignals.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {demandSignals.map((sig) => (
              <div key={sig.id} className="rounded-md border border-slate-200 dark:border-slate-800 p-2.5 text-xs space-y-0.5">
                <div className="font-medium">{sig.title}</div>
                <div className="text-slate-500">{sig.source_name} · {sig.source_type}{sig.deadline ? ` · Due ${sig.deadline}` : ""}</div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Provider Matrix */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold text-sm">External Provider Readiness ({providers.length})</h2>
          <span className="text-xs text-slate-500">Catalog APIs: {catalog.length}</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {providers.map((p) => (
            <div key={p.provider_id} className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 text-xs space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold">{p.name}</span>
                <span className={`rounded-full border px-2 py-0.5 ${STATUS_BADGE[p.status] || STATUS_BADGE.unavailable}`}>
                  {p.status}
                </span>
              </div>
              <div className="text-slate-500">{p.reason}</div>
              <div className="text-[11px] text-slate-400">{p.keyless ? "Keyless" : "Credential-gated"} · {p.license_note}</div>
            </div>
          ))}
        </div>
      </section>
    </main>
  );
}
