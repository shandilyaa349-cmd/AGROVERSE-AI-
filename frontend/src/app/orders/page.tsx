"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Truck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/components/LocaleProvider";
import type { OrderOut, PaginatedResponse, TradeExecutionIntegrationOut } from "@/lib/types";
import { SignInNotice } from "@/components/AccountGate";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { OrderWorkflowPanel } from "@/components/OrderWorkflowPanel";

export default function OrdersPage() {
  const { t } = useI18n();
  const { isAuthenticated, loading: authLoading } = useAuth();
  const [orders, setOrders] = useState<OrderOut[]>([]);
  const [executionIntegrations, setExecutionIntegrations] = useState<
    TradeExecutionIntegrationOut[]
  >([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadOrders = useCallback(async () => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const [res, integrationRes] = await Promise.all([
        apiFetch<PaginatedResponse<OrderOut> | OrderOut[]>("/orders"),
        apiFetch<TradeExecutionIntegrationOut[]>("/orders/integrations"),
      ]);
      setOrders(Array.isArray(res) ? res : res.items || []);
      setExecutionIntegrations(Array.isArray(integrationRes) ? integrationRes : []);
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
      if (active) return loadOrders();
    });
    return () => {
      active = false;
    };
  }, [loadOrders]);

  if (authLoading) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8">
        <LoadingSkeleton rows={3} />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <SignInNotice
        icon={<Truck className="h-10 w-10 text-brand" aria-hidden="true" />}
        title="Agreed Orders & Shipments"
        description="Sign in to view agreed trade order records, export-import document checklists, and shipment milestones."
        loginHref="/auth/login?next=%2Forders"
      />
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-bold text-ink sm:text-3xl">
        {t("Agreed orders")}
      </h1>

      <p className="mt-2 text-xs text-muted">
        Track agreed commercial terms, Incoterm-aware trade documents, and manually reported shipment progress.
      </p>

      {executionIntegrations.length > 0 && (
        <details className="mt-4 rounded-lg border border-line bg-paper px-4 py-2.5 text-xs text-muted">
          <summary className="cursor-pointer font-medium text-brand">
            Trade execution services are not connected
          </summary>
          <p className="mt-3 border-t border-line pt-3 leading-relaxed">
            This page records agreed terms and manual milestones. It does not process payments, file customs documents,
            book freight, track carriers, issue insurance, or automate documents.
          </p>
          <ul className="mt-3 grid gap-2 sm:grid-cols-2">
            {executionIntegrations.map((integration) => (
              <li
                key={integration.key}
                className="rounded border border-line bg-canvas p-2.5"
              >
                <strong className="text-ink">{integration.name}:</strong> {integration.description}
              </li>
            ))}
          </ul>
        </details>
      )}

      {notice && (
        <div className="mt-4 rounded-lg border border-leaf-line bg-leaf px-4 py-2 text-xs font-medium text-brand">
          {notice}
        </div>
      )}
      {error ? (
        <div className="mt-4">
          <ErrorBanner error={error} onRetry={() => void loadOrders()} />
        </div>
      ) : null}

      <div className="mt-6 space-y-4">
        {loading ? (
          <LoadingSkeleton rows={3} />
        ) : orders.length === 0 ? (
          <EmptyState
            title="No agreed orders yet"
            description="Accept a supplier quotation in the RFQ Workspace to create an agreed order record."
            action={
              <Link href="/rfqs" className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
                Go to RFQs
              </Link>
            }
          />
        ) : (
          orders.map((order) => (
            <OrderWorkflowPanel
              key={order.id}
              order={order}
              compact
              onUpdated={loadOrders}
              onNotice={(m) => {
                setError(null);
                setNotice(m);
              }}
              onError={(e) => setError(e)}
            />
          ))
        )}
      </div>
    </div>
  );
}
