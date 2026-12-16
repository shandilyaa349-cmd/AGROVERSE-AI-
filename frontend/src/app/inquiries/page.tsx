"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  Building2,
  ClipboardList,
  Download,
  Lock,
  MessageSquare,
  Package,
  Paperclip,
  RefreshCw,
  Send,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useSessionData } from "@/lib/use-public-data";
import type { InquiryOut, MessageOut, PaginatedResponse } from "@/lib/types";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { StatusPill } from "@/components/StatusBadges";
import { TradeMessageComposer } from "@/components/trade/TradeMessageComposer";

export default function InquiriesPage() {
  const { isAuthenticated, loading, user, org } = useAuth();
  if (loading) return <LoadingSkeleton rows={3} />;
  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <MessageSquare className="mx-auto h-10 w-10 text-brand" />
          <h1 className="mt-3 text-2xl font-bold text-ink">
            Private Inquiries &amp; Negotiation
          </h1>
          <p className="mt-2 text-sm text-muted">
            Sign in to view and exchange private trade inquiries scoped strictly to participating buyer and supplier organizations.
          </p>
          <Link href="/auth/login" className="btn-primary mt-5 inline-block min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  return (
    <Suspense fallback={<LoadingSkeleton rows={3} />}>
      <Inbox key={JSON.stringify([user?.id, org?.id])} />
    </Suspense>
  );
}

function Inbox() {
  const params = useSearchParams();
  const requested = params.get("thread");
  const { data, loading, error, retry } = useSessionData<
    PaginatedResponse<InquiryOut> | InquiryOut[]
  >("/inquiries");
  const inquiries = Array.isArray(data) ? data : data?.items ?? [];
  const selectedThread =
    inquiries.find((inq) => inq.id === requested) ?? inquiries[0];
  const selectedId = selectedThread?.id;

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold text-ink">
            Inquiries &amp; Trade Messaging
          </h1>
          <p className="mt-1 text-xs text-muted">
            Participant-scoped private negotiations. Third-party organizations cannot access these threads.
          </p>
        </div>
        <button
          type="button"
          onClick={retry}
          className="btn-secondary inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1.5 px-3 py-1.5 text-xs"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Refresh Inbox
        </button>
      </div>

      {params.get("compose") === "1" && <TradeMessageComposer
        orderId={params.get("order_id")} rfqId={params.get("rfq_id")} supplierId={params.get("supplier_org_id")} />}
      {error ? (
        <div className="mt-4">
          <ErrorBanner error={error} onRetry={retry} />
        </div>
      ) : loading ? (
        <div className="mt-6">
          <LoadingSkeleton rows={3} />
        </div>
      ) : inquiries.length === 0 ? (
        <div className="mt-6">
          <EmptyState
            title="No inquiry threads yet"
            description="Open an inquiry from any product or company profile to start negotiating bulk terms."
            action={
              <Link href="/products" className="btn-primary min-h-[44px] sm:min-h-[36px] px-4 py-2 text-xs">
                Browse Products
              </Link>
            }
          />
        </div>
      ) : (
        <div className="mt-6 grid gap-4 md:grid-cols-[310px_minmax(0,1fr)]">
          <aside className="panel min-w-0 space-y-2 p-3">
            {inquiries.map((inq) => {
              const unread = inq.unread_count ?? 0;
              return (
                <Link
                  key={inq.id}
                  scroll={false}
                  aria-current={inq.id === selectedId ? "page" : undefined}
                  href={`/inquiries?thread=${encodeURIComponent(inq.id)}`}
                  className={`block w-full rounded-lg border p-3 text-left text-xs transition-colors ${
                    selectedId === inq.id
                      ? "border-[#00d084]/50 bg-[#00d084]/12"
                      : "border-line bg-canvas hover:border-[#00d084]/40 hover:bg-elevated"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-semibold text-ink">
                      {inq.counterparty_company_name || "Counterparty"}
                    </span>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {unread > 0 && inq.id !== selectedId && (
                        <span className="rounded-full bg-[#f59e0b] px-1.5 py-0.5 text-[10px] font-bold text-[#1f1300]">
                          {unread}
                        </span>
                      )}
                      <StatusPill
                        label={inq.status}
                        tone={inq.status === "open" ? "emerald" : "neutral"}
                      />
                    </div>
                  </div>
                  <p className="mt-1 truncate font-medium text-brand">{inq.subject}</p>
                  {inq.last_message_preview && (
                    <p className="mt-0.5 truncate text-[11px] text-muted">
                      {inq.last_message_preview}
                    </p>
                  )}
                </Link>
              );
            })}
          </aside>

          {selectedThread && (
            <ThreadPanel
              key={selectedThread.id}
              threadItem={selectedThread}
              onThreadChanged={retry}
            />
          )}
        </div>
      )}
    </div>
  );
}

function ThreadPanel({
  threadItem,
  onThreadChanged,
}: {
  threadItem: InquiryOut;
  onThreadChanged: () => void;
}) {
  const { org } = useAuth();
  const [sending, setSending] = useState(false);
  const [togglingStatus, setTogglingStatus] = useState(false);
  const [uploadingFile, setUploadingFile] = useState(false);
  const [stagedFile, setStagedFile] = useState<{
    file_id: string;
    original_filename: string;
  } | null>(null);
  const [replyBody, setReplyBody] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [statusOverride, setStatusOverride] = useState<"open" | "closed" | null>(null);
  const localStatus = statusOverride ?? threadItem.status;

  const thread = useSessionData<PaginatedResponse<MessageOut> | MessageOut[]>(
    `/inquiries/${encodeURIComponent(threadItem.id)}/messages`
  );
  const messages = Array.isArray(thread.data) ? thread.data : thread.data?.items ?? [];

  // Mark thread read when opened
  useEffect(() => {
    let active = true;
    apiFetch(`/inquiries/${encodeURIComponent(threadItem.id)}/read`, {
      method: "POST",
    })
      .then(() => {
        if (active && (threadItem.unread_count ?? 0) > 0) {
          onThreadChanged();
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [threadItem.id, threadItem.unread_count, onThreadChanged]);

  // Active-tab polling every 8 seconds
  useEffect(() => {
    const interval = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        thread.retry();
      }
    }, 8000);
    return () => window.clearInterval(interval);
  }, [thread]);

  const handleToggleThreadStatus = async () => {
    const nextStatus = localStatus === "open" ? "closed" : "open";
    setTogglingStatus(true);
    setError(null);
    try {
      await apiFetch(`/inquiries/${threadItem.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
      setStatusOverride(nextStatus);
      onThreadChanged();
    } catch (err) {
      setError(err);
    } finally {
      setTogglingStatus(false);
    }
  };

  const handleAttachFile = async (file: File | null) => {
    if (!file) return;
    setUploadingFile(true);
    setError(null);
    const formData = new FormData();
    formData.append("file", file);
    try {
      const uploaded = await apiFetch<{
        file_id: string;
        original_filename: string;
      }>(`/inquiries/${threadItem.id}/attachments`, {
        method: "POST",
        body: formData,
      });
      setStagedFile(uploaded);
    } catch (err) {
      setError(err);
    } finally {
      setUploadingFile(false);
    }
  };

  const handleDownloadAttachment = async (fileId: string, filename?: string | null) => {
    setError(null);
    try {
      const blob = await apiFetch<Blob>(
        `/inquiries/${threadItem.id}/attachments/${fileId}`,
        { responseType: "blob" }
      );
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename || `inquiry-attachment-${fileId.slice(0, 8)}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(err);
    }
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (sending || (!replyBody.trim() && !stagedFile)) return;
    setSending(true);
    setError(null);
    try {
      await apiFetch(`/inquiries/${threadItem.id}/messages`, {
        method: "POST",
        body: JSON.stringify({
          body: replyBody.trim() || `Attached file: ${stagedFile?.original_filename}`,
          attachment_file_id: stagedFile?.file_id || null,
        }),
      });
      setReplyBody("");
      setStagedFile(null);
      thread.retry();
      onThreadChanged();
    } catch (err) {
      setError(err);
    } finally {
      setSending(false);
    }
  };

  const counterpartyName = threadItem.counterparty_company_name || "Counterparty";

  return (
    <section className="panel flex min-h-[460px] flex-col justify-between p-4">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3 border-b border-line pb-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold text-ink">{threadItem.subject}</h2>
            <StatusPill
              label={localStatus}
              tone={localStatus === "open" ? "emerald" : "neutral"}
            />
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
            <span className="inline-flex items-center gap-1 font-medium text-ink">
              <Building2 className="h-3.5 w-3.5 text-brand" aria-hidden="true" />
              {threadItem.counterparty_company_id ? (
                <Link
                  href={`/companies/${threadItem.counterparty_company_id}`}
                  className="text-brand hover:underline"
                >
                  {counterpartyName}
                </Link>
              ) : (
                counterpartyName
              )}
            </span>

            {threadItem.product_id && (
              <Link
                href={`/products/${threadItem.product_id}`}
                className="inline-flex items-center gap-1 rounded border border-line bg-canvas px-2 py-0.5 text-[11px] font-medium text-brand hover:border-[#00d084]"
              >
                <Package className="h-3 w-3" aria-hidden="true" />
                {threadItem.product_title || "Linked Product"}
              </Link>
            )}

            {threadItem.rfq_id && (
              <Link
                href={`/rfqs/${threadItem.rfq_id}`}
                className="inline-flex items-center gap-1 rounded border border-[#f59e0b]/40 bg-[#f59e0b]/12 px-2 py-0.5 text-[11px] font-medium text-warning hover:bg-[#f59e0b]/20"
              >
                <ClipboardList className="h-3 w-3" aria-hidden="true" />
                {threadItem.rfq_title || "Linked RFQ"}
              </Link>
            )}
            {threadItem.order_id && (
              <Link href={`/orders/${threadItem.order_id}`} className="btn-secondary text-xs">
                <Package className="h-3 w-3" aria-hidden="true" /> Linked order
              </Link>
            )}
          </div>
        </div>

        <button
          type="button"
          disabled={togglingStatus}
          onClick={() => void handleToggleThreadStatus()}
          className="btn-secondary inline-flex min-h-[44px] sm:min-h-[34px] items-center gap-1 px-3 py-1 text-xs"
        >
          <Lock className="h-3 w-3" aria-hidden="true" />
          {togglingStatus
            ? "Updating…"
            : localStatus === "open"
              ? "Close Thread"
              : "Reopen Thread"}
        </button>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto pr-1">
        {error ? <ErrorBanner error={error} /> : null}
        {thread.loading ? (
          <LoadingSkeleton rows={2} />
        ) : thread.error ? (
          <ErrorBanner error={thread.error} onRetry={thread.retry} />
        ) : messages.length === 0 ? (
          <p className="text-xs text-muted">No messages in this thread yet.</p>
        ) : (
          messages.map((m) => {
            const mine = m.sender_org_id === org?.id;
            return (
              <div
                key={m.id}
                className={`max-w-[85%] rounded-lg p-3 text-xs ${
                  mine
                    ? "ml-auto border border-[#00d084]/40 bg-[#00d084]/15 text-ink"
                    : "border border-line bg-canvas text-ink"
                }`}
              >
                <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{m.body}</p>
                {m.attachment_file_id && (
                  <button
                    type="button"
                    onClick={() =>
                      void handleDownloadAttachment(m.attachment_file_id!, m.attachment_filename)
                    }
                    className="mt-2 inline-flex min-h-[34px] items-center gap-1 rounded border border-line bg-paper px-2.5 py-1 text-[11px] font-medium text-brand hover:border-[#00d084]"
                  >
                    <Download className="h-3 w-3" aria-hidden="true" />
                    {m.attachment_filename || "Download Attachment"}
                  </button>
                )}
                <p className="mt-1 text-[10px] text-muted">
                  {mine ? org?.name || "Your org" : counterpartyName} ·{" "}
                  {new Date(m.created_at).toLocaleString()}
                </p>
              </div>
            );
          })
        )}
      </div>

      {localStatus === "closed" ? (
        <div className="mt-4 rounded-lg border border-line bg-canvas p-3 text-center text-xs text-muted">
          This inquiry thread is closed. Reopen it above to send new messages.
        </div>
      ) : (
        <form onSubmit={handleSend} className="mt-4 space-y-2 border-t border-line pt-3">
          {stagedFile && (
            <div className="flex items-center justify-between rounded border border-[#00d084]/40 bg-[#00d084]/12 px-3 py-1.5 text-xs text-brand">
              <span className="truncate">Attached: {stagedFile.original_filename}</span>
              <button
                type="button"
                onClick={() => setStagedFile(null)}
                className="font-semibold hover:underline"
              >
                Remove
              </button>
            </div>
          )}
          <div className="flex gap-2">
            <label
              title="Attach specification or certificate (PDF/PNG/JPG/WEBP)"
              className="btn-secondary inline-flex min-h-[44px] sm:min-h-[38px] cursor-pointer items-center gap-1 px-3 py-2 text-xs"
            >
              <Paperclip className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="sr-only">Attach file</span>
              <input
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.webp,.doc,.docx"
                disabled={uploadingFile}
                className="sr-only"
                onChange={(e) => void handleAttachFile(e.target.files?.[0] || null)}
              />
            </label>
            <input
              type="text"
              aria-label="Reply message"
              disabled={sending}
              value={replyBody}
              onChange={(e) => setReplyBody(e.target.value)}
              placeholder={
                uploadingFile
                  ? "Uploading attachment..."
                  : "Write a message on terms, packaging, or delivery..."
              }
              className="input-dark min-w-0 flex-1"
            />
            <button
              type="submit"
              disabled={sending || uploadingFile || (!replyBody.trim() && !stagedFile)}
              className="btn-primary inline-flex min-h-[44px] sm:min-h-[38px] items-center gap-1.5 px-4 py-2 text-xs"
            >
              <Send className="h-3.5 w-3.5" /> Send
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
