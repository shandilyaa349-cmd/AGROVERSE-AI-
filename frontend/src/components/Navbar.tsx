"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Bell,
  Menu,
  Sprout,
  X,
  LogOut,
  ShieldAlert,
  LayoutDashboard,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { apiFetch } from "@/lib/api";
import type { NotificationOut, PaginatedResponse } from "@/lib/types";

const NAV_LINKS = [
  { href: "/categories", label: "Categories" },
  { href: "/products", label: "Products" },
  { href: "/suppliers", label: "Suppliers" },
  { href: "/buyers", label: "Buyers" },
  { href: "/rfqs", label: "RFQs" },
  { href: "/trade-intelligence", label: "Trade Intel" },
  { href: "/outreach", label: "Sales & Outreach" },
  { href: "/ask", label: "ASK" },
];

export function Navbar() {
  const pathname = usePathname();
  const { user, org, role, isAuthenticated, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);

  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    Promise.resolve()
      .then(() =>
        apiFetch<PaginatedResponse<NotificationOut> | NotificationOut[]>(
          "/notifications"
        )
      )
      .then((res) => {
        if (!active) return;
        const items = Array.isArray(res) ? res : res.items || [];
        setUnreadCount(items.filter((n) => !n.is_read).length);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [isAuthenticated, pathname]);

  const displayUnread = isAuthenticated ? unreadCount : 0;

  return (
    <header className="sticky top-0 z-30 border-b border-[#303830] bg-[#101311]/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-6">
          <Link
            href="/"
            onClick={() => setMobileOpen(false)}
            className="flex items-center gap-2 text-base font-semibold tracking-tight text-white"
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-md bg-[#d6a84f]/15 text-[#d6a84f] ring-1 ring-[#d6a84f]/40">
              <Sprout className="h-5 w-5" aria-hidden="true" />
            </span>
            <span>
              AGROVERSE <span className="font-normal text-[#d6a84f]">AI</span>
            </span>
          </Link>

          <nav aria-label="Primary navigation" className="hidden items-center gap-1 lg:flex">
            {NAV_LINKS.map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                    active
                      ? "bg-[#141d2e] text-[#00d084]"
                      : "text-slate-300 hover:bg-[#141d2e] hover:text-white"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
            {isAuthenticated && (
              <>
                <Link
                  href="/inquiries"
                  className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                    pathname.startsWith("/inquiries")
                      ? "bg-[#141d2e] text-[#00d084]"
                      : "text-slate-300 hover:bg-[#141d2e] hover:text-white"
                  }`}
                >
                  Messages
                </Link>
                <Link
                  href="/orders"
                  className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                    pathname.startsWith("/orders")
                      ? "bg-[#141d2e] text-[#00d084]"
                      : "text-slate-300 hover:bg-[#141d2e] hover:text-white"
                  }`}
                >
                  Orders
                </Link>
              </>
            )}
          </nav>
        </div>

        <div className="hidden items-center gap-2.5 lg:flex">
          {isAuthenticated ? (
            <>
              <Link
                href="/notifications"
                aria-label={`Notifications (${displayUnread} unread)`}
                className="relative rounded-lg border border-[#25334d] bg-[#141d2e] p-2 text-slate-200 hover:border-[#00d084]"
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
                  className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-xs font-semibold text-[#f59e0b] hover:bg-amber-500/20"
                >
                  <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                  Moderation
                </Link>
              )}
              <Link
                href="/dashboard"
                className="btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs"
              >
                <LayoutDashboard className="h-3.5 w-3.5 text-[#00d084]" aria-hidden="true" />
                <span className="max-w-[140px] truncate">{org?.name || user?.full_name}</span>
                <span className="rounded bg-[#0a0f1e] px-1.5 py-0.5 text-[10px] uppercase text-[#00d084]">
                  {role}
                </span>
              </Link>
              <button
                type="button"
                onClick={() => void logout()}
                aria-label="Log out"
                className="rounded-lg border border-[#25334d] p-2 text-slate-300 hover:border-rose-400 hover:text-rose-300"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
              </button>
            </>
          ) : (
            <>
              <Link href="/auth/login" className="btn-secondary px-3.5 py-1.5 text-sm">
                Sign In
              </Link>
              <Link href="/auth/register" className="btn-primary px-3.5 py-1.5 text-sm">
                Join Free
              </Link>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen((v) => !v)}
          aria-expanded={mobileOpen}
          aria-label="Toggle navigation menu"
          className="rounded-lg border border-[#25334d] bg-[#141d2e] p-2 text-slate-200 lg:hidden"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {mobileOpen && (
        <div className="border-t border-[#25334d] bg-[#141d2e] px-4 py-4 lg:hidden">
          <nav aria-label="Mobile navigation" className="grid gap-1.5">
            {NAV_LINKS.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className="rounded-lg px-3 py-2 text-sm font-medium text-slate-200 hover:bg-[#1b273d]"
              >
                {item.label}
              </Link>
            ))}
            {isAuthenticated ? (
              <>
                <Link href="/dashboard" onClick={() => setMobileOpen(false)} className="rounded-lg px-3 py-2 text-sm font-medium text-[#00d084] hover:bg-[#1b273d]">
                  Dashboard ({role})
                </Link>
                <Link href="/inquiries" onClick={() => setMobileOpen(false)} className="rounded-lg px-3 py-2 text-sm font-medium text-slate-200 hover:bg-[#1b273d]">
                  Inquiries & Messages
                </Link>
                <Link href="/orders" onClick={() => setMobileOpen(false)} className="rounded-lg px-3 py-2 text-sm font-medium text-slate-200 hover:bg-[#1b273d]">
                  Agreed Orders & Shipments
                </Link>
                <Link href="/verification" onClick={() => setMobileOpen(false)} className="rounded-lg px-3 py-2 text-sm font-medium text-slate-200 hover:bg-[#1b273d]">
                  Verification & Compliance
                </Link>
                <Link href="/notifications" onClick={() => setMobileOpen(false)} className="rounded-lg px-3 py-2 text-sm font-medium text-slate-200 hover:bg-[#1b273d]">
                  Notifications ({displayUnread})
                </Link>
                {(role === "admin" || role === "moderator") && (
                  <Link href="/admin" onClick={() => setMobileOpen(false)} className="rounded-lg px-3 py-2 text-sm font-medium text-[#f59e0b] hover:bg-[#1b273d]">
                    Admin Moderation
                  </Link>
                )}
                <Link href="/privacy" onClick={() => setMobileOpen(false)} className="rounded-lg px-3 py-2 text-sm font-medium text-slate-200 hover:bg-[#1b273d]">
                  Privacy & Data Requests
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setMobileOpen(false);
                    void logout();
                  }}
                  className="mt-2 w-full rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-left text-sm font-medium text-rose-200"
                >
                  Log out
                </button>
              </>
            ) : (
              <div className="mt-2 grid grid-cols-2 gap-2">
                <Link href="/auth/login" onClick={() => setMobileOpen(false)} className="btn-secondary px-3 py-2 text-center text-sm">
                  Sign In
                </Link>
                <Link href="/auth/register" onClick={() => setMobileOpen(false)} className="btn-primary px-3 py-2 text-center text-sm">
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
