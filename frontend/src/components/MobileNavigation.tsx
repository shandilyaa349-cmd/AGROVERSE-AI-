"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { BarChart3, Bell, Bookmark, ClipboardList, Home, LayoutGrid, LogOut, Menu, MessageSquare, Package, Search, Settings, Store, X } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { InstallAppButton } from "@/components/PwaProvider";
import { LanguagePicker, useI18n } from "@/components/LocaleProvider";

const primary = [
  { href: "/", label: "Home", icon: Home },
  { href: "/products", label: "Marketplace", icon: Store },
  { href: "/ask", label: "ASK AI", icon: MessageSquare },
  { href: "/rfqs", label: "RFQs", icon: ClipboardList },
];

export function MobileNavigation() {
  const { t, label: translateLabel } = useI18n();
  const path = usePathname();
  const { isAuthenticated, role, logout } = useAuth();
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [moreOpen, setMoreOpen] = useState(false);
  const active = (href: string) => href === "/" ? path === "/" : path === href || path.startsWith(href + "/");
  const close = () => dialog.current?.close();
  useEffect(() => { dialog.current?.close(); }, [path]);
  const secondary = [
    { href: "/features", label: "Platform features", icon: LayoutGrid },
    { href: "/solutions/buyers", label: "Buyer solutions", icon: Search },
    { href: "/solutions/suppliers", label: "Supplier solutions", icon: Store },
    { href: "/categories", label: "Categories", icon: LayoutGrid },
    { href: "/suppliers", label: "Suppliers", icon: Store },
    { href: "/buyers", label: "Buyers", icon: Search },
    { href: "/trade-intelligence", label: "Trade Intelligence", icon: Search },
    { href: "/help", label: "Help center", icon: MessageSquare },
    { href: "/contact", label: "Contact support", icon: MessageSquare },
    { href: "/about", label: "About", icon: MessageSquare },
    ...(isAuthenticated ? [
      { href: "/dashboard", label: "Dashboard", icon: LayoutGrid },
      { href: "/business-intelligence", label: "Business Intelligence", icon: BarChart3 },
      { href: "/orders", label: "Orders", icon: Package },
      { href: "/shortlist", label: "Shortlist", icon: Bookmark },
      { href: "/sourcing", label: "Sourcing recommendations", icon: Search },
      { href: "/inquiries", label: "Messages", icon: MessageSquare },
      { href: "/verification", label: "Verification", icon: ClipboardList },
      { href: "/approvals", label: "Approvals", icon: ClipboardList },
      { href: "/outreach", label: "Outreach", icon: MessageSquare },
      { href: "/privacy", label: "Privacy", icon: Settings },
      { href: "/notifications", label: "Notifications", icon: Bell },
      { href: "/settings", label: "Settings", icon: Settings },
      ...(role === "admin" || role === "moderator" ? [{ href: "/admin", label: "Admin", icon: Settings }] : []),
    ] : [
      { href: "/auth/login", label: "Sign in", icon: LogOut },
      { href: "/auth/register", label: "Join free", icon: Home },
    ]),
  ];
  return <>
    <nav className="mobile-bottom-nav" aria-label="Mobile primary navigation">
      {primary.map(({ href, label, icon: Icon }) => <Link key={href} href={href} prefetch={false} aria-current={active(href) ? "page" : undefined}>
        <Icon size={20} strokeWidth={active(href) ? 2.25 : 1.75} aria-hidden="true" /><span>{translateLabel(label)}</span>
      </Link>)}
      <button ref={trigger} type="button" aria-haspopup="dialog" aria-expanded={moreOpen} onClick={() => { setMoreOpen(true); dialog.current?.showModal(); }}
        aria-current={!primary.some(item => active(item.href)) ? "page" : undefined}>
        <Menu size={20} strokeWidth={!primary.some(item => active(item.href)) ? 2.25 : 1.75} aria-hidden="true" /><span>{t("More")}</span>
      </button>
    </nav>
    <dialog ref={dialog} className="mobile-more-dialog" aria-labelledby="mobile-more-title"
      onClose={() => { setMoreOpen(false); trigger.current?.focus(); }} onClick={e => { if (e.target === e.currentTarget) close(); }}>
      <div className="mobile-more-content">
        <header><h2 id="mobile-more-title">More from AGROVERSE</h2><button type="button" aria-label="Close more menu" onClick={close}><X size={20} aria-hidden="true" /></button></header>
        <nav aria-label="More mobile navigation">{secondary.map(({ href, label, icon: Icon }) =>
          <Link key={href} href={href} prefetch={false} aria-current={active(href) ? "page" : undefined} onClick={close}>
            <Icon size={20} strokeWidth={active(href) ? 2.25 : 1.75} aria-hidden="true" />{translateLabel(label)}
          </Link>)}</nav>
        <LanguagePicker /><InstallAppButton />
        {isAuthenticated && <button className="mobile-more-logout" type="button" onClick={() => { close(); void logout(); }}><LogOut size={16} aria-hidden="true" /> Sign out</button>}
      </div>
    </dialog>
  </>;
}
