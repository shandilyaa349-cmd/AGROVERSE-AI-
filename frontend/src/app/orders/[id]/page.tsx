"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Truck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { OrderOut } from "@/lib/types";
import { ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { TrustBoundaryNotice } from "@/components/TrustBoundaryNotice";
import { OrderWorkflowPanel } from "@/components/OrderWorkflowPanel";

export default function OrderDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { isAuthenticated, loading: authLoading } = useAuth();
  const [order, setOrder] = useState<OrderOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadOrder = useCallback(async () => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const res = await apiFetch<OrderOut>(`/orders/${encodeURIComponent(id)}`);
      setOrder(res);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [id, isAuthenticated, authLoading]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadOrder();
    });
    return () => {
      active = false;
    };
  }, [loadOrder]);

  if (authLoading || loading) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <Truck className="mx-auto h-10 w-10 text-brand" />
          <h1 className="mt-3 text-2xl font-bold text-ink">Agreed Order Record</h1>
          <p className="mt-2 text-sm text-muted">
            Sign in to view this agreed trade order record and export-import document checklist.
          </p>
          <Link
            href={`/auth/login?next=${encodeURIComponent(`/orders/${id}`)}`}
            className="btn-primary mt-5 inline-block min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs"
          >
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  if (error && !order) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-8">
        <Link href="/orders" className="mb-4 inline-flex items-center gap-1.5 text-xs text-brand hover:underline">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Orders
        </Link>
        <ErrorBanner error={error} onRetry={() => void loadOrder()} />
      </div>
    );
  }

  if (!order) return null;

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <Link href="/orders" className="inline-flex items-center gap-1.5 text-xs text-brand hover:underline">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to All Orders
      </Link>

      {notice && (
        <div className="mt-4 rounded-lg border border-[#00d084]/40 bg-[#00d084]/12 px-4 py-2 text-xs font-medium text-brand">
          {notice}
        </div>
      )}
      {error ? (
        <div className="mt-4">
          <ErrorBanner error={error} />
        </div>
      ) : null}

      <div className="mt-4">
        <OrderWorkflowPanel
          order={order}
          onUpdated={() => void loadOrder()}
          onNotice={(m) => {
            setError(null);
            setNotice(m);
          }}
          onError={(e) => setError(e)}
        />
      </div>

      <div className="mt-4">
        <TrustBoundaryNotice title="Trade execution boundary">
          {order.disclaimer ||
            "This agreed order records accepted commercial terms only. Live payment processing, escrow, customs filing, and carrier tracking are not connected."}
        </TrustBoundaryNotice>
      </div>
    </div>
  );
}
