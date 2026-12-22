"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AIModelSelector, useAISelection } from "@/components/AIModelSelector";
import { AskJobProgress } from "@/components/ask/AskJobProgress";
import { apiFetch, ApiClientError } from "@/lib/api";
import { ASK_API_BASE, askApi, businessContactHref, googleMapsSearchUrl, publishedBusinessContacts, subscribeJobEvents } from "@/lib/ask-api";
import type { AskAgentEvent, AskJob, AskJobResults, BuyingRequirement, ContactObservation, DiscoveredCompany } from "@/lib/ask-types";
import { COMMON_COUNTRIES } from "@/lib/constants";

type Props = {
  kind: "buyer" | "supplier";
  storageKey: string;
  initialCommodity: string;
  initialCountry: string;
  requirementsOnly?: boolean;
};

function sourceLink(value?: string | null): string | null {
  try {
    const url = new URL(value || "");
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}

function dateLabel(value?: string | null): string {
  return value && !Number.isNaN(Date.parse(value)) ? new Date(value).toLocaleDateString() : "Unknown";
}

function olderThanReviewWindow(value?: string | null): boolean {
  const time = value ? Date.parse(value) : NaN;
  return Number.isFinite(time) && Date.now() - time > 180 * 86400000;
}

function researchError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.status === 401 || error.status === 403) return "Your session or permissions no longer allow this research. Sign in again or check workspace access.";
    if (error.status === 404) return "This research job is unavailable for the current account.";
    if (error.status === 429) return "The research limit was reached. Check your workspace allowance before retrying.";
    if (error.status === 422) return "The selected model or research settings were rejected. Check AI provider settings.";
  }
  return "Research is unavailable. Check your connection and provider settings, then retry.";
}

function Source({ url, children }: { url?: string | null; children: React.ReactNode }) {
  const href = sourceLink(url);
  return href ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a> : <span>Source unavailable</span>;
}

export function BusinessContact({ contact, conflicting = false }: { contact: ContactObservation; conflicting?: boolean }) {
  const href = businessContactHref(contact);
  if (!href) return null;
  return <div className="min-w-0">
    <a className="break-all text-brand underline" href={href}>{contact.normalized_value}</a>
    <div className="text-muted">{conflicting ? "Different published values · review" : contact.is_published_official ? "Published on reviewed company website" : "Published on linked page · ownership unverified"}</div>
    <div className="break-all text-muted"><Source url={contact.source_url}>{contact.source_url}</Source>
      {" · Checked "}{dateLabel(contact.retrieved_at)}</div>
  </div>;
}

export function DraftInquiryButton({ company, jobId }: { company: DiscoveredCompany; jobId: string }) {
  const [state, setState] = useState<"idle" | "busy" | "saved" | "error">("idle");
  const lock = useRef(false);
  const emails = publishedBusinessContacts(company).filter(c => c.contact_type === "email")
    .filter(c => !company.evidence?.some(e => e.is_conflicting && e.field_name === "business_email" && e.field_value === c.normalized_value))
    .map(c => c.normalized_value.toLowerCase());
  async function draft() {
    if (lock.current || state === "saved" || !emails.length) return;
    lock.current = true;
    setState("busy");
    try {
      const imported = await askApi.importLeadsToOutreach({ job_id: jobId, discovered_company_ids: [company.id] });
      const prospect = imported.prospects[0];
      if (!prospect?.contact_email || !emails.includes(prospect.contact_email.toLowerCase())) throw new Error("Contact requires review");
      await apiFetch("/outreach/drafts", { method: "POST", body: JSON.stringify({
        prospect_id: prospect.id, source_job_id: jobId,
        subject: "Agricultural sourcing inquiry for " + company.legal_name,
        body: "Hello Procurement Team,\n\nWe are reviewing potential agricultural sourcing opportunities. Could you share your current requirements, including commodity specifications, quantity and delivery destination?\n\nThank you.",
      }) });
      setState("saved");
    } catch { setState("error"); }
    finally { lock.current = false; }
  }
  return <span className="inline-flex flex-wrap items-center gap-2">
    <button type="button" className="btn-secondary" disabled={!emails.length || state === "busy" || state === "saved"}
      title={!emails.length ? "A sourced business email is required" : "Create a draft for review without sending"}
      onClick={() => void draft()}>{state === "busy" ? "Drafting…" : state === "saved" ? "Draft saved" : "Draft inquiry"}</button>
    {state === "saved" && <Link href="/outreach" className="text-brand underline">Review draft</Link>}
    {state === "error" && <span role="alert">Draft could not be created. Review the contact in Outreach.</span>}
  </span>;
}

export function BuyingRequirementCard({ item, jobId }: { item: BuyingRequirement; jobId: string }) {
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const labels = { active: "Active published requirement", expired: "Expired requirement", unknown: "Status unknown" };
  const rfq = new URLSearchParams({ compose: "1", title: "Sourcing request for " + item.commodity,
    description: "Review requirements and specifications for " + item.commodity + " before publishing.",
    destination: item.destination_country || "" });
  if (item.quantity != null && item.unit) {
    rfq.set("quantity", String(item.quantity));
    rfq.set("unit", /^(kg|kilogram)/i.test(item.unit) ? "kg" : "mt");
  }
  function save() {
    setSaveState("saving");
    void apiFetch(ASK_API_BASE + "/jobs/" + encodeURIComponent(jobId) + "/requirements/" + encodeURIComponent(item.id) + "/shortlist",
      { method: "POST" }).then(() => setSaveState("saved")).catch(() => setSaveState("error"));
  }
  return <article className="finder-card">
    <h3>{item.title}</h3>
    <p><strong>{labels[item.status]}</strong> · {item.buyer || "Buyer not publicly identified"}</p>
    <dl>
      <dt>Commodity / specifications</dt><dd>{item.commodity} · {item.specifications || "Specifications unavailable"}</dd>
      <dt>Quantity</dt><dd>{item.quantity != null ? item.quantity + " " + (item.unit || "") : "Unavailable"}</dd>
      <dt>Buyer country / delivery</dt><dd>{item.buyer_country || "Unknown"} / {item.destination_country || "Unknown"}</dd>
      <dt>Published / closing</dt><dd>{dateLabel(item.published_at)} / {dateLabel(item.closing_date)}</dd>
      <dt>Public contacts</dt><dd>{item.contacts.length ? item.contacts.map(c => <div key={c.type + c.value}>
        {c.type}: {c.value} · <Source url={c.source_url}>Source</Source> · ownership unverified
      </div>) : "Unavailable"}</dd>
      <dt>Posting evidence</dt><dd><Source url={item.source_url}><span className="break-all">{item.source_url}</span></Source>
        {" · Checked "}{dateLabel(item.checked_at)}{item.reference ? " · Reference " + item.reference : ""}</dd>
    </dl>
    {(() => {
      const missing = [
        !item.buyer && "buyer", !item.specifications && "specifications", item.quantity == null && "quantity",
        !item.buyer_country && "buyer country", !item.destination_country && "delivery destination",
        !item.published_at && "publication date", !item.closing_date && "closing date",
        !item.contacts.length && "public contacts",
      ].filter(Boolean);
      return missing.length ? <p className="finder-caveat">Missing information · {missing.join(", ")}</p> : null;
    })()}
    {!item.original_page_checked && <p className="finder-caveat">Original publisher and posting could not be confirmed.</p>}
    {item.original_page_checked && <p className="finder-caveat">Issuer domain matched the published website or a government domain. Confirm the issuer independently.</p>}
    <p className="finder-caveat">Status reflects the recorded check. Confirm the notice and deadline before acting.</p>
    <div className="finder-actions">
      <button type="button" className="btn-secondary" disabled={saveState === "saving" || saveState === "saved"} onClick={save}>
        {saveState === "saved" ? "Saved" : saveState === "saving" ? "Saving…" : saveState === "error" ? "Retry save" : "Save to shortlist"}
      </button>
      <Link className="btn-secondary" href={"/rfqs?" + rfq.toString()}>Prepare RFQ draft</Link>
    </div>
    {saveState === "error" && <p role="alert">Could not save this requirement.</p>}
  </article>;
}

function ResearchLead({ company, kind, jobId }: { company: DiscoveredCompany; kind: "buyer" | "supplier"; jobId: string }) {
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const evidence = company.evidence || [];
  const product = evidence.find(e => e.field_name === "product");
  const commodity = product?.field_value || "the commodity";
  const intent = evidence.find(e => e.field_name === "buyer_intent");
  const lane = evidence.find(e => e.field_name === "trade_lane");
  const references = evidence.filter(e => e.source_type === "directory_reference");
  const contacts = publishedBusinessContacts(company);
  const rfq = new URLSearchParams({
    compose: "1", title: "Sourcing request for " + commodity, category: company.categories_json?.[0] || "",
    description: "Prepare requirements for " + commodity + ". Review quantities, specifications and destination before publishing.",
  });
  function save() {
    setSaveState("saving");
    void apiFetch(ASK_API_BASE + "/companies/" + encodeURIComponent(company.id) + "/shortlist", { method: "POST" })
      .then(() => setSaveState("saved")).catch(() => setSaveState("error"));
  }
  const contactCell = (type: "email" | "phone" | "whatsapp") => {
    const found = contacts.filter(c => c.contact_type === type);
    return found.length ? found.map(c => <div key={c.normalized_value}>
      <BusinessContact contact={c} conflicting={evidence.some(e => e.is_conflicting && e.field_name === "business_" + type && e.field_value === c.normalized_value)} />
      {olderThanReviewWindow(c.retrieved_at) && " · Stale check"}
    </div>) : "Not publicly available";
  };
  const sources = [...new Map(evidence.filter(e => sourceLink(e.source_url)).map(e => [e.source_url, e])).values()];
  const checked = evidence.map(e => e.retrieved_at).filter(Boolean).sort().at(-1);
  const mapsUrl = googleMapsSearchUrl(company.legal_name, company.city, company.country_code);
  return <tr>
    <th scope="row">{company.legal_name}
      {company.has_direct_public_contact && <div className="text-muted">Direct public contact source</div>}
      <div className="text-muted">{kind === "buyer"
        ? company.buyer_activity_status === "active" ? "Active published requirement" : "Potential buyer"
        : "Supplier / exporter"}</div>
      <details><summary>Actions</summary><div className="finder-actions">
      <button type="button" className="btn-secondary" disabled={saveState === "saving" || saveState === "saved"} onClick={save}>
        {saveState === "saved" ? "Saved" : saveState === "saving" ? "Saving…" : saveState === "error" ? "Retry save" : "Save to shortlist"}
      </button>
      <Link className="btn-secondary" href={"/rfqs?" + rfq.toString()}>Draft RFQ</Link>
      <DraftInquiryButton company={company} jobId={jobId} />
      </div>{saveState === "error" && <p role="alert">Could not save this lead. Try again.</p>}</details>
    </th>
    <td>{[company.city, company.country_code].filter(value => value && !["XX", "UNK"].includes(value.toUpperCase())).join(", ") || "Unconfirmed"}</td>
    <td>{commodity}</td>
    {kind === "supplier" && <>
      <td>{company.moq_summary ? <>{company.moq_summary} · <Source url={evidence.find(e => e.field_name === "moq")?.source_url}>Source</Source></> : "Not publicly available"}</td>
      <td>{company.price_summary ? <>{company.price_summary} · <Source url={evidence.find(e => e.field_name === "price")?.source_url}>Source</Source></> : "Not publicly available"}</td>
    </>}
    <td>{contactCell("email")}</td>
    <td>{contactCell("phone")}{contacts.some(c => c.contact_type === "whatsapp") && <div>WhatsApp{contactCell("whatsapp")}</div>}</td>
    <td><Source url={company.website}>Open website</Source>
      <div className="text-muted">{contacts.some(c => c.is_published_official) ? "Matches reviewed company profile" : "Website ownership unverified"}</div>
      {mapsUrl && <div><a href={mapsUrl} target="_blank" rel="noopener noreferrer">Find on Google Maps</a></div>}</td>
    <td>
      {company.lead_score?.match_reasons?.join(" ") || product?.excerpt || "Commodity relevance unconfirmed"}
      {lane && <div>Trade direction: <Source url={lane.source_url}>Source</Source></div>}
      {intent && <div><Source url={intent.source_url}>Published statement</Source> · Demand unconfirmed</div>}
      {company.buyer_activity_status === "active" && <div><Source url={evidence.find(e => e.field_name === "buyer_requirement")?.source_url}>Open requirement</Source></div>}
      {sources.map(e => <div key={e.source_url}><Source url={e.source_url}>{e.source_type === "directory_reference" ? "Directory reference" : "Source"}</Source>
        {e.source_type === "directory_reference" && " · Name match only"}{e.is_conflicting && " · Conflicting information"}</div>)}
      {references.length > 0 && <div className="text-muted">Directory references are unverified.</div>}
      {product?.record_period && <div>Published {product.record_period}{olderThanReviewWindow(product.record_period) && " · Recheck"}</div>}
      {!!company.lead_score?.match_warnings?.length && <p className="finder-caveat">{company.lead_score.match_warnings.join(" ")}</p>}
    </td>
    <td>{dateLabel(checked)}</td>
  </tr>;
}

function ResearchPanel({ kind, storageKey, initialCommodity, initialCountry, requirementsOnly = false }: Props) {
  const ai = useAISelection();
  const [commodity, setCommodity] = useState(initialCommodity);
  const [country, setCountry] = useState(initialCountry);
  const [city, setCity] = useState("");
  const [mapsBusinessType, setMapsBusinessType] = useState("");
  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState("");
  const [minQuantity, setMinQuantity] = useState("");
  const [quantityUnit, setQuantityUnit] = useState("mt");
  const [publishedFrom, setPublishedFrom] = useState("");
  const [publishedTo, setPublishedTo] = useState("");
  const [closingFrom, setClosingFrom] = useState("");
  const [closingTo, setClosingTo] = useState("");
  const [consent, setConsent] = useState(false);
  const [directoryConsent, setDirectoryConsent] = useState(false);
  const [jobId, setJobId] = useState("");
  const [revision, setRevision] = useState(0);
  const [job, setJob] = useState<AskJob | null>(null);
  const [events, setEvents] = useState<AskAgentEvent[]>([]);
  const [results, setResults] = useState<AskJobResults | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [disconnected, setDisconnected] = useState(false);
  const lock = useRef(false);
  const requestKey = useRef<{ signature: string; key: string } | null>(null);
  const sessionKey = "agroverse:public-sourcing:" + storageKey;

  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      try { setJobId(sessionStorage.getItem(sessionKey) || ""); } catch { /* storage unavailable */ }
    });
    return () => { active = false; };
  }, [sessionKey]);

  useEffect(() => {
    if (!jobId) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const terminal = (status: string) => !["queued", "running"].includes(status);
    const stopEvents = subscribeJobEvents(jobId, 0, event => {
      if (active) setEvents(old => old.some(e => e.seq === event.seq) ? old : [...old, event]);
    }, () => { if (active) setDisconnected(true); });
    async function poll() {
      try {
        const current = await askApi.getJob(jobId);
        if (!active) return;
        setJob(current);
        if (terminal(current.status)) {
          stopEvents();
          const data = await askApi.getJobResults(jobId);
          if (active) { setResults(data); setDisconnected(false); }
          return;
        }
        setDisconnected(false);
      } catch (error) {
        if (!active) return;
        if (error instanceof ApiClientError && [401, 403, 404].includes(error.status)) {
          stopEvents(); setDisconnected(false); setError(researchError(error)); return;
        }
        setDisconnected(true);
      }
      if (active) timer = setTimeout(() => void poll(), 3000);
    }
    void poll();
    return () => { active = false; stopEvents(); if (timer) clearTimeout(timer); };
  }, [jobId, revision]);

  function selectJob(next: AskJob) {
    setJob(next); setEvents([]); setResults(null); setDisconnected(false); setJobId(next.id);
    setRevision(n => n + 1);
    try { sessionStorage.setItem(sessionKey, next.id); } catch { /* storage unavailable */ }
  }
  async function launch() {
    if (lock.current || (!requirementsOnly && (!commodity.trim() || !country)) || !consent || !ai.ready || ai.profile === "local_only") return;
    lock.current = true; setBusy(true); setError("");
    const goal = requirementsOnly ? "Find published agricultural buying requirements and RFQs"
      + (commodity.trim() ? " for " + commodity.trim() : "") + (country ? " in " + country : "")
      : "Find " + (kind === "buyer" ? "buyers" : "suppliers") + " for " + commodity.trim()
      + " in " + (city.trim() ? city.trim() + ", " : "") + country + (origin ? " for trade with " + origin : "")
      + " with published business contacts and source links. Distinguish potential leads from confirmed demand.";
    const routing = ai.params.routing as Record<string, unknown>;
    const payload = {
      mode: "research" as const, depth: "standard" as const, goal,
      input_params: {
        commodity: commodity.trim() || undefined, country: requirementsOnly ? country || undefined : kind === "buyer" ? country : origin || undefined,
        origin_country: requirementsOnly ? undefined : kind === "supplier" ? country : origin || undefined,
        requirement_filters: requirementsOnly ? {
          buyer_country: country || undefined, destination_country: destination || undefined,
          published_from: publishedFrom || undefined, published_to: publishedTo || undefined,
          closing_from: closingFrom || undefined, closing_to: closingTo || undefined,
          min_quantity_kg: minQuantity ? Number(minQuantity) * (quantityUnit === "mt" ? 1000 : 1) : undefined,
        } : undefined,
        extra_params: { ...ai.params, routing: { ...routing, allow_fallback: false },
          policy_mode: ai.provider && !ai.provider.local ? "cloud_authorized" : "auto_local_first",
          web_consent: true, directory_search_consent: directoryConsent && !requirementsOnly },
      },
      budget: { max_records: 10, max_fetch_urls: 8, max_time_seconds: 90 },
    };
    const signature = JSON.stringify(payload);
    if (!requestKey.current || requestKey.current.signature !== signature) {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      requestKey.current = { signature, key: Array.from(bytes, n => n.toString(16).padStart(2, "0")).join("") };
    }
    try {
      const next = await askApi.launchJob(payload, requestKey.current.key);
      requestKey.current = null;
      selectJob(next);
    } catch (error) { setError(researchError(error)); }
    finally { lock.current = false; setBusy(false); }
  }
  async function control(action: "cancel" | "retry") {
    if (!jobId || lock.current || (action === "retry" && !consent)) return;
    lock.current = true; setBusy(true); setError("");
    try { selectJob(await (action === "cancel" ? askApi.cancelJob(jobId) : askApi.retryJob(jobId))); }
    catch (error) { setError(researchError(error)); }
    finally { lock.current = false; setBusy(false); }
  }
  const running = job?.status === "queued" || job?.status === "running";
  return <div className="public-sourcing-panel">
    <p>{requirementsOnly ? "Search original public postings. Incomplete or unverified postings remain status unknown."
      : "Search public business pages using the existing research service. Directory references remain unverified."}</p>
    <form onSubmit={e => { e.preventDefault(); void launch(); }}>
      <div className="finder-filters is-open">
        <label>Commodity<input required={!requirementsOnly} maxLength={120} value={commodity} onChange={e => setCommodity(e.target.value)} placeholder="Basmati rice" /></label>
        <label>{requirementsOnly ? "Buyer country" : "Company country"}<select required={!requirementsOnly} value={country} onChange={e => setCountry(e.target.value)}>
          <option value="">{requirementsOnly ? "Any country" : "Select country"}</option>{COMMON_COUNTRIES.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}
        </select></label>
        {!requirementsOnly && <label>City or area (optional)<input maxLength={100} value={city} onChange={e => setCity(e.target.value)} placeholder="Dubai" /></label>}
        {!requirementsOnly && <label>Maps business type (optional)<input maxLength={80} value={mapsBusinessType} onChange={e => setMapsBusinessType(e.target.value)} placeholder="Importers, wholesalers or distributors" /></label>}
        {requirementsOnly ? <>
          <label>Delivery destination<select value={destination} onChange={e => setDestination(e.target.value)}>
            <option value="">Any destination</option>{COMMON_COUNTRIES.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}</select></label>
          <label>Minimum quantity<input type="number" min="0.001" max="1000000000000" step="any" value={minQuantity} onChange={e => setMinQuantity(e.target.value)} /></label>
          <label>Quantity unit<select value={quantityUnit} onChange={e => setQuantityUnit(e.target.value)}><option value="mt">Metric tonnes</option><option value="kg">Kilograms</option></select></label>
          <label>Published from<input type="date" value={publishedFrom} onChange={e => setPublishedFrom(e.target.value)} /></label>
          <label>Published to<input type="date" min={publishedFrom || undefined} value={publishedTo} onChange={e => setPublishedTo(e.target.value)} /></label>
          <label>Closing from<input type="date" value={closingFrom} onChange={e => setClosingFrom(e.target.value)} /></label>
          <label>Closing to<input type="date" min={closingFrom || undefined} value={closingTo} onChange={e => setClosingTo(e.target.value)} /></label>
        </> : <label>{kind === "supplier" ? "Delivery destination" : "Trade counterpart country"}<select value={origin} onChange={e => setOrigin(e.target.value)}>
          <option value="">Any</option>{COMMON_COUNTRIES.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}
        </select></label>}
      </div>
      {!requirementsOnly && commodity.trim() && country && <p><a href={googleMapsSearchUrl(`${commodity.trim()} ${mapsBusinessType.trim() || (kind === "buyer" ? "importers" : "suppliers")}`, city, country) || undefined}
        target="_blank" rel="noopener noreferrer">Search this area on Google Maps</a> · Review Maps results there. Company contacts shown below come from separately sourced websites.</p>}
      <details><summary>AI model and privacy settings</summary><AIModelSelector state={ai} /></details>
      {ai.profile === "local_only" && <p role="status">Local Only blocks public web research. Select Auto or a permitted model to authorize web access.</p>}
      <label className="finder-demo-option"><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />
        I authorize this research request and any retry using its selected provider and budget. Configured web services may incur costs.</label>
      {!requirementsOnly && <label className="finder-demo-option">
        <input type="checkbox" checked={directoryConsent} onChange={e => setDirectoryConsent(e.target.checked)} />
        Allow additional TinyFish searches of operator-approved directories. These searches may incur charges.
      </label>}
      <button className="btn-primary" type="submit" disabled={busy || running || !consent || !ai.ready || ai.profile === "local_only"}>Research public websites</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {disconnected && <p role="status">Progress connection interrupted. Checking job status again automatically.</p>}
    {job && <><AskJobProgress job={job} events={events} />
      <div className="finder-actions">
        {running && <button type="button" className="btn-secondary" disabled={busy} onClick={() => void control("cancel")}>Cancel research</button>}
        {["failed", "cancelled"].includes(job.status) && <button type="button" className="btn-secondary"
          disabled={busy || !consent} onClick={() => void control("retry")}>Retry research</button>}
      </div></>}
    {results && <>
      {(results.answer_markdown || results.report_markdown) && <details>
        <summary>Research analysis{job?.provider_used ? " · " + job.provider_used : ""}</summary>
        <pre className="public-sourcing-analysis">{results.answer_markdown || results.report_markdown}</pre>
      </details>}
      {requirementsOnly ? (results.buying_requirements?.length ? <div className="finder-grid">
        {results.buying_requirements.map(item => <BuyingRequirementCard key={item.id} item={item} jobId={results.job.id} />)}
      </div> : <p role="status">No matching public postings were established. Missing dates or fields may exclude results from the selected filters.</p>)
      : results.discovered_companies?.length ? <div className="finder-table-wrap" role="region" aria-label="Ranked company results" tabIndex={0}>
        <table><thead><tr>{["Company", "Country / city", "Commodity", ...(kind === "supplier" ? ["MOQ", "Price"] : []), "Business email", "Business phone", "Website / Maps", "Evidence", "Last checked"]
          .map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
          <tbody>{results.discovered_companies.map(c => <ResearchLead key={c.id} company={c} kind={kind} jobId={results.job.id} />)}</tbody>
        </table>
      </div> : <p role="status">No qualified public company pages were found. Try a broader commodity or check provider configuration.</p>}
      {!!results.limitations?.length && <details><summary>Research limitations</summary><ul>{results.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul></details>}
    </>}
  </div>;
}

export function PublicSourcingResearch(props: Props) {
  const [open, setOpen] = useState(false);
  return <section className="finder-search-panel">
    <button type="button" className="btn-secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
      {open ? "Close public research" : props.requirementsOnly ? "Research public RFQs" : "Research public business contacts"}
    </button>
    {open && <ResearchPanel {...props} />}
  </section>;
}
