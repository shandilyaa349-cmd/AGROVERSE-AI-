"use client";

import React, { useRef, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, CornerDownLeft, Search, Sparkles } from "lucide-react";
import { saveHomeAskDraft } from "@/lib/ask-draft";
import { useI18n } from "./LocaleProvider";

const QUESTIONS = [
  "Find potential buyers for 100 tonnes of wheat worldwide",
  "Compare export markets for Indian basmati rice",
  "Find suppliers of turmeric and check their public profiles",
];

export function HomeSourcingSearch() {
  const { t } = useI18n();
  const router = useRouter();
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const [mode, setMode] = useState<"ask" | "marketplace">("ask");
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState<"products" | "suppliers" | "rfqs">("products");
  const [error, setError] = useState("");

  function submit(event: React.FormEvent) {
    event.preventDefault();
    const value = query.trim();
    if (!value) { inputRef.current?.focus(); return; }
    if (mode === "marketplace") {
      router.push(`/${scope}?q=${encodeURIComponent(value)}`);
      return;
    }
    if (!saveHomeAskDraft(value)) {
      setError("Your browser could not save this question. Open ASK and enter it there.");
      return;
    }
    router.push("/ask");
  }

  function chooseQuestion(question: string) {
    setMode("ask");
    setQuery(question);
    setError("");
    inputRef.current?.focus();
  }

  return (
    <section className="home-discovery" aria-labelledby="home-discovery-title">
      <div className="home-discovery-panel">
        <div className="home-discovery-content">
          <p className="home-discovery-kicker"><span aria-hidden="true" /> Agricultural trade workspace</p>
          <h1 id="home-discovery-title">{t("Agricultural trade intelligence, connected to sourcing.")}</h1>
          <p className="home-discovery-intro">{t("Research trade markets, discover agricultural suppliers and coordinate bulk quotations in one workspace.")}</p>

          <div className="home-search-modes" aria-label="Search mode" role="group">
            <button type="button" aria-pressed={mode === "ask"} onClick={() => { setMode("ask"); setError(""); }}>
              <Sparkles size={16} aria-hidden="true" /> ASK AI
            </button>
            <button type="button" aria-pressed={mode === "marketplace"} onClick={() => { setMode("marketplace"); setError(""); }}>
              <Search size={16} aria-hidden="true" /> {t("Marketplace search")}
            </button>
          </div>
          <form className="home-query-box" onSubmit={submit}>
            <label htmlFor="home-query" className="sr-only">{mode === "ask" ? "Research question" : "Marketplace search"}</label>
            <textarea
              ref={inputRef} id="home-query" rows={2} maxLength={2000} value={query} required
              onChange={(event) => { setQuery(event.target.value); setError(""); }}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault(); event.currentTarget.form?.requestSubmit();
                }
              }}
              placeholder={mode === "ask" ? "Ask about buyers, suppliers or a trade market..." :
                scope === "products" ? "Search products, e.g. basmati rice" :
                scope === "suppliers" ? "Search suppliers or companies" : "Search buying requirements"}
            />
            <div className="home-query-actions">
              {mode === "marketplace" ? (
                <select aria-label="Search marketplace in" value={scope} onChange={(event) => setScope(event.target.value as typeof scope)}>
                  <option value="products">{t("Products")}</option><option value="suppliers">{t("Suppliers")}</option><option value="rfqs">Buying leads</option>
                </select>
              ) : <span>Review your question in ASK</span>}
              <button type="submit" className="btn-primary">{mode === "ask" ? t("ASK AI") : t("Search")} <ArrowRight size={16} aria-hidden="true" /></button>
            </div>
          </form>
          {error && <p role="alert" className="home-query-error">{error} <a href="/ask">Open ASK</a></p>}
          <div className="home-brand-actions">
            <Link href="/auth/register">Create an account <ArrowRight size={16} aria-hidden="true" /></Link>
            <Link href="/solutions/suppliers">For suppliers</Link>
          </div>
        </div>
        <div className="home-discovery-photo" aria-hidden="true">
          <picture>
            <source media="(max-width: 760px)" sizes="100vw"
              srcSet="/agroverse-sourcing-mobile-480.webp 480w, /agroverse-sourcing-mobile-768.webp 768w" />
            <source sizes="100vw"
              srcSet="/agroverse-sourcing-scene-1024.webp 1024w, /agroverse-sourcing-scene-1536.webp 1536w" />
            <Image src="/agroverse-sourcing-scene-1536.webp" alt="" width={1984} height={793}
              loading="eager" fetchPriority="high" unoptimized />
          </picture>
        </div>
        <span className="home-discovery-photo-credit">Illustrative commodity photography</span>
      </div>
      <div className="home-suggestions">
        <h2>{t("Explore a research question")}</h2>
        <div className="home-suggestion-grid">
          {QUESTIONS.map((question) => (
            <button type="button" key={question} onClick={() => chooseQuestion(question)}>
              <span>{question}</span><CornerDownLeft size={17} aria-hidden="true" />
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
