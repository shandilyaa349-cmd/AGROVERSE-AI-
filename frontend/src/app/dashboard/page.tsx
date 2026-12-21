"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, BookOpen, Building2, ClipboardList, Leaf, Package, Settings } from "lucide-react";
import DashboardManagement from "@/components/DashboardManagement";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { askApi } from "@/lib/ask-api";
import type { AskConversation } from "@/lib/ask-types";
import type { NotificationOut, OrderOut, PaginatedResponse, QuoteOut, RFQOut, SavedLeadOut } from "@/lib/types";

type Row = { id: string; title: string; subtitle: string; href: string };
type Section = { title: string; href: string; rows: Row[]; total?: number; empty: string; error?: unknown };
const SECTION_COUNT = 6;

async function loadSections(buy: boolean, supply: boolean, orgId: string, onSection: (index: number, section: Section) => void): Promise<void> {
  let nextIndex = 0;
  const section = async (base: Omit<Section, "rows">, load: () => Promise<Pick<Section, "rows" | "total">>): Promise<Section> => {
    const index = nextIndex++;
    let result: Section;
    try { result = { ...base, ...await load() }; } catch (error) { result = { ...base, rows: [], error }; }
    onSection(index, result);
    return result;
  };
  await Promise.all([
    section({ title: buy ? "Active RFQs" : "Open marketplace RFQs", href: "/rfqs",
      empty: buy ? "Post an RFQ to start receiving quotations." : "No open marketplace RFQs are available." }, async () => {
      const statuses = buy ? ["open", "quoted", "negotiating"] : ["open"];
      const pages = await Promise.all(statuses.map(status => apiFetch<PaginatedResponse<RFQOut>>(
        `/rfqs?${buy ? "scope=owned&" : ""}status=${status}&page_size=5`)));
      const items = pages.flatMap(p => p.items).sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")).slice(0, 5);
      return { total: pages.reduce((n, p) => n + p.total, 0), rows: items.map(x => ({ id: x.id, title: x.title,
        subtitle: x.status + (x.is_demo ? " · Demo" : ""), href: "/rfqs/" + x.id })) };
    }),
    section({ title: "Quotations", href: "/rfqs", empty: buy ? "Quotations will appear when suppliers respond." : "Submit a quotation to a relevant RFQ." }, async () => {
      const pages = await Promise.all([...(buy ? [apiFetch<PaginatedResponse<QuoteOut>>("/quotes?scope=received&page_size=5")] : []),
        ...(supply ? [apiFetch<PaginatedResponse<QuoteOut>>("/quotes?scope=submitted&page_size=5")] : [])]);
      const items = [...new Map(pages.flatMap(p => p.items).map(x => [x.id, x])).values()];
      return { rows: items.slice(0, 5).map(x => ({ id: x.id, title: x.rfq_title || "Quotation", subtitle: x.status, href: "/rfqs/" + x.rfq_id })) };
    }),
    section({ title: "Orders", href: "/orders", empty: "Agreed orders will appear here after a quotation is accepted." }, async () => {
      const orders = await apiFetch<OrderOut[]>("/orders");
      return { rows: orders.filter(x => x.buyer_org_id === orgId || x.supplier_org_id === orgId).slice(0, 5)
        .map(x => ({ id: x.id, title: x.order_number + " · " + x.product_title, subtitle: x.status, href: "/orders/" + x.id })) };
    }),
    section({ title: "Saved suppliers", href: "/shortlist", empty: "Save suppliers from the marketplace to build your shortlist." }, async () => {
      const leads = await apiFetch<PaginatedResponse<SavedLeadOut> | SavedLeadOut[]>("/leads");
      const saved = (Array.isArray(leads) ? leads : leads.items).filter(x => x.status !== "archived" &&
        (x.company_type === "supplier" || x.company_type === "both"));
      return { rows: saved.slice(0, 5).map(x => ({ id: x.id, title: x.target_title || "Saved supplier", subtitle: x.target_country || "Country unavailable", href: x.target_url || "/shortlist" })) };
    }),
    section({ title: "Recent AI research", href: "/ask", empty: "Ask a trade question to start your research history." }, async () => {
      const conversations = await askApi.listConversations();
      return { rows: conversations.slice(0, 5).map((x: AskConversation) => ({ id: x.id, title: x.title, subtitle: "Private conversation", href: "/ask?conv=" + x.id })) };
    }),
    section({ title: "Notifications", href: "/notifications", empty: "Trade updates will appear here when available." }, async () => {
      const notifications = await apiFetch<NotificationOut[]>("/notifications");
      return { rows: notifications.slice(0, 5).map(x => ({ id: x.id, title: x.title, subtitle: x.is_read ? "Read" : "Unread", href: "/notifications" })) };
    }),
  ]);
}

function Overview() {
  const { loading, isAuthenticated, user, org, canBuy, canSupply } = useAuth();
  const [result, setResult] = useState<{ orgId: string; userId: string; attempt: number; sections: (Section | null)[] } | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!org || !user || !isAuthenticated) return;
    let active = true;
    void loadSections(canBuy, canSupply, org.id, (index, section) => {
      if (!active) return;
      setResult(previous => {
        const sections = previous?.orgId === org.id && previous.userId === user.id && previous.attempt === attempt
          ? [...previous.sections] : Array<Section | null>(SECTION_COUNT).fill(null);
        sections[index] = section;
        return { orgId: org.id, userId: user.id, attempt, sections };
      });
    });
    return () => { active = false; };
  }, [org, user, isAuthenticated, canBuy, canSupply, attempt]);
  if (loading) return <LoadingSkeleton rows={3} />;
  if (!isAuthenticated || !org) return <div className="account-page"><div className="panel p-6"><h1>Organization dashboard</h1>
    <p>Sign in to view your organization’s activity.</p><Link className="btn-primary" href="/auth/login?next=%2Fdashboard">Sign in</Link></div></div>;
  const current = result?.orgId === org.id && result.userId === user?.id && result.attempt === attempt ? result : null;
  const actions = [
    ...(canBuy ? [{ label: "Post an RFQ", href: "/rfqs?compose=1", icon: ClipboardList }, { label: "Find suppliers", href: "/suppliers", icon: Building2 }] : []),
    ...(canSupply ? [{ label: "List a product", href: "/dashboard?workspace=manage#product-manager", icon: Package }, { label: "Browse RFQs", href: "/rfqs", icon: Leaf }] : []),
    { label: "Ask AI", href: "/ask", icon: BookOpen },
    { label: "Sourcing recommendations", href: "/sourcing", icon: Leaf },
  ];
  if (canBuy && canSupply && org.onboarding_focus === "supplier") {
    actions.sort((a, b) => Number(["List a product", "Browse RFQs"].includes(b.label)) - Number(["List a product", "Browse RFQs"].includes(a.label)));
  }
  return <div className="account-page">
    <header className="account-heading"><div><p className="account-eyebrow">{canBuy && canSupply ? "Buyer & supplier workspace" : canSupply ? "Supplier workspace" : "Buyer workspace"}</p>
      <h1>Organization dashboard</h1><p>{org.name}{org.is_demo ? " · Demo organization" : ""}</p></div>
      <Link className="btn-secondary" href="/settings"><Settings size={16} /> Account settings</Link></header>
    <section className="account-quick"><h2>Quick actions</h2><div>{actions.map(({ label, href, icon: Icon }) =>
      <Link key={label} href={href}><Icon size={19} aria-hidden="true" /><span>{label}</span><ArrowRight size={15} aria-hidden="true" /></Link>)}</div></section>
      <div className="account-grid" aria-label="Workspace activity">{(current?.sections ?? Array<Section | null>(SECTION_COUNT).fill(null)).map((section, index) => section ? <section key={section.title} className="account-card">
        <div className="account-card-head"><h2>{section.title}</h2><Link href={section.href}>View all <ArrowRight size={14} /></Link></div>
        {section.total !== undefined && <p className="account-muted">{section.total} total records</p>}
        {section.error ? <ErrorBanner error={section.error} onRetry={() => setAttempt(n => n + 1)} /> :
          section.rows.length ? <ul>{section.rows.map(row => <li key={row.id}><Link href={row.href}>{row.title}</Link><small>{row.subtitle}</small></li>)}</ul> :
          <p className="account-empty">{section.empty}</p>}
      </section> : <div key={`loading-${index}`} className="account-card" aria-label="Loading workspace activity"><LoadingSkeleton rows={2} /></div>)}</div>
    <div className="account-bottom"><Link href="/onboarding">Review setup</Link><Link href="/dashboard?workspace=manage">Manage company and listings</Link></div>
  </div>;
}

function DashboardRouter() {
  const params = useSearchParams();
  const router = useRouter();
  useEffect(() => {
    if (window.location.hash === "#product-manager" && params.get("workspace") !== "manage") {
      router.replace("/dashboard?workspace=manage#product-manager");
    }
  }, [params, router]);
  if (params.get("workspace") === "manage") return <DashboardManagement />;
  return <Overview />;
}

export default function DashboardPage() {
  return <Suspense fallback={<LoadingSkeleton rows={3} />}><DashboardRouter /></Suspense>;
}
