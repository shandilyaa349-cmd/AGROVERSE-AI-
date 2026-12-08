"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { MessageSquare, Send } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { InquiryOut, MessageOut, PaginatedResponse } from "@/lib/types";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/StateFeedback";
import { StatusPill } from "@/components/StatusBadges";

export default function InquiriesPage() {
  const { isAuthenticated, org } = useAuth();
  const [inquiries, setInquiries] = useState<InquiryOut[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageOut[]>([]);
  const [replyBody, setReplyBody] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const loadInquiries = useCallback(async () => {
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    try {
      const res = await apiFetch<PaginatedResponse<InquiryOut> | InquiryOut[]>("/inquiries");
      const list = Array.isArray(res) ? res : res.items || [];
      setInquiries(list);
      if (list.length > 0) {
        setSelectedId((prev) => prev || list[0].id);
      }
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated]);

  const loadMessages = useCallback(async (inqId: string) => {
    try {
      const res = await apiFetch<PaginatedResponse<MessageOut> | MessageOut[]>(
        `/inquiries/${inqId}/messages`
      );
      setMessages(Array.isArray(res) ? res : res.items || []);
    } catch (err) {
      setError(err);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadInquiries();
    });
    return () => {
      active = false;
    };
  }, [loadInquiries]);

  useEffect(() => {
    if (!selectedId || !isAuthenticated) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) return loadMessages(selectedId);
    });
    return () => {
      active = false;
    };
  }, [selectedId, isAuthenticated, loadMessages]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !replyBody.trim()) return;
    try {
      await apiFetch(`/inquiries/${selectedId}/messages`, {
        method: "POST",
        body: JSON.stringify({ body: replyBody.trim() }),
      });
      setReplyBody("");
      void loadMessages(selectedId);
    } catch (err) {
      setError(err);
    }
  };

  if (!isAuthenticated) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 text-center">
        <div className="panel p-8">
          <MessageSquare className="mx-auto h-10 w-10 text-[#00d084]" />
          <h1 className="mt-3 text-2xl font-bold text-white">Private Inquiries & Negotiation</h1>
          <p className="mt-2 text-sm text-slate-300">
            Sign in to view and exchange private trade inquiries scoped strictly to participating buyer and supplier organizations.
          </p>
          <Link href="/auth/login" className="btn-primary mt-5 inline-block px-4 py-2 text-xs">
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-bold text-white">Inquiries & Trade Messaging</h1>
      <p className="mt-1 text-xs text-slate-400">
        Participant-scoped private negotiations. Third-party organizations cannot access these threads.
      </p>

      {error ? <div className="mt-4"><ErrorBanner error={error} /></div> : null}

      {loading ? (
        <div className="mt-6"><LoadingSkeleton rows={3} /></div>
      ) : inquiries.length === 0 ? (
        <div className="mt-6">
          <EmptyState
            title="No inquiry threads yet"
            description="Open an inquiry from any product or company profile to start negotiating bulk terms."
            action={<Link href="/products" className="btn-primary px-4 py-2 text-xs">Browse Products</Link>}
          />
        </div>
      ) : (
        <div className="mt-6 grid gap-4 md:grid-cols-[280px_1fr]">
          <aside className="panel space-y-2 p-3">
            {inquiries.map((inq) => (
              <button
                key={inq.id}
                type="button"
                onClick={() => setSelectedId(inq.id)}
                className={`w-full rounded-lg border p-3 text-left text-xs transition-colors ${
                  selectedId === inq.id
                    ? "border-[#00d084] bg-[#1b273d]"
                    : "border-[#25334d] bg-[#0a0f1e] hover:border-slate-500"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-semibold text-white">{inq.subject}</span>
                  <StatusPill label={inq.status} tone={inq.status === "open" ? "emerald" : "neutral"} />
                </div>
              </button>
            ))}
          </aside>

          <section className="panel flex min-h-[420px] flex-col justify-between p-4">
            <div className="space-y-3 overflow-y-auto pr-1">
              {messages.length === 0 ? (
                <p className="text-xs text-slate-400">No messages in this thread yet.</p>
              ) : (
                messages.map((m) => {
                  const mine = m.sender_org_id === org?.id;
                  return (
                    <div
                      key={m.id}
                      className={`max-w-[85%] rounded-lg p-3 text-xs ${
                        mine
                          ? "ml-auto border border-[#00d084]/40 bg-[#00d084]/15 text-slate-100"
                          : "border border-[#25334d] bg-[#0a0f1e] text-slate-200"
                      }`}
                    >
                      <p className="whitespace-pre-wrap">{m.body}</p>
                      <p className="mt-1 text-[10px] text-slate-400">
                        {mine ? "Your org" : "Counterparty"} · {new Date(m.created_at).toLocaleString()}
                      </p>
                    </div>
                  );
                })
              )}
            </div>

            <form onSubmit={handleSend} className="mt-4 flex gap-2 border-t border-[#25334d] pt-3">
              <input
                type="text"
                aria-label="Reply message"
                required
                value={replyBody}
                onChange={(e) => setReplyBody(e.target.value)}
                placeholder="Write a message on terms, packaging, or delivery..."
                className="input-dark flex-1"
              />
              <button type="submit" className="btn-primary inline-flex items-center gap-1.5 px-4 py-2 text-xs">
                <Send className="h-3.5 w-3.5" /> Send
              </button>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}
