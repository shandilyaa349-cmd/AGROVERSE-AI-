"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Bell, CheckCheck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { NotificationOut, PaginatedResponse } from "@/lib/types";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";

export default function NotificationsPage() {
  const { isAuthenticated } = useAuth();
  const [items, setItems] = useState<NotificationOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const loadNotifications = useCallback(async () => {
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
  }, [isAuthenticated]);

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
    try {
      await apiFetch(`/notifications/${id}/read`, { method: "POST" });
      setItems((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
    } catch (err) {
      setError(err);
    }
  };

  const markAllRead = async () => {
    try {
      await apiFetch("/notifications/read-all", { method: "POST" });
      setItems((prev) => prev.map((n) => ({ ...n, is_read: true })));
    } catch (err) {
      setError(err);
    }
  };

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <Bell className="mx-auto h-10 w-10 text-[#00d084]" />
          <h1 className="mt-3 text-2xl font-bold text-white">In-App Notifications</h1>
          <p className="mt-2 text-sm text-slate-300">
            Sign in to view RFQ, quotation, inquiry, and compliance status alerts.
          </p>
          <Link href="/auth/login" className="btn-primary mt-5 inline-block px-4 py-2 text-xs">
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
          <h1 className="text-2xl font-bold text-white">In-App Notifications</h1>
          <p className="mt-1 text-xs text-slate-400">
            Real-time alerts for RFQs, quotes, inquiry replies, and verification reviews.
          </p>
        </div>
        {items.some((n) => !n.is_read) && (
          <button
            type="button"
            onClick={() => void markAllRead()}
            className="btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs"
          >
            <CheckCheck className="h-3.5 w-3.5 text-[#00d084]" /> Mark All Read
          </button>
        )}
      </div>

      {error ? <div className="mt-4"><ErrorBanner error={error} /></div> : null}

      <div className="mt-6 space-y-3">
        {loading ? (
          <LoadingSkeleton rows={3} />
        ) : items.length === 0 ? (
          <EmptyState
            title="You are all caught up"
            description="No notifications have been delivered to your account yet."
          />
        ) : (
          items.map((n) => (
            <div
              key={n.id}
              className={`panel flex flex-wrap items-center justify-between gap-3 p-4 text-xs ${
                n.is_read ? "opacity-75" : "border-[#00d084]/40"
              }`}
            >
              <div>
                <p className="font-semibold text-white">{n.title}</p>
                <p className="mt-0.5 text-slate-300">{n.body}</p>
                <p className="mt-1 text-[11px] text-slate-500">
                  {new Date(n.created_at).toLocaleString()}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {n.link_url && (
                  <Link href={n.link_url} className="btn-secondary px-2.5 py-1 text-xs">
                    Open
                  </Link>
                )}
                {!n.is_read && (
                  <button
                    type="button"
                    onClick={() => void markRead(n.id)}
                    className="btn-primary px-2.5 py-1 text-xs"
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
