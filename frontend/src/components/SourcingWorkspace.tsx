"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Bookmark, Search, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AG_CATEGORIES } from "@/lib/constants";
import { countryCodes } from "@/lib/country-codes";
import { countryName } from "@/lib/i18n";
import { saveHomeAskDraft } from "@/lib/ask-draft";
import { askApi } from "@/lib/ask-api";
import type { AskConversation } from "@/lib/ask-types";
import type { ProductOut } from "@/lib/types";
import { defaultWeights, sourcingKinds, sourcingLabels, type Criteria, type Recommendation,
  type RecommendationPage, type SavedSearch, type SourcingKind } from "@/lib/sourcing";
import { SupplierComparison } from "@/components/finder/SupplierComparison";

const body = (value: unknown) => JSON.stringify(value);
const message = (error: unknown) => error instanceof Error ? error.message : "The request could not be completed.";
const date = (value?: string | null) => value && !Number.isNaN(Date.parse(value)) ? new Date(value).toLocaleDateString() : "Unknown";
const targetType = (kind: SourcingKind) => kind === "products" ? "product" : kind === "rfqs" ? "rfq" : "company";

export function SourcingWorkspace() {
  const { user, org } = useAuth();
  return user && org ? <Workspace key={org.id + ":" + user.id} /> : null;
}

function Workspace() {
  const router = useRouter();
  const [form, setForm] = useState<Criteria>({ unit: "mt", prefer_verified: true });
  const [criteria, setCriteria] = useState<Criteria | null>(null);
  const [kind, setKind] = useState<SourcingKind | "all">("all");
  const [pages, setPages] = useState<Partial<Record<SourcingKind, RecommendationPage>>>({});
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [source, setSource] = useState("defaults");
  const [feedbackEnabled, setFeedbackEnabled] = useState(true);
  const [searches, setSearches] = useState<SavedSearch[]>([]);
  const [searchName, setSearchName] = useState("");
  const [searchKind, setSearchKind] = useState<SourcingKind>("suppliers");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [comparison, setComparison] = useState<ProductOut[]>([]);
  const [comparing, setComparing] = useState(false);
  const [topics, setTopics] = useState<Array<{ title: string; prompt: string }>>([]);
  const [recentResearch, setRecentResearch] = useState<AskConversation[]>([]);
  const [question, setQuestion] = useState("");
  const [proposal, setProposal] = useState<{ criteria: Criteria; kind: SourcingKind; missing: string[] } | null>(null);
  const [newIds, setNewIds] = useState<string[]>([]);
  const [newSearchId, setNewSearchId] = useState("");

  const loadSearches = useCallback(async () => {
    const result = await apiFetch<{ items: SavedSearch[] }>("/sourcing/searches");
    setSearches(result.items);
  }, []);
  useEffect(() => {
    let active = true;
    void askApi.listConversations("", 5).then(rows => { if (active) setRecentResearch(rows); }).catch(() => {});
    void Promise.all([
      apiFetch<{ criteria: Criteria; feedback_enabled: boolean; source: string }>("/sourcing/preferences"),
      apiFetch<{ items: SavedSearch[] }>("/sourcing/searches"),
      apiFetch<{ items: Array<{ title: string; prompt: string }> }>("/sourcing/topics"),
    ]).then(([prefs, saved, prompts]) => {
      if (!active) return;
      setForm({ unit: "mt", prefer_verified: true, ...prefs.criteria });
      setCriteria(prefs.criteria);
      setFeedbackEnabled(prefs.feedback_enabled);
      setSource(prefs.source);
      setSearches(saved.items);
      setTopics(prompts.items);
    }).catch(err => { if (active) { setError(message(err)); setLoading(false); } });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!criteria) return;
    let active = true;
    const requested = kind === "all" ? sourcingKinds : [kind];
    void Promise.resolve().then(async () => {
      if (!active) return;
      setLoading(true); setError("");
      const results = await Promise.allSettled(requested.map(async k => [k,
        await apiFetch<RecommendationPage>(`/sourcing/recommendations/${k}?offset=${kind === "all" ? 0 : offset}&limit=${kind === "all" ? 4 : 12}${newSearchId ? "&search_id=" + newSearchId : ""}`,
          { method: "POST", body: body(criteria) })] as const));
      if (!active) return;
      const next: Partial<Record<SourcingKind, RecommendationPage>> = {};
      const failures: string[] = [];
      results.forEach((result, index) => {
        if (result.status === "fulfilled") next[result.value[0]] = result.value[1];
        else failures.push(sourcingLabels[requested[index]] + " — " + message(result.reason));
      });
      setPages(next); setError(failures.join(" · ")); setLoading(false);
    });
    return () => { active = false; };
  }, [criteria, kind, offset, revision, newSearchId]);

  function change<K extends keyof Criteria>(key: K, value: Criteria[K]) {
    setForm(previous => ({ ...previous, [key]: value }));
  }
  async function action(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setNotice(""); setError("");
    try { await fn(); } catch (err) { setError(message(err)); } finally { setBusy(false); }
  }
  function clean(value: Criteria): Criteria {
    return Object.fromEntries(Object.entries(value).filter(([, v]) => v !== "" && v != null)) as Criteria;
  }
  function apply(value = form) {
    setCriteria(clean(value)); setOffset(0); setComparison([]); setComparing(false); setNewIds([]); setNewSearchId(""); setRevision(n => n + 1);
  }
  function feedback(k: SourcingKind, row: Recommendation, decision: "useful" | "not_useful" | "hidden") {
    void action(async () => {
      await apiFetch("/sourcing/feedback", { method: "PUT", body: body({ kind: k, target_id: row.id, decision }) });
      setNotice("Feedback saved."); setRevision(n => n + 1);
    });
  }
  function shortlist(k: SourcingKind, row: Recommendation) {
    void action(async () => {
      await apiFetch("/leads", { method: "POST", body: body({ target_type: targetType(k), target_id: row.id }) });
      setNotice("Saved to your shortlist.");
    });
  }
  function toggleCompare(row: Recommendation) {
    const id = row.product_id;
    if (!id) return;
    if (comparison.some(p => p.id === id)) {
      setComparison(old => old.filter(p => p.id !== id)); return;
    }
    if (comparison.length >= 4) { setNotice("Compare up to four listings."); return; }
    void action(async () => {
      const product = await apiFetch<ProductOut>("/products/" + id);
      setComparison(old => old.length < 4 && !old.some(p => p.id === id) ? [...old, product] : old);
      setComparing(true);
    });
  }
  function ask(prompt: string) {
    if (saveHomeAskDraft(prompt)) router.push("/ask");
    else setNotice("Unable to transfer the question. Please open ASK and enter it manually.");
  }
  function promptFor(row?: Recommendation) {
    const fields = criteria || {};
    return "Review agricultural sourcing recommendations" + (row ? " for " + row.title : "") +
      ". Requirements: " + Object.entries(fields).filter(([k, v]) => v && k !== "weights" && k !== "include_demo")
        .map(([k, v]) => k.replaceAll("_", " ") + " " + String(v)).join(", ") +
      ". Explain evidence, missing information and questions to clarify.";
  }
  function comparisonNotes() {
    if (comparison.length < 2) return [];
    const notes: string[] = [];
    const units = new Set(comparison.map(p => p.unit.toLowerCase()));
    if (units.size === 1 && comparison.every(p => p.moq != null && Number.isFinite(Number(p.moq)))) {
      const minimum = Math.min(...comparison.map(p => Number(p.moq)));
      const names = comparison.filter(p => Number(p.moq) === minimum).map(p => p.company_name || p.title);
      notes.push(names.join(", ") + " list the lowest MOQ at " + minimum + " " + comparison[0].unit + ".");
    } else notes.push("MOQ units differ or are missing. Confirm equivalent quantities before comparing.");
    if (comparison.some(p => p.price_min_usd == null)) notes.push("Some indicative prices are missing.");
    if (comparison.some(p => !p.variety_grade)) notes.push("Some grades are missing and need confirmation.");
    notes.push("Availability, price basis and delivery terms require supplier confirmation.");
    return notes;
  }
  function renderCard(k: SourcingKind, row: Recommendation) {
    const rfqParams = new URLSearchParams({ compose: "1", title: k === "suppliers" ? row.subtitle : row.title,
      ...(criteria?.category ? { category: criteria.category } : {}), ...(criteria?.hs_code ? { hs_code: criteria.hs_code } : {}),
      ...(criteria?.quantity ? { quantity: String(criteria.quantity), unit: criteria.unit || "mt" } : {}),
      ...(criteria?.origin ? { origin: criteria.origin } : {}), ...(criteria?.destination ? { destination: criteria.destination } : {}),
      ...(criteria?.specifications ? { description: criteria.specifications } : {}) });
    return <article className="sourcing-card" key={row.id}>
      <div className="sourcing-card-head"><div><p className="sourcing-kicker">{newIds.includes(row.id) ? "New match · " : ""}{row.is_demo ? "Demo record · " : ""}{row.verification}</p>
        <h3><Link href={row.href}>{row.title}</Link></h3><p>{row.subtitle}</p></div>
        <span className="sourcing-score">{row.match.score == null ? "No score" : row.match.score + "% match"}</span></div>
      <p className="sourcing-meta">Listing updated {date(row.updated_at)} · Identity evidence checked {date(row.verification_checked_at)}</p>
      {!!row.evidence?.length && <details><summary>Identity evidence</summary><ul className="sourcing-factors">
        {row.evidence.map((item, index) => <li key={index}>{item.scope} · {item.status} · {date(item.checked_at)}
          {item.source_url && <a href={item.source_url} target="_blank" rel="noopener noreferrer"> · Public source</a>}</li>)}
      </ul></details>}
      <dl className="sourcing-details">{Object.entries(row.details).filter(([, v]) => v != null).map(([key, value]) =>
        <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd>{Array.isArray(value) ? value.join(", ") : value}</dd></div>)}</dl>
      <details><summary>Why this matches · {row.match.coverage}% evidence coverage</summary>
        {row.match.factors.length ? <ul className="sourcing-factors">{row.match.factors.map(f =>
          <li key={f.factor}><strong>{f.factor} · {f.state}</strong> — {f.reason}</li>)}</ul> :
          <p>Set sourcing requirements to explain more matching factors.</p>}
      </details>
      <div className="sourcing-actions">
        <button disabled={busy} onClick={() => shortlist(k, row)}><Bookmark size={15} /> Save</button>
        {row.product_id && <button disabled={busy} onClick={() => toggleCompare(row)}>
          {comparison.some(p => p.id === row.product_id) ? "Remove comparison" : "Compare"}</button>}
        {(k === "suppliers" || k === "products") && <>
          <Link href={"/rfqs?" + rfqParams}>Prepare RFQ</Link>
          <Link href={row.href + (k === "products" ? "#product-inquiry" : "#inquiry")}>Draft inquiry</Link></>}
        <button disabled={busy} onClick={() => ask(promptFor(row))}>Ask AI</button>
        {feedbackEnabled && <>
          <button disabled={busy} onClick={() => feedback(k, row, "useful")} aria-pressed={row.feedback === "useful"}>Useful</button>
          <button disabled={busy} onClick={() => feedback(k, row, "not_useful")} aria-pressed={row.feedback === "not_useful"}>Not useful</button>
          <button disabled={busy} onClick={() => feedback(k, row, "hidden")}>Hide</button></>}
      </div>
    </article>;
  }
  return <div className="sourcing-workspace">
    <header className="sourcing-header"><p className="sourcing-kicker"><Sparkles size={15} /> Sourcing workspace</p>
      <h1>Recommendations for your trade</h1>
      <p>Explore agricultural listings and public RFQs using your requirements. Matches reflect declared information and need confirmation.</p>
    </header>
    <section className="sourcing-panel">
      <h2>Describe your sourcing needs</h2>
      <form className="sourcing-actions" onSubmit={e => { e.preventDefault(); void action(async () => {
        const result = await apiFetch<{ criteria: Criteria; kind: SourcingKind; missing: string[] }>("/sourcing/parse",
          { method: "POST", body: body({ question }) });
        setProposal(result);
      }); }}>
        <label>Trade question<input required minLength={3} maxLength={1000} value={question}
          placeholder="Find basmati rice suppliers in India for UAE, 100 mt" onChange={e => { setQuestion(e.target.value); setProposal(null); }} /></label>
        <button className="btn-secondary" disabled={busy}>Suggest filters</button>
      </form>
      {proposal && <div role="status"><p>Review the proposed filters before searching.</p>
        <p>{Object.entries(proposal.criteria).map(([key, value]) => key.replaceAll("_", " ") + ": " + String(value)).join(" · ") || "No specific filters detected."}</p>
        {proposal.missing.length > 0 && <p>Consider specifying {proposal.missing.join(", ")}.</p>}
        <button className="btn-secondary" onClick={() => {
          const next = { unit: "mt", prefer_verified: true, ...proposal.criteria } as Criteria;
          setForm(next); setKind(proposal.kind); apply(next); setProposal(null);
        }}>Use proposed filters</button></div>}
    </section>
    <form className="sourcing-panel" onSubmit={e => { e.preventDefault(); apply(); }}>
      <h2>Sourcing requirements</h2><p>Starting preferences from {source}. Change any field to refine your results.</p>
      <div className="sourcing-fields">
        <label>Commodity category<select value={form.category || ""} onChange={e => change("category", e.target.value)}>
          <option value="">All agriculture</option>{AG_CATEGORIES.map(c => <option key={c.slug} value={c.slug}>{c.name}</option>)}</select></label>
        <label>Product or company keyword<input value={form.keyword || ""} maxLength={100} placeholder="e.g. basmati" onChange={e => change("keyword", e.target.value)} /></label>
        <label>HS code<input value={form.hs_code || ""} pattern="[0-9]{4,10}" placeholder="e.g. 100630" onChange={e => change("hs_code", e.target.value)} /></label>
        {(["origin", "destination"] as const).map(field => <label key={field}>{field === "origin" ? "Origin country" : "Destination market"}
          <select value={form[field] || ""} onChange={e => change(field, e.target.value)}>
            <option value="">Any country</option>{countryCodes.map(c => <option key={c} value={c}>{countryName(c, "en")}</option>)}</select></label>)}
        <label>Required quantity<input type="number" min="0.000001" step="any" value={form.quantity || ""} onChange={e => change("quantity", e.target.value)} /></label>
        <label>Unit<select value={form.unit || "mt"} onChange={e => change("unit", e.target.value as Criteria["unit"])}>
          {["mt", "kg", "g", "lb"].map(u => <option key={u}>{u}</option>)}</select></label>
        <label>Specification phrase<input value={form.specifications || ""} maxLength={120} placeholder="e.g. 1121 sella" onChange={e => change("specifications", e.target.value)} /></label>
        <label>Price currency<select value={form.currency || ""} onChange={e => change("currency", e.target.value as Criteria["currency"])}>
          <option value="">Any</option>{["USD", "INR", "AED", "EUR", "GBP"].map(c => <option key={c}>{c}</option>)}</select></label>
        <label>Maximum price per unit<input type="number" min="0.01" step="any" value={form.max_price || ""} onChange={e => change("max_price", e.target.value)} /></label>
      </div>
      <div className="sourcing-checks">
        <label><input type="checkbox" checked={!!form.require_verified} onChange={e => change("require_verified", e.target.checked)} /> Require reviewed identity</label>
        <label><input type="checkbox" checked={!!form.include_demo} onChange={e => change("include_demo", e.target.checked)} /> Include demo records</label>
      </div>
      <details><summary>Matching and privacy preferences</summary>
        <p>Weights apply only to requested factors. Unknown fields receive no match points.</p>
        <div className="sourcing-fields">{Object.entries(defaultWeights).map(([key, value]) => <label key={key}>{key} weight
          <input type="number" min={1} max={100} value={form.weights?.[key] ?? value} onChange={e =>
            change("weights", { ...form.weights, [key]: Number(e.target.value) })} /></label>)}</div>
        <label><input type="checkbox" checked={form.prefer_verified !== false} onChange={e => change("prefer_verified", e.target.checked)} /> Prefer reviewed identity</label>
        <label><input type="checkbox" checked={feedbackEnabled} onChange={e => setFeedbackEnabled(e.target.checked)} /> Use and collect recommendation feedback</label>
        <button type="button" disabled={busy} onClick={() => void action(async () => {
          await apiFetch("/sourcing/feedback", { method: "DELETE" }); setRevision(n => n + 1); setNotice("Feedback cleared.");
        })}>Clear my feedback</button>
        <button type="button" disabled={busy} onClick={() => void action(async () => {
          await apiFetch("/sourcing/preferences", { method: "DELETE" });
          const defaults = await apiFetch<{ criteria: Criteria; feedback_enabled: boolean; source: string }>("/sourcing/preferences");
          const next = { unit: "mt" as const, prefer_verified: true, ...defaults.criteria };
          setForm(next); setFeedbackEnabled(defaults.feedback_enabled); setSource(defaults.source); apply(next);
          setNotice("Preferences reset to workspace defaults.");
        })}>Reset preferences</button>
      </details>
      <div className="sourcing-actions"><button className="btn-primary" type="submit"><Search size={16} /> Find matches</button>
        <button type="button" disabled={busy} onClick={() => void action(async () => {
          await apiFetch("/sourcing/preferences", { method: "PUT", body: body({ criteria: clean(form), feedback_enabled: feedbackEnabled }) });
          setSource("personal preferences"); setNotice("Preferences saved.");
        })}>Save preferences</button>
        <button type="button" onClick={() => { const empty = { unit: "mt", prefer_verified: true } as Criteria; setForm(empty); apply(empty); }}>Clear filters</button>
        <button type="button" onClick={() => ask(promptFor())}>Discuss with ASK <ArrowRight size={15} /></button></div>
    </form>
    {error && <div role="alert" className="sourcing-alert">{error} <button onClick={() => criteria ? setRevision(n => n + 1) : window.location.reload()}>Retry</button></div>}
    {notice && <p role="status">{notice}</p>}
    <div className="sourcing-tabs" aria-label="Recommendation type">{(["all", ...sourcingKinds] as const).map(k =>
      <button key={k} aria-pressed={kind === k} onClick={() => { setKind(k); setOffset(0); setNewSearchId(""); setNewIds([]); }}>{k === "all" ? "Overview" : sourcingLabels[k]}</button>)}</div>
    {newSearchId && <p role="status">Showing new matches from a saved search. <button onClick={() => setNewSearchId("")}>Show all matches</button></p>}
    {loading ? <p role="status">Loading recommendations…</p> : sourcingKinds.filter(k => kind === "all" || kind === k).map(k => {
      const page = pages[k];
      return <section className="sourcing-section" key={k}><div className="sourcing-section-head"><h2>{sourcingLabels[k]}</h2>
        {kind === "all" && <button onClick={() => { setKind(k); setOffset(0); }}>View all</button>}</div>
        {!page ? <p>Results are unavailable. Retry the request.</p> : <>
          <p className="sourcing-meta">{page.total} eligible records in the evaluated window{page.truncated ? " · Search limited to 500 recent candidates" : ""}</p>
          {page.items.length ? <div className="sourcing-grid">{page.items.map(row => renderCard(k, row))}</div> :
            <p>No matching public records. Broaden the requirements or include demo records for testing.</p>}
          {kind !== "all" && <div className="sourcing-actions"><button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 12))}>Previous</button>
            <button disabled={offset + 12 >= page.total} onClick={() => setOffset(offset + 12)}>Next</button></div>}
        </>}</section>;
    })}
    {comparing && comparison.length > 0 && <section className="sourcing-panel">
      <SupplierComparison products={comparison}
        onRemove={id => setComparison(old => old.filter(p => p.id !== id))}
        onSave={p => shortlist("products", { id: p.id } as Recommendation)} />
      {comparison.length > 1 && <><h3>Comparison notes</h3><ul className="sourcing-factors">
        {comparisonNotes().map(note => <li key={note}>{note}</li>)}</ul></>}
      <button className="btn-secondary" onClick={() => {
        if (saveHomeAskDraft("Compare these selected supplier listings. Explain trade-offs and missing information.")) {
          router.push("/ask?listings=" + comparison.map(p => p.id).join(","));
        } else setNotice("Unable to transfer the comparison. Please try again.");
      }}>Compare with ASK AI</button>
    </section>}
    <section className="sourcing-panel"><h2>Saved sourcing searches</h2><p>Daily checks notify you in the app when new public matches appear. External notifications are disabled.</p>
      <form className="sourcing-actions" onSubmit={e => { e.preventDefault(); void action(async () => {
        await apiFetch("/sourcing/searches", { method: "POST", body: body({ name: searchName, kind: searchKind, criteria: criteria || {} }) });
        setSearchName(""); await loadSearches(); setNotice("Search saved and scheduled.");
      }); }}>
        <label>Search name<input required minLength={2} maxLength={120} value={searchName} onChange={e => setSearchName(e.target.value)} /></label>
        <label>Record type<select value={searchKind} onChange={e => setSearchKind(e.target.value as SourcingKind)}>
          {sourcingKinds.map(k => <option key={k} value={k}>{sourcingLabels[k]}</option>)}</select></label>
        <button className="btn-secondary" disabled={busy || !criteria}>Save current search</button>
      </form>
      {searches.length ? <ul className="sourcing-saved">{searches.map(s => <li key={s.id}>
        <div><strong>{s.name}</strong><p>{sourcingLabels[s.kind]} · {s.paused ? "Paused" : "Active"} · Checked {date(s.checked_at)} · {s.new_count} new</p></div>
        {s.last_error && <p role="status">{s.last_error}</p>}
        <div className="sourcing-actions"><button onClick={() => {
          setForm(s.criteria); setKind(s.kind); apply(s.criteria); setNewIds(s.new_ids || []);
          if (s.new_count) setNewSearchId(s.id);
        }}>Open</button>
          {!!s.new_count && <button disabled={busy} onClick={() => void action(async () => {
            await apiFetch(`/sourcing/searches/${s.id}?mark_read=true`, { method: "PATCH" }); await loadSearches();
            setNewSearchId(""); setNewIds([]);
          })}>Mark read</button>}
          <button disabled={busy} onClick={() => void action(async () => {
            await apiFetch(`/sourcing/searches/${s.id}?paused=${!s.paused}&mark_read=true`, { method: "PATCH" }); await loadSearches();
          })}>{s.paused ? "Resume" : "Pause"}</button>
          <button disabled={busy} onClick={() => { if (window.confirm("Delete this saved search?")) void action(async () => {
            await apiFetch("/sourcing/searches/" + s.id, { method: "DELETE" }); await loadSearches();
          }); }}>Delete</button></div></li>)}</ul> : <p>No saved searches yet.</p>}
    </section>
    <section className="sourcing-panel"><h2>Saved opportunities and recent research</h2>
      <p><Link href="/shortlist">Open your saved suppliers and opportunities</Link></p>
      {recentResearch.length ? <ul className="sourcing-saved">{recentResearch.map(c => <li key={c.id}>
        <Link href={"/ask?conv=" + encodeURIComponent(c.id)}>{c.title}</Link><span>{date(c.updated_at || c.created_at)}</span>
      </li>)}</ul> : <p>Recent ASK conversations will appear here when available.</p>}
    </section>
    <section className="sourcing-panel"><h2>Research suggestions</h2><div className="sourcing-actions">
      {(criteria?.keyword || criteria?.category) && <button onClick={() => ask(
        `Research ${criteria.keyword || criteria.category} agricultural trade${criteria.origin ? " from " + criteria.origin : ""}` +
        `${criteria.destination ? " to " + criteria.destination : ""}. Cite official sources, reporting dates and limitations.`)}>
        Research selected commodity</button>}
      {(criteria?.origin || criteria?.destination) && <button onClick={() => ask(
        `Review sourcing requirements${criteria.origin ? " from " + criteria.origin : ""}` +
        `${criteria.destination ? " to " + criteria.destination : ""}. Cite official sources and identify missing information.`)}>
        Research selected trade lane</button>}
      {topics.map(topic => <button key={topic.title} onClick={() => ask(topic.prompt)}>{topic.title}</button>)}</div></section>
  </div>;
}
