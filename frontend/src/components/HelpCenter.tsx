"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { BookOpen, MessageCircle, Search } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { HelpArticle } from "@/lib/support";
import { PublicInfo } from "./PublicInfo";
import { ErrorBanner } from "@/components/StateFeedback";

type Answer = { answer: string | null; sources: { slug: string; title: string }[] };

export function SupportAssistant() {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<{ question: string; result: Answer }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function ask(e: React.FormEvent) {
    e.preventDefault();
    if (busy || question.trim().length < 3) return;
    const q = question.trim();
    setBusy(true); setError("");
    try {
      const result = await apiFetch<Answer>("/support/assistant", { auth: false, method: "POST", body: JSON.stringify({ question: q }) });
      setTurns(current => [...current, { question: q, result }]); setQuestion("");
    } catch (err) { setError(err instanceof Error ? err.message : "Support search is unavailable. Try again."); }
    finally { setBusy(false); }
  }
  return <section className="support-assistant" aria-labelledby="support-assistant-title">
    <div className="support-section-title"><MessageCircle size={22} aria-hidden="true" /><div>
      <h2 id="support-assistant-title">Ask support</h2><p>Find answers in published help articles.</p>
    </div></div>
    <div className="support-chat" aria-live="polite">
      {turns.map((turn, i) => <div key={i} className="support-turn">
        <p className="support-question">{turn.question}</p>
        <div className="support-answer"><strong>Help center</strong>
          <p>{turn.result.answer || "I could not find a supporting article for that question. You can submit a private request for human review."}</p>
          {turn.result.sources.map(s => <Link key={s.slug} href={"/help/" + s.slug}><BookOpen size={15} aria-hidden="true" /> {s.title}</Link>)}
        </div>
      </div>)}
    </div>
    <form onSubmit={ask} className="support-form">
      <label>Your question<input className="input-dark" value={question} onChange={e => setQuestion(e.target.value)}
        minLength={3} maxLength={500} required placeholder="How do I create an RFQ?" /></label>
      <button className="btn-primary" disabled={busy}>{busy ? "Searching…" : "Ask support"}</button>
    </form>
    {error && <p role="alert">{error}</p>}
    <Link className="support-link" href="/contact">Contact human support</Link>
  </section>;
}

export function OnboardingHelp() {
  const { isAuthenticated, user, org } = useAuth();
  const scope = (user?.id || "") + ":" + (org?.id || "");
  const [result, setResult] = useState<{ scope: string; data: { role: string; steps: Record<string, boolean> } } | null>(null);
  const data = result?.scope === scope ? result.data : null;
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    apiFetch<{ role: string; steps: Record<string, boolean> }>("/support/onboarding")
      .then(data => { if (active) setResult({ scope, data }); })
      .catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, [isAuthenticated, scope]);
  if (!isAuthenticated) return null;
  const steps = [
    ["profile", "Complete organization profile", "/onboarding"],
    ["verification", "Complete company verification", "/verification"],
    ...(data?.role !== "supplier" ? [["rfq", "Create your first RFQ", "/rfqs"]] : []),
    ...(data?.role !== "buyer" ? [["listing", "Publish a listing", "/products"], ["quotation", "Submit a quotation", "/rfqs"]] : []),
  ];
  return <section><h2>Your getting started checklist</h2>
    {error ? <p role="alert">Could not load your progress.</p> : !data ? <p role="status">Loading progress…</p> :
      <ul className="support-checklist">{steps.map(([key, label, href]) => <li key={key}>
        <span>{data.steps[key] ? "Complete" : "To do"}</span><Link href={href}>{label}</Link>
      </li>)}</ul>}
  </section>;
}

export function HelpCenter() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [data, setData] = useState<{ categories: string[]; items: HelpArticle[] } | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      setLoading(true); setError("");
      const params = new URLSearchParams();
      if (query.trim()) params.set("q", query.trim());
      if (category) params.set("category", category);
      apiFetch<{ categories: string[]; items: HelpArticle[] }>("/support/articles?" + params, { auth: false })
        .then(result => { if (active) setData(result); })
        .catch(err => { if (active) setError(err instanceof Error ? err.message : "Could not load articles."); })
        .finally(() => { if (active) setLoading(false); });
    }, 180);
    return () => { active = false; window.clearTimeout(timer); };
  }, [query, category, retry]);
  return <PublicInfo title="Help Center" intro="Find practical guidance for agricultural sourcing, research and account management.">
    <SupportAssistant />
    <section><h2>Browse help articles</h2>
      <div className="support-filters">
        <label><span><Search size={16} aria-hidden="true" /> Search articles</span>
          <input className="input-dark" type="search" value={query} maxLength={200} onChange={e => setQuery(e.target.value)}
            placeholder="Try RFQ or verification" /></label>
        <label>Category<select className="input-dark" value={category} onChange={e => setCategory(e.target.value)}>
          <option value="">All categories</option>{data?.categories.map(c => <option key={c}>{c}</option>)}
        </select></label>
      </div>
      {loading ? <p role="status">Loading articles…</p> : error ? <p role="alert">{error} <button onClick={() => setRetry(n => n + 1)}>Retry</button></p> :
        <><p role="status">{data?.items.length ?? 0} articles found</p><div className="support-article-grid">
          {data?.items.map(a => <Link key={a.slug} href={"/help/" + a.slug}><small>{a.category}</small><strong>{a.title}</strong></Link>)}
        </div>{!data?.items.length && <p>No matching guides. Try another search or contact support.</p>}</>}
    </section>
    <OnboardingHelp />
    <section><h2>Need a person?</h2><p>Submit a private request and track its response in your account.</p>
      <Link href="/contact">Open support desk</Link></section>
  </PublicInfo>;
}

export function ArticleView({ slug }: { slug: string }) {
  const { isAuthenticated } = useAuth();
  const [article, setArticle] = useState<HelpArticle | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [retry, setRetry] = useState(0);
  const [notice, setNotice] = useState("");
  useEffect(() => {
    let active = true;
    apiFetch<HelpArticle>("/support/articles/" + encodeURIComponent(slug), { auth: false })
      .then(a => { if (active) setArticle(a); }).catch(err => { if (active) setError(err); });
    return () => { active = false; };
  }, [slug, retry]);
  async function vote(helpful: boolean) {
    try {
      await apiFetch("/support/articles/" + encodeURIComponent(slug) + "/vote", { method: "POST", body: JSON.stringify({ helpful }) });
      setNotice("Thank you. Your feedback was saved.");
    } catch (err) { setNotice(err instanceof Error ? err.message : "Could not save feedback."); }
  }
  return <PublicInfo title={article?.title || "Help article"} intro={article?.category || "AGROVERSE help library"}>
    {error ? <ErrorBanner error={error} onRetry={() => { setError(null); setArticle(null); setRetry(n => n + 1); }} /> : !article ? <p role="status">Loading article…</p> :
      <section><p className="whitespace-pre-wrap">{article.body}</p><p>Updated {new Date(article.updated_at).toLocaleDateString()}</p>
        {isAuthenticated && <div className="flex flex-wrap gap-2"><span>Was this helpful?</span>
          <button className="btn-secondary" onClick={() => vote(true)}>Yes</button>
          <button className="btn-secondary" onClick={() => vote(false)}>No</button></div>}
        {notice && <p role="status">{notice}</p>}
      </section>}
    <section><Link href="/help">Browse all help articles</Link> · <Link href="/contact">Contact support</Link></section>
  </PublicInfo>;
}
