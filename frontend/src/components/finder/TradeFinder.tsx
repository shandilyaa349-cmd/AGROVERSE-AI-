"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Search, SlidersHorizontal, Sparkles } from "lucide-react";
import { apiFetch, buildQueryString } from "@/lib/api";
import { trackEvent } from "@/lib/analytics";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/components/LocaleProvider";
import { commodityName } from "@/lib/i18n";
import { usePublicData, useSessionData } from "@/lib/use-public-data";
import { AG_CATEGORIES, COMMON_COUNTRIES } from "@/lib/constants";
import { saveHomeAskDraft } from "@/lib/ask-draft";
import type { CompanyPublicOut, PaginatedResponse, ProductOut, PublicRFQOut, SavedLeadOut } from "@/lib/types";
import { DemoBadge, VerificationBadge } from "@/components/StatusBadges";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { SupplierComparison } from "./SupplierComparison";
import { CommodityImage } from "@/components/CommodityImage";
import { safeExternalUrl } from "@/components/CompanyCard";
import { PublicSourcingResearch } from "./PublicSourcingResearch";

type Filters = { q: string; category: string; country: string; hs: string; quantity: string; unit: string; verification: string; price: string; view: string; demo: string; specification: string };
const defaults: Filters = { q: "", category: "", country: "", hs: "", quantity: "", unit: "mt", verification: "", price: "", view: "profiles", demo: "", specification: "" };
const suggestions = ["Basmati rice", "Turmeric", "Wheat", "HS 100630"];
const recentKey = "agroverse:finder-recent";
function readFilters(params: URLSearchParams): Filters {
  return Object.fromEntries(Object.entries(defaults).map(([key, value]) => [key, params.get(key) || value])) as Filters;
}
function queryFor(f: Filters, page: number): string {
  return buildQueryString({ ...f, page: page > 1 ? page : undefined }).replace(/^\?$/, "");
}
function priceText(p: ProductOut): string {
  if (p.price_min_usd == null && p.price_max_usd == null) return "Not listed";
  return "USD " + (p.price_min_usd ?? p.price_max_usd) +
    (p.price_min_usd != null && p.price_max_usd != null ? " – " + p.price_max_usd : "") + " / " + p.unit;
}
function checkedDate(value?: string | null) {
  return value && !Number.isNaN(Date.parse(value)) ? new Date(value).toLocaleDateString() : null;
}
function getCountryName(value?: string | null) {
  if (!value) return "Not provided";
  return COMMON_COUNTRIES.find(c => c.code === value.toUpperCase() || c.name.toLowerCase() === value.toLowerCase())?.name || value;
}

export function TradeFinder({ kind }: { kind: "buyer" | "supplier" }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const search = params.toString();
  const applied = readFilters(new URLSearchParams(search));
  const page = Math.max(1, Number(params.get("page")) || 1);
  const [draft, setDraft] = useState<Filters>(applied);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [recent, setRecent] = useState<string[]>([]);
  const [compare, setCompare] = useState<ProductOut[]>([]);
  const [notice, setNotice] = useState("");
  const { isAuthenticated, user, org } = useAuth();
  const leads = useSessionData<SavedLeadOut[]>(isAuthenticated ? "/leads" : null);
  const opportunities = kind === "buyer" && applied.view === "rfqs";
  const countryName = COMMON_COUNTRIES.find(c => c.code === applied.country)?.name;
  const directoryQuery = buildQueryString({
    q: applied.q || undefined, category: applied.category || undefined,
    country_code: applied.country || undefined, country_name: countryName,
    hs_code: applied.hs || undefined, verification_status: applied.verification || undefined,
    company_type: "buyer", include_demo: applied.demo === "true", page, page_size: 12,
  });
  const productQuery = buildQueryString({
    q: applied.q || undefined, category: applied.category || undefined,
    origin_country: applied.country || undefined, origin_country_name: countryName,
    hs_code: applied.hs || undefined, verification_status: applied.verification || undefined,
    max_moq: applied.quantity || undefined, unit: applied.quantity ? applied.unit : undefined,
    has_price: applied.price || undefined, specification: applied.specification || undefined,
    sort: "relevance", include_demo: applied.demo === "true", page, page_size: 12,
  });
  const rfqQuery = buildQueryString({
    q: applied.q || undefined, category: applied.category || undefined,
    buyer_country: applied.country || undefined, buyer_country_name: countryName,
    hs_code: applied.hs || undefined, verification_status: applied.verification || undefined,
    min_quantity: applied.quantity || undefined, unit: applied.quantity ? applied.unit : undefined,
    has_price: applied.price || undefined, include_demo: applied.demo === "true", page, page_size: 12,
  });
  const companies = usePublicData<PaginatedResponse<CompanyPublicOut>>(kind === "buyer" && !opportunities ? "/companies" + directoryQuery : null);
  const products = usePublicData<PaginatedResponse<ProductOut>>(kind === "supplier" ? "/products" + productQuery : null);
  const rfqs = usePublicData<PaginatedResponse<PublicRFQOut>>(opportunities ? "/rfqs/public" + rfqQuery : null);
  const result = kind === "supplier" ? products : opportunities ? rfqs : companies;
  const total = result.data?.total ?? 0;

  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      setDraft(readFilters(new URLSearchParams(search)));
      try { setRecent(JSON.parse(sessionStorage.getItem(recentKey + ":" + kind) || "[]") as string[]); } catch { /* storage unavailable */ }
    });
    return () => { active = false; };
  }, [search, kind]);

  function navigate(next: Filters, nextPage = 1) {
    const enteredHs = next.q.trim().match(/^(?:HS\s*)?(\d{4,10})$/i);
    if (enteredHs) next = { ...next, q: "", hs: enteredHs[1] };
    if (next.hs && !/^\d{4,10}$/.test(next.hs)) { setNotice("Enter a 4–10 digit HS code."); return; }
    if (next.quantity && (!Number.isFinite(Number(next.quantity)) || Number(next.quantity) <= 0)) {
      setNotice("Enter a quantity greater than zero."); return;
    }
    setNotice("");
    if (next.q.trim()) {
      const updated = [next.q.trim(), ...recent.filter(q => q !== next.q.trim())].slice(0, 6);
      setRecent(updated);
      try { sessionStorage.setItem(recentKey + ":" + kind, JSON.stringify(updated)); } catch { /* storage unavailable */ }
    }
    router.push((kind === "buyer" ? "/buyers" : "/suppliers") + queryFor(next, nextPage), { scroll: false });
  }
  function change(key: keyof Filters, value: string) { setDraft(prev => ({ ...prev, [key]: value })); }
  async function save(type: "company" | "product", id: string, name: string) {
    if (!isAuthenticated) {
      router.push("/auth/login?next=" + encodeURIComponent((kind === "buyer" ? "/buyers" : "/suppliers") + (search ? "?" + search : "")));
      return;
    }
    if (leads.data?.some(l => l.target_type === type && l.target_id === id)) { setNotice("Already saved to your shortlist."); return; }
    try {
      await apiFetch("/leads", { method: "POST", body: JSON.stringify({
        target_type: type, target_id: id, notes: "", tags: [],
      }) });
      void trackEvent({ event_name: "shortlist_saved" });
      leads.retry();
      setNotice(name + " saved to your shortlist.");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Could not save this record."); }
  }
  function toggleCompare(p: ProductOut) {
    if (compare.some(item => item.id === p.id)) { setCompare(compare.filter(item => item.id !== p.id)); return; }
    if (compare.some(item => item.company_id === p.company_id)) { setNotice("This supplier is already represented in the comparison."); return; }
    if (compare.length >= 4) { setNotice("Compare up to four suppliers. Remove one to add another."); return; }
    setCompare([...compare, p]); setNotice("");
  }
  function ask() {
    if (!draft.q.trim()) { setNotice("Enter a research question first."); return; }
    saveHomeAskDraft(draft.q.trim());
    router.push("/ask");
  }
  const isProfile = kind === "buyer" && !opportunities;
  const filterReason = (values: string[]) => values.filter(Boolean).join(" · ");
  return <div className="finder-page">
    <header className="finder-header">
      <div><p className="finder-kicker">Sourcing desk</p><h1>{kind === "buyer" ? t("Buyer Finder") : t("Supplier Finder")}</h1>
        <p>{kind === "buyer" ? "Explore buyer profiles and public purchasing requirements." : "Find agricultural listings, compare specifications and prepare a quotation request."}</p></div>
      <Link href="/shortlist" className="btn-secondary">Open shortlist</Link>
    </header>
    {kind === "buyer" && <nav className="finder-tabs" aria-label="Buyer finder views">
      <button aria-current={!opportunities ? "page" : undefined} onClick={() => navigate({ ...draft, view: "profiles", quantity: "", price: "" })}>Buyer profiles</button>
      <button aria-current={opportunities ? "page" : undefined} onClick={() => navigate({ ...draft, view: "rfqs" })}>Public requirements</button>
    </nav>}
    <form className="finder-search-panel" onSubmit={e => { e.preventDefault(); navigate(draft); }}>
      <label htmlFor="finder-query">Search {kind === "buyer" ? "buyers" : "suppliers"}</label>
      <div className="finder-search-row"><div className="finder-search-input"><Search size={19} aria-hidden="true" />
        <input id="finder-query" type="search" maxLength={160} placeholder="Commodity, company or keyword" value={draft.q} onChange={e => change("q", e.target.value)} /></div>
        <button className="btn-primary" type="submit">{t("Search")}</button>
        <button className="btn-secondary" type="button" onClick={ask}><Sparkles size={16} /> Ask AI</button>
      </div>
      <div className="finder-suggestions"><span>Suggestions</span>{suggestions.map(s =>
        <button type="button" key={s} onClick={() => navigate({ ...draft, q: s.startsWith("HS ") ? "" : s, hs: s.startsWith("HS ") ? s.slice(3) : "" })}>
          {commodityName(s === "Basmati rice" ? "basmati" : s.toLowerCase(), locale) || s}
        </button>)}</div>
      {recent.length > 0 && <div className="finder-suggestions"><span>Recent</span>{recent.map(s =>
        <button type="button" key={s} onClick={() => navigate({ ...draft, q: s })}>{s}</button>)}</div>}
      <button type="button" className="finder-filter-toggle" aria-expanded={filtersOpen} aria-controls="finder-filters" onClick={() => setFiltersOpen(!filtersOpen)}>
        <SlidersHorizontal size={16} /> Advanced filters
      </button>
      <div id="finder-filters" className={"finder-filters " + (filtersOpen ? "is-open" : "")}>
        <label>Commodity category<select aria-label="Commodity category" value={draft.category} onChange={e => change("category", e.target.value)}>
          <option value="">All categories</option>{AG_CATEGORIES.map(c => <option key={c.slug} value={c.slug}>{c.name}</option>)}</select></label>
        <label>Country<select aria-label="Country" value={draft.country} onChange={e => change("country", e.target.value)}>
          <option value="">All countries</option>{COMMON_COUNTRIES.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}</select></label>
        <label>HS code<input inputMode="numeric" value={draft.hs} maxLength={10} onChange={e => change("hs", e.target.value)} placeholder="e.g. 100630" /></label>
        {kind === "supplier" && <label>Specification<input value={draft.specification} maxLength={120}
          onChange={e => change("specification", e.target.value)} placeholder="Grade, packaging or certification" /></label>}
        <label>Verification<select aria-label="Verification" value={draft.verification} onChange={e => change("verification", e.target.value)}>
          <option value="">Any status</option>{["verified", "pending", "unverified", "rejected"].map(s => <option key={s} value={s}>{s}</option>)}</select></label>
        <label>{kind === "supplier" ? "Maximum MOQ" : "Minimum requirement quantity"}<input type="number" min="0.001" step="any" disabled={isProfile}
          value={draft.quantity} onChange={e => change("quantity", e.target.value)} placeholder={isProfile ? "Public requirements only" : "Quantity"} /></label>
        <label>Unit<select aria-label="Unit" value={draft.unit} disabled={isProfile} onChange={e => change("unit", e.target.value)}>
          {["mt", "kg", "quintal", "fcl", "bag_50kg"].map(u => <option key={u} value={u}>{u}</option>)}</select></label>
        <label>Price information<select aria-label="Price information" value={draft.price} disabled={isProfile} onChange={e => change("price", e.target.value)}>
          <option value="">Any</option><option value="true">Price listed</option><option value="false">No price listed</option></select></label>
        <label className="finder-demo-option"><input type="checkbox" checked={draft.demo === "true"}
          onChange={e => change("demo", e.target.checked ? "true" : "")} /> Include demo records</label>
        {isProfile && <p>Quantity and target price are available in Public requirements.</p>}
        <div className="finder-actions"><button type="submit" className="btn-primary">Apply filters</button>
          <button type="button" className="btn-secondary" onClick={() => { setDraft({ ...defaults, view: applied.view }); navigate({ ...defaults, view: applied.view }); }}>Reset</button></div>
      </div>
    </form>
      {isAuthenticated && user && org && <PublicSourcingResearch key={user.id + ":" + org.id + ":" + kind + ":" + opportunities}
        kind={kind} storageKey={user.id + ":" + org.id + ":" + kind + (opportunities ? ":requirements" : "")}
        initialCommodity={draft.q} initialCountry={draft.country} requirementsOnly={opportunities} />}
    {notice && <p role="status" className="finder-notice">{notice} <Link href="/shortlist">View shortlist</Link></p>}
    <section aria-label="Search results">
      <div className="finder-section-heading"><div><h2>{kind === "supplier" ? "Supplier listings" : opportunities ? "Public buying requirements" : "Buyer organizations"}</h2>
        <p>{result.loading ? "Searching…" : total + " results"}{!result.loading && applied.hs && isProfile ? " · HS matched by category; exact classification unconfirmed" : ""}</p></div>
        {kind === "supplier" && compare.length > 0 && <span>{compare.length}/4 selected</span>}</div>
      {result.loading ? <LoadingSkeleton rows={3} /> : result.error ? <ErrorBanner error={result.error} onRetry={result.retry} /> :
        !total ? <EmptyState title="No matching records" description="Try a broader commodity or country, or clear the filters." /> :
        <div className="finder-grid">
          {isProfile && companies.data?.items.map(c => <article className="finder-card" key={c.id}>
            <div className="finder-card-top"><h3><Link href={"/companies/" + c.id}>{c.display_name}</Link></h3><DemoBadge isDemo={c.is_demo} /></div>
            <p>{getCountryName(c.country)} · Buyer profile</p><VerificationBadge status={c.verification_status} scope="Company" />
            <dl><dt>Declared commodity interests</dt><dd>{c.primary_categories.map(x => x.replaceAll("_", " ")).join(", ") || "Not provided"}</dd>
              <dt>Why it matches</dt><dd>{filterReason([applied.country ? "Country matches" : "", applied.category ? "Category matches" : "", applied.hs ? "HS category matches" : "", applied.q ? "Search matches profile or declared category" : ""]) || "Listed as a buyer"}</dd>
              <dt>Evidence</dt><dd><Link href={"/companies/" + c.id}>Company profile</Link>
                {safeExternalUrl(c.website) && <> · <a href={safeExternalUrl(c.website)!} target="_blank" rel="noopener noreferrer">Declared website</a></>}
                {" · "}{checkedDate(c.verification_checked_at) ? "Verification checked " + checkedDate(c.verification_checked_at) : "No verified check date"}</dd></dl>
            <p className="finder-caveat">Profile interests do not confirm an active buying requirement.</p>
            <div className="finder-actions"><button className="btn-primary" onClick={() => void save("company", c.id, c.display_name)}>Save buyer</button>
              <Link className="btn-secondary" href={"/companies/" + c.id + "?draft=1#inquiry"}>Draft inquiry</Link></div>
          </article>)}
          {kind === "supplier" && products.data?.items.map(p => <article className="finder-card" key={p.id}>
            <div className="finder-commodity-image"><CommodityImage title={p.title} hsCode={p.hs_code} categorySlug={p.category_slug} /></div>
            <div className="finder-card-top"><h3><Link href={"/products/" + p.id}>{p.title}</Link></h3><DemoBadge isDemo={p.is_demo} /></div>
            <p><Link href={"/companies/" + p.company_id}>{p.company_name || p.supplier_name || "Supplier profile"}</Link></p>
            <VerificationBadge status={p.company_verification_status || p.supplier_verification_status || "unverified"} scope="Company" />
            <dl><dt>Origin · HS</dt><dd>{getCountryName(p.origin_country)} · {p.hs_code}</dd>
              <dt>MOQ · indicative price</dt><dd>{p.moq} {p.unit} · {priceText(p)}</dd>
              <dt>Grade / specifications</dt><dd>{p.variety_grade || p.description || "Not provided"}</dd>
              <dt>Why it matches</dt><dd>{filterReason([applied.hs ? "HS prefix matches" : "", applied.country ? "Origin matches" : "", applied.category ? "Category matches" : "", applied.quantity ? "MOQ fits selected unit and quantity" : "", applied.specification ? "Specification text matches" : "", applied.q ? "Search matches listing or supplier" : ""]) || "Agricultural listing"}</dd></dl>
            <p className="finder-caveat">Price, specifications and availability are supplier-declared.</p>
            <div className="finder-actions"><button className="btn-secondary" onClick={() => toggleCompare(p)}>{compare.some(x => x.id === p.id) ? "Remove comparison" : "Compare supplier"}</button>
              <button className="btn-secondary" onClick={() => void save("product", p.id, p.title)}>Save listing</button>
              <Link className="btn-primary" href={"/products/" + p.id + "?draft=1#product-inquiry"}>Request quotation</Link></div>
          </article>)}
          {opportunities && rfqs.data?.items.map(r => <article className="finder-card" key={r.id}>
            <div className="finder-card-top"><h3><Link href={"/rfqs/" + r.id + "?public=1"}>{r.title}</Link></h3><DemoBadge isDemo={r.is_demo} /></div>
            <p>{r.category_slug.replaceAll("_", " ")} · HS {r.hs_code || "Not provided"}</p>
            <VerificationBadge status={r.buyer_verification_status || "unverified"} scope="Company" />
            <dl><dt>Quantity</dt><dd>{r.quantity} {r.unit}</dd><dt>Destination</dt><dd>{getCountryName(r.destination_country)}</dd>
              <dt>Target price</dt><dd>{r.target_price_usd != null ? "USD " + r.target_price_usd : "Not provided"}</dd>
              <dt>Source</dt><dd><Link href={"/rfqs/" + r.id + "?public=1"}>Public requirement</Link> · {checkedDate(r.created_at) || "Date unavailable"}</dd></dl>
            <p className="finder-caveat">Buyer identity is private in public requirements.</p>
          </article>)}
        </div>}
      {!result.loading && total > 12 && <nav className="finder-pagination" aria-label="Search results pages">
        <button className="btn-secondary" disabled={page <= 1} onClick={() => navigate(applied, page - 1)}>Previous</button>
        <span>Page {page} of {Math.ceil(total / 12)}</span>
        <button className="btn-secondary" disabled={page * 12 >= total} onClick={() => navigate(applied, page + 1)}>Next</button>
      </nav>}
    </section>
    {kind === "supplier" && <SupplierComparison products={compare} onRemove={id => setCompare(compare.filter(p => p.id !== id))}
      onSave={p => void save("product", p.id, p.title)} />}
  </div>;
}
