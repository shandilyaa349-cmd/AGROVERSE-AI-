"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { BarChart3, Bookmark, CircleHelp, ClipboardCheck, ClipboardList, FileText, Files, Globe2, LayoutDashboard, Menu, MessageSquare, Package, PanelLeftClose, PanelLeftOpen, Search, Settings, Sparkles, Store, Truck, X } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { askApi } from "@/lib/ask-api";
import type { AskConversation } from "@/lib/ask-types";
import { useI18n } from "@/components/LocaleProvider";

const LINKS = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, group: "Workspace" },
  { href: "/ask", label: "ASK AI", icon: MessageSquare, group: "Workspace" },
  { href: "/ai-workspace", label: "AI Workspace", icon: Sparkles, group: "Workspace" },
  { href: "/research-reports", label: "Research Reports", icon: FileText, group: "Workspace" },
  { href: "/document-intelligence", label: "Document Intelligence", icon: Files, group: "Workspace" },
  { href: "/products", label: "Marketplace", icon: Store, group: "Trade" },
  { href: "/trade-intelligence", label: "Trade Intelligence", icon: Globe2, group: "Trade" },
  { href: "/rfqs", label: "RFQs", icon: ClipboardList, group: "Trade" },
  { href: "/orders", label: "Orders", icon: Package, group: "Trade" },
  { href: "/trade-operations", label: "Trade operations", icon: Truck, group: "Trade" },
  { href: "/shortlist", label: "Shortlist", icon: Bookmark, group: "Trade" },
  { href: "/sourcing", label: "Sourcing recommendations", icon: Search, group: "Trade" },
  { href: "/business-intelligence", label: "Business Intelligence", icon: BarChart3, group: "Management" },
  { href: "/approvals", label: "Approvals", icon: ClipboardCheck, group: "Management" },
  { href: "/settings", label: "Settings", icon: Settings, group: "Management" },
  { href: "/help", label: "Help Center", icon: CircleHelp, group: "Management" },
];

export function WorkspaceLinks({ compact = false, onNavigate }: { compact?: boolean; onNavigate?: () => void }) {
  const { label: translateLabel } = useI18n();
  const path = usePathname();
  return <nav aria-label="Workspace navigation" className="workspace-links">{["Workspace", "Trade", "Management"].map(group =>
    <div key={group} className="workspace-link-group">
      {!compact && <p className="workspace-group-title">{translateLabel(group)}</p>}
      {LINKS.filter(link => link.group === group).map(({ href, label, icon: Icon }) => {
        const active = path === href || path.startsWith(href + "/");
        return <Link key={href} href={href} prefetch={false} onClick={onNavigate} aria-current={active ? "page" : undefined}
          aria-label={compact ? translateLabel(label) : undefined} title={compact ? translateLabel(label) : undefined}>
          <Icon size={19} aria-hidden="true" />{!compact && <span>{translateLabel(label)}</span>}
        </Link>;
      })}
    </div>)}</nav>;
}

export function WorkspaceSidebar() {
  const { user, org, isAuthenticated } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const [open, setOpen] = useState(false);
  const [recent, setRecent] = useState<{ userId: string; orgId: string; items: AskConversation[] } | null>(null);
  const [query, setQuery] = useState("");
  const panel = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useEffect(() => {
    void Promise.resolve().then(() => {
      try { setCollapsed(window.localStorage.getItem("agroverse:workspace-collapsed") === "1"); } catch { /* Storage may be unavailable. */ }
    });
  }, []);
  const userId = user?.id;
  const orgId = org?.id;
  useEffect(() => {
    if (!isAuthenticated || !userId || !orgId) return;
    let active = true;
    void askApi.listConversations("", 8).then(items => { if (active) setRecent({ userId, orgId, items }); }).catch(() => undefined);
    return () => { active = false; };
  }, [isAuthenticated, userId, orgId]);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    panel.current?.querySelector<HTMLElement>("button")?.focus();
    const handle = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
      if (event.key === "Tab") {
        const controls = [...(panel.current?.querySelectorAll<HTMLElement>("a, button, input") ?? [])];
        if (event.shiftKey && document.activeElement === controls[0]) { event.preventDefault(); controls.at(-1)?.focus(); }
        else if (!event.shiftKey && document.activeElement === controls.at(-1)) { event.preventDefault(); controls[0]?.focus(); }
      }
    };
    document.addEventListener("keydown", handle);
    return () => { document.removeEventListener("keydown", handle); previous?.focus(); };
  }, [open, close]);
  const items = recent?.userId === user?.id && recent?.orgId === org?.id ? recent?.items ?? [] : [];
  const toggleCollapsed = () => setCollapsed(value => {
    try { window.localStorage.setItem("agroverse:workspace-collapsed", value ? "0" : "1"); } catch { /* Storage may be unavailable. */ }
    return !value;
  });
  const content = (compact: boolean, mobile = false) => <>
    <div className="workspace-sidebar-head">{!compact && <strong>Workspace</strong>}
      <button type="button" onClick={mobile ? close : toggleCollapsed} aria-label={mobile ? "Close workspace navigation" : collapsed ? "Expand sidebar" : "Collapse sidebar"}>
        {mobile ? <X size={19} /> : collapsed ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}
      </button></div>
    <WorkspaceLinks compact={compact} onNavigate={close} />
    {!compact && <div className="workspace-history"><h2>Recent research</h2>
      <label><Search size={15} aria-hidden="true" /><span className="sr-only">Search recent research</span>
        <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search recent" /></label>
      {items.filter(x => x.title.toLowerCase().includes(query.toLowerCase())).slice(0, 8).map(x =>
        <Link key={x.id} href={`/ask?conv=${x.id}`} onClick={close}>{x.title || "Untitled research"}</Link>)}
      {!items.length && <p>Research conversations appear here.</p>}
      {!!items.length && !items.some(x => x.title.toLowerCase().includes(query.toLowerCase())) && <p>No recent conversations match.</p>}
    </div>}
  </>;
  return <>
    <aside className={`workspace-sidebar ${collapsed ? "is-collapsed" : ""}`} aria-label="Workspace sidebar">{content(collapsed)}</aside>
    <div className="workspace-mobile-bar"><button ref={toggle} type="button" onClick={() => setOpen(true)} aria-expanded={open}><Menu size={18} /> Workspace</button></div>
    {open && <><button className="workspace-backdrop" aria-label="Close workspace navigation" onClick={close} />
      <aside ref={panel} className="workspace-mobile-panel" role="dialog" aria-modal="true" aria-label="Workspace navigation">{content(false, true)}</aside></>}
  </>;
}
