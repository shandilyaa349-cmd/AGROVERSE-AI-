"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Bell,
  ChevronDown,
  LayoutDashboard,
  LogOut,
  Menu,
  Search,
  ShieldAlert,
  X,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { apiFetch, buildQueryString } from "@/lib/api";
import { AG_CATEGORIES } from "@/lib/constants";
import type { HsSuggestionOut, InquiryOut, NotificationOut, PaginatedResponse } from "@/lib/types";
import { mapHsToCategorySlug } from "./HsSuggestInput";
import { ThemePicker } from "./ThemeProvider";
import { BrandMark } from "./BrandMark";
import { LanguagePicker, useI18n } from "./LocaleProvider";

const PRIMARY_LINKS = [
  { href: "/products", label: "Marketplace" },
  { href: "/buyers", label: "Buyers" },
  { href: "/suppliers", label: "Suppliers" },
  { href: "/trade-intelligence", label: "Trade Intelligence" },
  { href: "/ask", label: "ASK AI" },
];

const MORE_LINKS = [
  { href: "/features", label: "Platform features" },
  { href: "/categories", label: "Commodity categories" },
  { href: "/rfqs", label: "Buying leads & RFQs" },
  { href: "/outreach", label: "Sales & Outreach" },
];

export function Navbar() {
  const { t, label } = useI18n();
  const pathname = usePathname();
  const router = useRouter();
  const { user, org, role, isAuthenticated, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [workspacesOpen, setWorkspacesOpen] = useState(false);
  const [searchScope, setSearchScope] = useState<"products" | "suppliers" | "rfqs">("products");
  const [searchQuery, setSearchQuery] = useState("");
  const [headerSearchOpen, setHeaderSearchOpen] = useState(false);
  const [hsSuggestions, setHsSuggestions] = useState<HsSuggestionOut[]>([]);
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);

  const menuToggle = useRef<HTMLButtonElement>(null);
  const workspacesRef = useRef<HTMLDivElement>(null);
  const moreToggleRef = useRef<HTMLButtonElement>(null);
  const searchBoxRef = useRef<HTMLDivElement>(null);
  const searchToggleRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setWorkspacesOpen(false);
        if (workspacesOpen) moreToggleRef.current?.focus();
        setSuggestionsOpen(false);
        setHeaderSearchOpen(false);
        if (mobileOpen) {
          setMobileOpen(false);
          menuToggle.current?.focus();
        }
      }
    };
    const onClickOutside = (event: MouseEvent) => {
      const target = event.target as Node;
      if (workspacesRef.current && !workspacesRef.current.contains(target)) {
        setWorkspacesOpen(false);
      }
      if (searchBoxRef.current && !searchBoxRef.current.contains(target)) {
        setSuggestionsOpen(false);
        if (!searchToggleRef.current?.contains(target)) setHeaderSearchOpen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onClickOutside);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onClickOutside);
    };
  }, [mobileOpen, workspacesOpen]);

  useEffect(() => {
    const trimmed = searchQuery.trim();
    if (trimmed.length < 2) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      apiFetch<HsSuggestionOut[]>(
        `/trade-ai/taxonomy/suggest-hs${buildQueryString({ q: trimmed, limit: 5 })}`,
        { auth: false, signal: controller.signal }
      )
        .then((res) => {
          if (!controller.signal.aborted && Array.isArray(res)) {
            setHsSuggestions(res);
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setHsSuggestions([]);
          }
        });
    }, 220);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [searchQuery]);

  const [unreadCount, setUnreadCount] = useState(0);
  const [unreadMessagesCount, setUnreadMessagesCount] = useState(0);

  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    Promise.resolve()
      .then(() =>
        Promise.all([
          apiFetch<PaginatedResponse<NotificationOut> | NotificationOut[]>("/notifications").catch(
            () => []
          ),
          apiFetch<PaginatedResponse<InquiryOut> | InquiryOut[]>("/inquiries").catch(() => []),
        ])
      )
      .then(([notifRes, inqRes]) => {
        if (!active) return;
        const notifItems = Array.isArray(notifRes) ? notifRes : notifRes.items || [];
        setUnreadCount(notifItems.filter((n) => !n.is_read).length);
        const inqItems = Array.isArray(inqRes) ? inqRes : inqRes.items || [];
        setUnreadMessagesCount(inqItems.reduce((sum, t) => sum + (t.unread_count ?? 0), 0));
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [isAuthenticated, pathname]);

  const displayUnread = isAuthenticated ? unreadCount : 0;
  const displayUnreadMessages = isAuthenticated ? unreadMessagesCount : 0;

  const matchingCategories =
    searchQuery.trim().length >= 2
      ? AG_CATEGORIES.filter(
          (c) =>
            c.name.toLowerCase().includes(searchQuery.trim().toLowerCase()) ||
            c.examples.toLowerCase().includes(searchQuery.trim().toLowerCase())
        ).slice(0, 3)
      : [];

  const handleHeaderSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setSuggestionsOpen(false);
    setHeaderSearchOpen(false);
    const trimmed = searchQuery.trim();
    const qs = trimmed ? `?q=${encodeURIComponent(trimmed)}` : "";
    router.push(`/${searchScope}${qs}`);
  };

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-canvas/95 backdrop-blur-md compact-header">
      {/* Top Bar: Brand + Scoped Search + Member Actions */}
      <div className="header-main mx-auto flex max-w-[1440px] items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        <Link
          href="/"
          onClick={() => setMobileOpen(false)}
          className="header-brand flex shrink-0 items-center gap-2 text-base font-semibold tracking-tight text-ink"
        >
          <BrandMark size={36} />
          <span>
            AGROVERSE <span className="font-semibold text-brand">AI</span>
          </span>
        </Link>

        {/* Scoped Global Search Bar (Desktop & Tablet) */}
        {pathname !== "/" && (
          <button ref={searchToggleRef} type="button" aria-label="Open marketplace search" aria-expanded={headerSearchOpen}
            onClick={() => setHeaderSearchOpen((open) => !open)} className="header-search-toggle hidden">
            <Search className="h-5 w-5" aria-hidden="true" />
          </button>
        )}
        <div ref={searchBoxRef} className={`header-search relative hidden max-w-xl flex-1 ${pathname === "/" ? "" : "md:block"} ${headerSearchOpen ? "is-open" : ""}`}>
          <form
            onSubmit={handleHeaderSearch}
            role="search"
            aria-label="Global marketplace search"
            className="flex items-center rounded-lg border border-line bg-paper p-1 focus-within:border-[#00d084]"
          >
            <select
              aria-label="Search scope"
              value={searchScope}
              onChange={(e) =>
                setSearchScope(e.target.value as "products" | "suppliers" | "rfqs")
              }
              className="rounded-md border-0 bg-paper px-2.5 py-1.5 text-xs font-semibold text-ink focus-visible:outline-none"
            >
              <option value="products">{t("Products")}</option>
              <option value="suppliers">{t("Suppliers")}</option>
              <option value="rfqs">Buying Leads</option>
            </select>
            <span className="mx-1 h-4 w-px bg-line" aria-hidden="true" />
            <div className="relative flex flex-1 items-center">
              <Search className="pointer-events-none ml-2 h-3.5 w-3.5 shrink-0 text-muted" aria-hidden="true" />
              <input
                type="search"
                maxLength={140}
                value={searchQuery}
                onChange={(e) => {
                  const val = e.target.value;
                  setSearchQuery(val);
                  if (val.trim().length < 2) {
                    setHsSuggestions([]);
                    setSuggestionsOpen(false);
                  } else {
                    setSuggestionsOpen(true);
                  }
                }}
                onFocus={() => {
                  if (searchQuery.trim().length >= 2) setSuggestionsOpen(true);
                }}
                aria-label="Search agricultural products, HS codes, suppliers, or buying leads"
                placeholder="Search basmati, turmeric, HS 1006, supplier..."
                className="w-full bg-transparent px-2 py-1.5 text-xs text-ink placeholder:text-muted focus-visible:outline-none"
              />
            </div>
            <button
              type="submit"
              className="btn-primary min-h-[44px] sm:min-h-[34px] px-3.5 py-1 text-xs"
            >
              {t("Search")}
            </button>
          </form>

          {suggestionsOpen && (matchingCategories.length > 0 || hsSuggestions.length > 0) && (
            <div className="absolute left-0 right-0 z-50 mt-1 rounded-xl border border-line bg-paper p-2 shadow-2xl">
              {matchingCategories.length > 0 && (
                <div className="mb-1.5">
                  <p className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-muted">
                    Matching Categories
                  </p>
                  {matchingCategories.map((cat) => (
                    <Link
                      key={cat.slug}
                      href={`/${searchScope === "rfqs" ? "rfqs" : "products"}?category=${cat.slug}`}
                      onClick={() => setSuggestionsOpen(false)}
                      className="flex items-center justify-between rounded-md px-2 py-1.5 text-xs text-ink hover:bg-elevated"
                    >
                      <span className="font-medium">{cat.name}</span>
                      <span className="font-mono text-[11px] text-brand">
                        HS {cat.hsPrefixes[0]}
                      </span>
                    </Link>
                  ))}
                </div>
              )}
              {hsSuggestions.length > 0 && (
                <div>
                  <p className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-muted">
                    Live HS Code Suggestions
                  </p>
                  {hsSuggestions.map((s) => {
                    const targetRoute =
                      searchScope === "rfqs"
                        ? `/rfqs?hs_code=${encodeURIComponent(s.hs_code)}`
                        : searchScope === "suppliers"
                          ? `/suppliers?category=${encodeURIComponent(mapHsToCategorySlug(s.hs_code) || "")}&q=${encodeURIComponent(s.keyword || searchQuery.trim())}`
                          : `/products?hs_code=${encodeURIComponent(s.hs_code)}`;
                    return (
                      <Link
                        key={`${s.hs_code}-${s.description}`}
                        href={targetRoute}
                        onClick={() => setSuggestionsOpen(false)}
                        className="flex items-center justify-between gap-2 rounded-md px-2 py-1.5 text-xs text-ink hover:bg-elevated"
                      >
                        <span className="truncate">{s.description}</span>
                        <span className="shrink-0 rounded border border-[#00d084]/35 bg-[#00d084]/12 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-brand">
                          HS {s.hs_code}
                        </span>
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="header-account hidden items-center gap-2 lg:flex">
          {isAuthenticated ? (
            <>
              <Link
                href="/notifications"
                aria-label={`Notifications (${displayUnread} unread)`}
                className="relative inline-flex min-h-[38px] min-w-[38px] items-center justify-center rounded-lg border border-line bg-elevated p-2 text-ink hover:border-[#00d084]"
              >
                <Bell className="h-4 w-4" aria-hidden="true" />
                {displayUnread > 0 && (
                  <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-[#f59e0b] px-1 text-[10px] font-bold text-[#0a0f1e]">
                    {displayUnread}
                  </span>
                )}
              </Link>
              {(role === "admin" || role === "moderator") && (
                <Link
                  href="/admin"
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-[#f59e0b]/40 bg-[#f59e0b]/12 px-2.5 py-1.5 text-xs font-semibold text-warning hover:bg-[#f59e0b]/20"
                >
                  <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                  Moderation
                </Link>
              )}
              <Link
                href="/dashboard"
                className="btn-secondary min-h-[38px] inline-flex items-center gap-1.5 px-3 py-1 text-xs"
              >
                <LayoutDashboard className="h-3.5 w-3.5 text-brand" aria-hidden="true" />
                <span className="max-w-[130px] truncate">{org?.name || user?.full_name}</span>
                <span className="rounded border border-[#00d084]/35 bg-[#00d084]/12 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-brand">
                  {org?.org_type === "both" ? "buyer+supplier" : role}
                </span>
              </Link>
              <button
                type="button"
                onClick={() => void logout()}
                aria-label="Log out"
                className="inline-flex min-h-[38px] min-w-[38px] items-center justify-center rounded-lg border border-line bg-elevated p-2 text-muted hover:border-rose-400 hover:text-danger"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
              </button>
            </>
          ) : (
            <>
              <Link href="/auth/login" className="btn-secondary min-h-[38px] px-3.5 py-1.5 text-xs">
                {t("Sign in")}
              </Link>
              <Link href="/auth/register" className="btn-primary min-h-[38px] px-3.5 py-1.5 text-xs">
                {t("Join free")}
              </Link>
            </>
          )}
        </div>

        <div className="ml-auto hidden items-center gap-2 md:flex lg:hidden">
          {isAuthenticated ? (
            <Link href="/dashboard" className="btn-secondary px-4 py-2 text-sm">Workspace</Link>
          ) : (
            <>
              <Link href="/auth/login" className="btn-secondary px-4 py-2 text-sm">{t("Sign in")}</Link>
              <Link href="/auth/register" className="btn-primary px-4 py-2 text-sm">{t("Join free")}</Link>
            </>
          )}
        </div>
        <LanguagePicker />
        <div className="header-theme"><ThemePicker compact /></div>
        <button
          type="button"
          onClick={() => setMobileOpen((v) => !v)}
          ref={menuToggle}
          aria-controls={mobileOpen ? "mobile-navigation" : undefined}
          aria-expanded={mobileOpen}
          aria-label="Toggle navigation menu"
          className="mobile-menu-toggle inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg border border-line bg-elevated p-2 text-ink lg:hidden"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      <nav aria-label="Marketplace navigation" className="tablet-nav md:flex lg:hidden">
        {[...PRIMARY_LINKS, ...MORE_LINKS].map((item) => (
          <Link key={item.href} href={item.href} aria-current={pathname === item.href ? "page" : undefined}>
            {label(item.label)}
          </Link>
        ))}
      </nav>

      <div className="header-secondary hidden lg:block">
        <div className="header-secondary-inner mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-4 py-1.5 sm:px-6">
          <nav aria-label="Primary navigation" className="primary-site-nav">
            {PRIMARY_LINKS.map((item) => (
              <Link key={item.href} href={item.href}
                aria-current={pathname === item.href || pathname.startsWith(item.href + "/") ? "page" : undefined}>
                {label(item.label)}
              </Link>
            ))}
            <div ref={workspacesRef} className="relative">
              <button ref={moreToggleRef} type="button" className="site-more-button" aria-expanded={workspacesOpen}
                aria-controls="more-navigation" onClick={() => setWorkspacesOpen((open) => !open)}>
                {t("More")} <ChevronDown size={16} aria-hidden="true" />
              </button>
              {workspacesOpen && (
                <nav id="more-navigation" aria-label="More navigation" className="site-more-menu">
                  {[...MORE_LINKS, ...(isAuthenticated ? [
                    { href: "/shortlist", label: "Shortlist" },
                    { href: "/inquiries", label: "Messages" },
                    { href: "/orders", label: "Orders & shipments" },
                    { href: "/verification", label: "Verification" },
                    { href: "/privacy", label: "Privacy requests" },
                  ] : [])].map((item) => (
                    <Link key={item.href} href={item.href} onClick={() => setWorkspacesOpen(false)}>
                      {label(item.label)}{item.href === "/inquiries" && displayUnreadMessages > 0 ? " (" + displayUnreadMessages + ")" : ""}
                    </Link>
                  ))}
                </nav>
              )}
            </div>
          </nav>
          <Link href="/rfqs?compose=1" className="site-rfq-link">{t("Post RFQ")}</Link>
        </div>
      </div>

      {/* Mobile Navigation Drawer */}
      {mobileOpen && (
        <div
          id="mobile-navigation"
          className="max-h-[calc(100dvh-65px)] overflow-y-auto overscroll-contain border-t border-line bg-paper px-4 py-4 lg:hidden"
        >
          <form onSubmit={handleHeaderSearch} className="mb-3 flex gap-1.5">
            <select
              aria-label="Mobile search scope"
              value={searchScope}
              onChange={(e) =>
                setSearchScope(e.target.value as "products" | "suppliers" | "rfqs")
              }
              className="rounded-md border border-line bg-canvas px-2 py-2 text-xs font-medium text-ink"
            >
              <option value="products">Products</option>
              <option value="suppliers">Suppliers</option>
              <option value="rfqs">Leads</option>
            </select>
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              aria-label="Search marketplace"
              placeholder="Search rice, spices, HS…"
              className="input-dark flex-1 text-xs"
            />
            <button type="submit" className="btn-primary min-h-[44px] px-3 py-1.5 text-xs">
              Go
            </button>
          </form>

          <nav aria-label="Mobile navigation" className="grid gap-1">
            <Link href="/rfqs?compose=1" onClick={() => setMobileOpen(false)} className="mobile-rfq-link">Post an RFQ</Link>
            {[...PRIMARY_LINKS, ...MORE_LINKS].map((item) => (
              <Link key={item.href} href={item.href} onClick={() => setMobileOpen(false)}
                aria-current={pathname === item.href ? "page" : undefined}
                className="mobile-site-link">
                {item.label}
              </Link>
            ))}
            {isAuthenticated ? (
              <>
                <p className="px-2 pt-2 text-[10px] font-semibold uppercase tracking-wider text-muted">
                  Organization
                </p>
                <Link
                  href="/dashboard"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-[44px] items-center rounded-lg px-3 py-2 text-sm font-semibold text-brand hover:bg-elevated"
                >
                  Dashboard ({org?.org_type === "both" ? "buyer+supplier" : role})
                </Link>
                <Link
                  href="/shortlist"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-[44px] items-center rounded-lg px-3 py-2 text-sm font-medium text-ink hover:bg-elevated"
                >
                  Shortlist &amp; Favorites
                </Link>
                <Link
                  href="/inquiries"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-[44px] items-center rounded-lg px-3 py-2 text-sm font-medium text-ink hover:bg-elevated"
                >
                  Inquiries &amp; Messages {displayUnreadMessages > 0 ? `(${displayUnreadMessages})` : ""}
                </Link>
                <Link
                  href="/orders"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-[44px] items-center rounded-lg px-3 py-2 text-sm font-medium text-ink hover:bg-elevated"
                >
                  Agreed Orders &amp; Shipments
                </Link>
                <Link
                  href="/verification"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-[44px] items-center rounded-lg px-3 py-2 text-sm font-medium text-ink hover:bg-elevated"
                >
                  Verification &amp; Compliance
                </Link>
                <Link
                  href="/notifications"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-[44px] items-center rounded-lg px-3 py-2 text-sm font-medium text-ink hover:bg-elevated"
                >
                  Notifications ({displayUnread})
                </Link>
                {(role === "admin" || role === "moderator") && (
                  <Link
                    href="/admin"
                    onClick={() => setMobileOpen(false)}
                    className="flex min-h-[44px] items-center rounded-lg px-3 py-2 text-sm font-medium text-warning hover:bg-elevated"
                  >
                    Admin Moderation
                  </Link>
                )}
                <Link
                  href="/privacy"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-[44px] items-center rounded-lg px-3 py-2 text-sm font-medium text-ink hover:bg-elevated"
                >
                  Privacy &amp; Data Requests
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setMobileOpen(false);
                    void logout();
                  }}
                  className="mt-2 min-h-[44px] w-full rounded-lg border border-rose-500/40 bg-rose-950/60 px-3 py-2 text-left text-sm font-semibold text-rose-100 hover:bg-rose-900/60"
                >
                  Log out
                </button>
              </>
            ) : (
              <div className="mt-3 grid grid-cols-2 gap-2">
                <Link
                  href="/auth/login"
                  onClick={() => setMobileOpen(false)}
                  className="btn-secondary min-h-[44px] px-3 py-2 text-center text-sm"
                >
                  Sign In
                </Link>
                <Link
                  href="/auth/register"
                  onClick={() => setMobileOpen(false)}
                  className="btn-primary min-h-[44px] px-3 py-2 text-center text-sm"
                >
                  Join Free
                </Link>
              </div>
            )}
          </nav>
        </div>
      )}
    </header>
  );
}
