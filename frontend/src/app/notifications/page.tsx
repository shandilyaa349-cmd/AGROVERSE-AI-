"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Bell, CheckCheck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { NotificationOut, PaginatedResponse } from "@/lib/types";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { useI18n } from "@/components/LocaleProvider";
import { formatDate } from "@/lib/i18n";

export default function NotificationsPage() {
  const { locale, time_zone } = useI18n();
  const { isAuthenticated, loading: authLoading } = useAuth();
  const [items, setItems] = useState<NotificationOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [busy, setBusy] = useState(false);

  const loadNotifications = useCallback(async () => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const res = await apiFetch<PaginatedResponse<NotificationOut> | NotificationOut[]>(
        "/notifications"
      );
      setItems(Array.isArray(res) ? res : res.items || []);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, authLoading]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadNotifications();
    });
    return () => {
      active = false;
    };
  }, [loadNotifications]);

  const markRead = async (id: string) => {
    if (busy) return;
    setBusy(true);
    try {
      await apiFetch(`/notifications/${id}/read`, { method: "POST" });
      setItems((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
    } catch (err) {
      setError(err);
    } finally { setBusy(false); }
  };

  const markAllRead = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await apiFetch("/notifications/read-all", { method: "POST" });
      setItems((prev) => prev.map((n) => ({ ...n, is_read: true })));
    } catch (err) {
      setError(err);
    } finally { setBusy(false); }
  };

  if (authLoading) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <Bell className="mx-auto h-10 w-10 text-brand" />
          <h1 className="mt-3 text-2xl font-bold text-ink">In-App Notifications</h1>
          <p className="mt-2 text-sm text-muted">
            Sign in to view RFQ, quotation, inquiry, and compliance status alerts.
          </p>
          <Link href="/auth/login" className="btn-primary mt-5 inline-block min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink">In-App Notifications</h1>
          <p className="mt-1 text-xs text-muted">
            Account updates for RFQs, quotes, inquiry replies and verification reviews.
          </p>
        </div>
        {items.some((n) => !n.is_read) && (
          <button
            type="button"
            disabled={busy}
            onClick={() => void markAllRead()}
            className="btn-secondary inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1.5 px-3 py-1.5 text-xs"
          >
            <CheckCheck className="h-3.5 w-3.5 text-brand" /> Mark All Read
          </button>
        )}
      </div>

      <div className="mt-4 flex gap-2" aria-label="Notification filter">
        <button type="button" className={unreadOnly ? "btn-secondary px-3 py-2" : "btn-primary px-3 py-2"} aria-pressed={!unreadOnly} onClick={() => setUnreadOnly(false)}>All</button>
        <button type="button" className={unreadOnly ? "btn-primary px-3 py-2" : "btn-secondary px-3 py-2"} aria-pressed={unreadOnly} onClick={() => setUnreadOnly(true)}>
          Unread ({items.filter(n => !n.is_read).length})</button>
      </div>

      {error ? (
        <div className="mt-4">
          <ErrorBanner error={error} onRetry={() => void loadNotifications()} />
        </div>
      ) : null}

      <div className="mt-6 space-y-3">
        {loading ? (
          <LoadingSkeleton rows={3} />
        ) : items.filter(n => !unreadOnly || !n.is_read).length === 0 ? (
          <EmptyState
            title="You are all caught up"
            description={unreadOnly ? "There are no unread notifications." : "No notifications have been delivered to your account yet."}
          />
        ) : (
          items.filter(n => !unreadOnly || !n.is_read).map((n) => (
            <div
              key={n.id}
              className={`panel flex flex-wrap items-center justify-between gap-3 p-4 text-xs ${
                n.is_read ? "opacity-75" : "border-[#00d084]/45 bg-[#00d084]/10"
              }`}
            >
              <div>
                <p className="font-semibold text-ink">{n.title}</p>
                <span className="text-muted">{n.is_read ? "Read" : "Unread"}</span>
                <p className="mt-0.5 text-muted">{n.body}</p>
                {n.translation_language && <details><summary>Original content</summary>
                  <p>{n.original_title}</p><p>{n.original_body}</p></details>}
                <p className="mt-1 text-[11px] text-muted">
                  {formatDate(n.created_at, locale, time_zone)} · {time_zone}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {n.link_url && (
                  <Link
                    href={n.link_url.replace(/^\/inquiries\/([\da-f-]{36})$/i, "/inquiries?thread=$1")}
                    className="btn-secondary min-h-[44px] sm:min-h-[32px] px-2.5 py-1 text-xs"
                  >
                    Open
                  </Link>
                )}
                {!n.is_read && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void markRead(n.id)}
                    className="btn-primary min-h-[44px] sm:min-h-[32px] px-2.5 py-1 text-xs"
                  >
                    Mark Read
                  </button>
                )}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
