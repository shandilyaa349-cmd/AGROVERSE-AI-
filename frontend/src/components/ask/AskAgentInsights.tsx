"use client";

import { useDialogFocus } from "@/lib/use-dialog-focus";

import React from "react";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  ListChecks,
  MessageSquareWarning,
  ShieldCheck,
  X,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { askApi } from "@/lib/ask-api";
import type {
  AskCitation,
  AskDocumentChunksResponse,
  CitationAuditSummary,
  ContractTrackerResult,
  ContractTrackerRunSummary,
  SupportEscalationResult,
  SupportEscalationRunSummary,
} from "@/lib/ask-types";

export function SourceAuthorityBadge({ tier }: { tier?: string }) {
  if (!tier) return null;
  const styles: Record<string, { label: string; cls: string }> = {
    primary_official: {
      label: "Primary Official",
      cls: "border-line bg-leaf text-brand",
    },
    peer_reviewed_or_standard: {
      label: "Peer-Reviewed / Standard",
      cls: "border-[#9fc4d4] bg-info-surface text-info",
    },
    company_primary: {
      label: "Company Primary",
      cls: "border-line bg-paper text-muted",
    },
    secondary_aggregator_or_blog: {
      label: "Secondary / Flagged",
      cls: "border-line bg-warning-surface text-warning",
    },
  };
  const cfg = styles[tier] || {
    label: tier.replace(/_/g, " "),
    cls: "border-line bg-paper text-muted",
  };
  return (
    <span className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-semibold ${cfg.cls}`}>
      {cfg.label}
    </span>
  );
}

export function inferAuthorityTier(url: string): string {
  try {
    const host = new URL(url).hostname.toLowerCase().replace(/^www\./, "");
    if (
      host.endsWith(".gov") ||
      host.endsWith(".gov.in") ||
      host.endsWith(".gov.uk") ||
      host.endsWith(".edu") ||
      host.endsWith(".int") ||
      host.includes(".gov.") ||
      ["fao.org", "un.org", "comtrade.un.org", "comtradeplus.un.org", "wto.org", "worldbank.org", "apeda.gov.in", "dgft.gov.in", "fssai.gov.in", "usda.gov", "fda.gov"].some(
        (d) => host === d || host.endsWith(`.${d}`)
      )
    ) {
      return "primary_official";
    }
    if (["doi.org", "arxiv.org", "ncbi.nlm.nih.gov", "nature.com", "springer.com", "sciencedirect.com"].some((d) => host === d || host.endsWith(`.${d}`))) {
      return "peer_reviewed_or_standard";
    }
    if (["wikipedia.org", "medium.com", "substack.com", "forbes.com", "reddit.com", "quora.com", "indiamart.com", "tradeindia.com", "alibaba.com", "volza.com"].some((d) => host === d || host.endsWith(`.${d}`))) {
      return "secondary_aggregator_or_blog";
    }
    return "company_primary";
  } catch {
    return "secondary_aggregator_or_blog";
  }
}

export function DeepResearchAuditPanel({
  subQuestions,
  citationAudit,
}: {
  subQuestions?: string[];
  citationAudit?: CitationAuditSummary | null;
}) {
  if ((!subQuestions || subQuestions.length === 0) && !citationAudit) return null;

  return (
    <div className="space-y-3 rounded-lg border border-line bg-leaf/60 p-3.5 text-xs">
      {subQuestions && subQuestions.length > 0 && (
        <div>
          <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-brand">
            <ListChecks className="h-4 w-4" aria-hidden="true" />
            <span>Decomposed Sub-Questions ({subQuestions.length})</span>
          </div>
          <ol className="space-y-1.5">
            {subQuestions.map((sq, idx) => (
              <li
                key={idx}
                className="rounded border border-line bg-paper px-2.5 py-1.5 text-[11px] leading-relaxed text-ink"
              >
                {sq}
              </li>
            ))}
          </ol>
        </div>
      )}

      {citationAudit && (
        <div className="space-y-2 border-t border-line pt-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 font-semibold text-brand">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              Citation Audit &amp; Confidence &amp; Gaps
            </span>
            <span className="text-[11px] text-muted">
              Fetched in full: {citationAudit.fetched_count}
            </span>
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            <div className="rounded border border-line bg-paper px-2.5 py-1.5">
              <span className="text-[10px] uppercase text-muted">Primary Official / Peer</span>
              <p className="font-mono text-sm font-semibold text-brand">{citationAudit.primary_count}</p>
            </div>
            <div className="rounded border border-line bg-paper px-2.5 py-1.5">
              <span className="text-[10px] uppercase text-muted">Company Primary</span>
              <p className="font-mono text-sm font-semibold text-ink">{citationAudit.company_primary_count}</p>
            </div>
            <div className="rounded border border-line bg-warning-surface px-2.5 py-1.5">
              <span className="text-[10px] uppercase text-warning">Secondary / Flagged</span>
              <p className="font-mono text-sm font-semibold text-warning">{citationAudit.secondary_only_count}</p>
            </div>
          </div>

          {citationAudit.secondary_only_sources && citationAudit.secondary_only_sources.length > 0 && (
            <div className="rounded border border-line bg-warning-surface px-2.5 py-2 text-[11px] text-warning">
              <strong>Secondary citations lacking primary replacement:</strong>{" "}
              {citationAudit.secondary_only_sources.slice(0, 6).join(", ")}
            </div>
          )}

          {citationAudit.unfetched_sources && citationAudit.unfetched_sources.length > 0 && (
            <div className="rounded border border-line bg-paper px-2.5 py-2 text-[11px] text-muted">
              <strong>Unfetched search links ({citationAudit.unfetched_sources.length}):</strong>{" "}
              {citationAudit.unfetched_sources.slice(0, 5).join(", ")}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function PriorityChip({ priority }: { priority: "urgent" | "medium" | "low" }) {
  const map = {
    urgent: "border-danger-line bg-danger-surface text-danger",
    medium: "border-line bg-warning-surface text-warning",
    low: "border-line bg-leaf text-brand",
  };
  const labels = {
    urgent: "Urgent <=30d",
    medium: "Medium 31-90d",
    low: "Low >90d",
  };
  return (
    <span className={`rounded border px-2 py-0.5 text-[10px] font-semibold ${map[priority]}`}>
      {labels[priority]}
    </span>
  );
}

export function ContractTrackerView({
  activeJobId,
  tracker,
  history,
  onInspectDocument,
  onConfirmAsana,
}: {
  activeJobId?: string | null;
  tracker?: ContractTrackerResult | null;
  history: ContractTrackerRunSummary[];
  onInspectDocument: (citation: AskCitation) => void;
  onConfirmAsana: (jobId: string) => Promise<void>;
}) {
  const [confirming, setConfirming] = React.useState(false);
  const selected = tracker || history[0]?.contract_tracker || null;
  const selectedJobId = tracker ? activeJobId : history[0]?.job_id;

  if (!selected) {
    return (
      <div className="space-y-2 text-xs text-muted">
        <p>
          Select <strong>Contract Tracker</strong> in Agent Template and upload a PDF/DOCX contract or provide a Box file ID to extract metadata, <code>[CONTRACT DATE]</code> priorities, obligations, and verbatim clauses.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4 text-xs">
      {/* Metadata Summary */}
      <div className="rounded-lg border border-line bg-canvas p-3.5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
              <CalendarClock className="h-4 w-4 text-brand" aria-hidden="true" />
              {selected.metadata.contract_name || "Extracted Contract"}
            </h3>
            <p className="mt-0.5 text-[11px] text-muted">
              {selected.metadata.contract_type || "Contract"} · Counterparty:{" "}
              <strong>{selected.metadata.counterparty || "Pending"}</strong>
            </p>
          </div>
          {selected.asana_draft && (
            <div className="flex items-center gap-2">
              <span className="rounded border border-line bg-paper px-2 py-0.5 text-[10px] font-semibold uppercase text-muted">
                Asana: {selected.asana_draft.status}
              </span>
              {selectedJobId && selected.asana_draft.status === "pending_confirmation" && (
                <button
                  type="button"
                  disabled={confirming}
                  onClick={() => {
                    setConfirming(true);
                    void onConfirmAsana(selectedJobId).finally(() => setConfirming(false));
                  }}
                  className="btn-primary px-2.5 py-1 text-[11px]"
                >
                  {confirming ? "Syncing…" : "Confirm Asana Tasks"}
                </button>
              )}
            </div>
          )}
        </div>

        <div className="mt-2.5 grid gap-2 sm:grid-cols-4">
          <div className="rounded border border-line bg-paper px-2.5 py-1.5">
            <span className="text-[10px] uppercase text-muted">Effective Date</span>
            <p className="font-mono text-[11px] font-semibold">{selected.metadata.effective_date || "Not stated"}</p>
          </div>
          <div className="rounded border border-line bg-paper px-2.5 py-1.5">
            <span className="text-[10px] uppercase text-muted">Expiration Date</span>
            <p className="font-mono text-[11px] font-semibold">{selected.metadata.expiration_date || "Not stated"}</p>
          </div>
          <div className="rounded border border-line bg-paper px-2.5 py-1.5">
            <span className="text-[10px] uppercase text-muted">Contract Value</span>
            <p className="font-mono text-[11px] font-semibold">{selected.metadata.contract_value || "Not stated"}</p>
          </div>
          <div className="rounded border border-line bg-paper px-2.5 py-1.5">
            <span className="text-[10px] uppercase text-muted">Asana List</span>
            <p className="truncate text-[11px] font-semibold" title={selected.asana_draft?.list_name || ""}>
              {selected.asana_draft?.list_name || "Draft ready"}
            </p>
          </div>
        </div>
      </div>

      {/* Ambiguous clause warnings */}
      {selected.ambiguous_flags && selected.ambiguous_flags.length > 0 && (
        <div className="rounded-lg border border-line bg-warning-surface p-3 text-[11px] text-warning">
          <strong className="inline-flex items-center gap-1">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
            Ambiguous Dates / Clauses Flagged ({selected.ambiguous_flags.length})
          </strong>
          <ul className="mt-1.5 space-y-1">
            {selected.ambiguous_flags.map((flag, i) => (
              <li key={i}>
                <strong>{flag.summary}:</strong> {flag.reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Critical [CONTRACT DATE] Timeline */}
      <div className="space-y-2">
        <h4 className="font-semibold text-ink">
          Critical Dates Timeline ({selected.timeline_dates.length})
        </h4>
        {selected.timeline_dates.length === 0 ? (
          <p className="text-muted">No explicit contract dates extracted from supplied text.</p>
        ) : (
          <div className="space-y-2">
            {selected.timeline_dates.map((item, idx) => (
              <div key={idx} className="rounded-lg border border-line bg-paper p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong className="text-ink">{item.title}</strong>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-[11px] text-muted">{item.due_date}</span>
                    <PriorityChip priority={item.priority} />
                    {item.document_citation?.document_id && (
                      <button
                        type="button"
                        onClick={() => onInspectDocument(item.document_citation as AskCitation)}
                        className="inline-flex items-center gap-1 rounded border border-line bg-leaf px-2 py-0.5 text-[10px] font-semibold text-brand hover:underline"
                      >
                        <FileText className="h-3 w-3" />
                        {item.document_citation.location || "Inspect Chunk"}
                      </button>
                    )}
                  </div>
                </div>
                <details className="mt-2">
                  <summary className="cursor-pointer text-[11px] font-medium text-brand">
                    View verbatim clause
                  </summary>
                  <blockquote className="mt-2 rounded-md border border-line bg-canvas px-3 py-2 text-sm leading-6 text-ink">
                    &ldquo;{item.source_clause}&rdquo;
                  </blockquote>
                </details>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Obligations & SLAs */}
      <div className="space-y-2">
        <h4 className="font-semibold text-ink">
          Obligations &amp; SLAs ({selected.obligations.length})
        </h4>
        {selected.obligations.length === 0 ? (
          <p className="text-muted">No obligations parsed.</p>
        ) : (
          <div className="space-y-2">
            {selected.obligations.map((ob, idx) => (
              <div key={idx} className="rounded-lg border border-line bg-canvas p-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <p className="font-medium text-ink">{ob.title}</p>
                  <div className="flex flex-wrap items-center gap-1">
                    {ob.categories.map((tag) => (
                      <span
                        key={tag}
                        className="rounded border border-line bg-leaf px-1.5 py-0.5 text-[10px] font-semibold text-brand"
                      >
                        {tag}
                      </span>
                    ))}
                    {ob.document_citation?.document_id && (
                      <button
                        type="button"
                        onClick={() => onInspectDocument(ob.document_citation as AskCitation)}
                        className="inline-flex items-center gap-1 rounded border border-line bg-paper px-2 py-0.5 text-[10px] font-semibold text-brand hover:underline"
                      >
                        <FileText className="h-3 w-3" />
                        {ob.document_citation.location || "Chunk"}
                      </button>
                    )}
                  </div>
                </div>
                <details className="mt-1.5">
                  <summary className="cursor-pointer text-[11px] font-medium text-brand">
                    Expand verbatim quote
                  </summary>
                  <blockquote className="mt-2 rounded-md border border-line bg-paper px-3 py-2 text-sm leading-6 text-ink">
                    &ldquo;{ob.verbatim_quote}&rdquo;
                  </blockquote>
                </details>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export function SupportEscalationView({
  activeJobId,
  escalation,
  history,
  onInspectDocument,
  onConfirmSlack,
  onUpdateStatus,
}: {
  activeJobId?: string | null;
  escalation?: SupportEscalationResult | null;
  history: SupportEscalationRunSummary[];
  onInspectDocument: (citation: AskCitation) => void;
  onConfirmSlack: (jobId: string) => Promise<void>;
  onUpdateStatus: (jobId: string, status: "pending_review" | "handed_off" | "resolved") => Promise<void>;
}) {
  const [busyJobId, setBusyJobId] = React.useState<string | null>(null);
  const entries: Array<{ jobId?: string | null; goal?: string; createdAt?: string | null; data: SupportEscalationResult }> = [];
  if (escalation) {
    entries.push({ jobId: activeJobId, data: escalation });
  }
  for (const row of history) {
    if (!escalation || row.job_id !== activeJobId) {
      entries.push({
        jobId: row.job_id,
        goal: row.goal,
        createdAt: row.created_at,
        data: row.support_escalation,
      });
    }
  }

  if (entries.length === 0) {
    return (
      <div className="text-xs text-muted">
        No Support Agent runs recorded yet. Choose <strong>Support Agent</strong> in Agent Template to test Notion/KB grounding and automatic &lt;80% confidence escalations.
      </div>
    );
  }

  return (
    <div className="space-y-3 text-xs">
      {entries.map((entry, idx) => {
        const esc = entry.data;
        const pct = Math.round(esc.confidence_score * 100);
        const isEscalated = esc.escalated;
        return (
          <article key={entry.jobId || idx} className="rounded-lg border border-line bg-canvas p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-semibold ${
                      isEscalated
                        ? "border-line bg-warning-surface text-warning"
                        : "border-line bg-leaf text-brand"
                    }`}
                  >
                    {isEscalated ? <MessageSquareWarning className="h-3 w-3" /> : <CheckCircle2 className="h-3 w-3" />}
                    Confidence {pct}% ({isEscalated ? "Escalated <80%" : "KB Grounded"})
                  </span>
                  <span className="rounded border border-line bg-paper px-2 py-0.5 text-[10px] uppercase text-muted">
                    Review: {esc.review_status}
                  </span>
                  <span className="rounded border border-line bg-paper px-2 py-0.5 text-[10px] uppercase text-muted">
                    Slack: {esc.slack_status}
                  </span>
                </div>
                {entry.goal && <p className="mt-1 font-semibold text-ink">{entry.goal}</p>}
              </div>

              {entry.jobId && isEscalated && (
                <div className="flex flex-wrap gap-1.5">
                  {esc.slack_status === "pending_confirmation" && (
                    <button
                      type="button"
                      disabled={busyJobId === entry.jobId}
                      onClick={() => {
                        setBusyJobId(entry.jobId || null);
                        void onConfirmSlack(entry.jobId as string).finally(() => setBusyJobId(null));
                      }}
                      className="btn-primary px-2.5 py-1 text-[11px]"
                    >
                      Approve &amp; Send Slack
                    </button>
                  )}
                  {esc.review_status !== "resolved" && (
                    <button
                      type="button"
                      disabled={busyJobId === entry.jobId}
                      onClick={() => {
                        setBusyJobId(entry.jobId || null);
                        void onUpdateStatus(entry.jobId as string, "resolved").finally(() => setBusyJobId(null));
                      }}
                      className="btn-secondary px-2.5 py-1 text-[11px]"
                    >
                      Mark Resolved
                    </button>
                  )}
                </div>
              )}
            </div>

            <div className="rounded border border-line bg-paper p-2.5 text-[11px] space-y-1">
              <p>
                <strong>Searched queries:</strong> {esc.searched_queries.join(", ") || "None"}
              </p>
              <p>
                <strong>Hypothesis:</strong> {esc.hypothesis}
              </p>
            </div>

            {esc.quoted_passages.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[11px] font-semibold text-ink">
                  Quoted Passages ({esc.quoted_passages.length})
                </p>
                {esc.quoted_passages.map((p, pIdx) => (
                  <div key={pIdx} className="rounded border border-line bg-paper p-2 text-[11px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <strong>{p.title}</strong>
                      {p.document_id ? (
                        <button
                          type="button"
                          onClick={() =>
                            onInspectDocument({
                              title: p.title,
                              source_type: p.source_type,
                              document_id: p.document_id || undefined,
                              page_number: p.page_number,
                              location: p.location || undefined,
                              chunk_index: p.chunk_index,
                              excerpt: p.quote,
                            })
                          }
                          className="text-[10px] font-semibold text-brand underline"
                        >
                          {p.location || "Inspect Chunk"}
                        </button>
                      ) : p.source_url ? (
                        <a
                          href={p.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-0.5 text-[10px] text-brand underline"
                        >
                          Source <ExternalLink className="h-2.5 w-2.5" />
                        </a>
                      ) : null}
                    </div>
                    <p className="mt-1 italic text-muted">&ldquo;{p.quote}&rdquo;</p>
                  </div>
                ))}
              </div>
            )}

            {esc.slack_draft && (
              <pre className="whitespace-pre-wrap rounded border border-line bg-warning-surface p-2.5 font-mono text-[10px] text-warning">
                {esc.slack_draft.channel}: {esc.slack_draft.message}
              </pre>
            )}
          </article>
        );
      })}
    </div>
  );
}

export function DocumentChunkModal({
  citation,
  data,
  loading,
  error,
  onClose,
}: {
  citation: AskCitation | null;
  data: AskDocumentChunksResponse | null;
  loading: boolean;
  error: string | null;
  onClose: () => void;
}) {
  const [downloadErr, setDownloadErr] = React.useState<string | null>(null);
  const dialog = useDialogFocus(Boolean(citation), onClose);
  if (!citation) return null;

  const handleDownload = async () => {
    if (!citation.document_id) return;
    setDownloadErr(null);
    try {
      const blob = await apiFetch<Blob>(askApi.documentDownloadUrl(citation.document_id), { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = data?.document.original_filename || citation.title || "document";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (err) {
      setDownloadErr(err instanceof Error ? err.message : "Could not download document.");
    }
  };

  return (
    <div ref={dialog} tabIndex={-1}
      role="dialog"
      aria-modal="true"
      aria-label="Document Chunk Citation Inspector"
      className="fixed inset-0 z-50 flex items-center justify-end bg-black/30 p-3 sm:p-5"
    >
      <div className="flex max-h-[90vh] w-full max-w-xl flex-col rounded-xl border border-line bg-paper shadow-xl">
        <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div>
            <h3 className="text-sm font-semibold text-ink">
              {data?.document.original_filename || citation.title || "Uploaded Document"}
            </h3>
            <p className="text-[11px] text-muted">
              Cited location: <strong>{citation.location || (citation.page_number ? `Page ${citation.page_number}` : "Document chunk")}</strong>
            </p>
          </div>
          <div className="flex items-center gap-2">
            {citation.document_id && (
              <button
                type="button"
                onClick={() => void handleDownload()}
                className="btn-secondary inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
              >
                <Download className="h-3 w-3" /> Original
              </button>
            )}
            <button
              type="button"
              aria-label="Close chunk inspector"
              onClick={onClose}
              className="rounded p-1 text-muted hover:bg-elevated"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 space-y-2.5 overflow-y-auto p-4 text-xs">
          {loading && <p className="text-muted">Loading indexed document chunks…</p>}
          {(error || downloadErr) && <p className="text-danger">{error || downloadErr}</p>}
          {!loading && !error && data && data.chunks.length === 0 && (
            <p className="text-muted">No matching chunks found for this location.</p>
          )}
          {data?.chunks.map((chunk) => {
            const isTarget =
              (citation.chunk_index != null && chunk.chunk_index === citation.chunk_index) ||
              (citation.location && chunk.location === citation.location);
            return (
              <div
                key={chunk.id}
                className={`rounded-lg border p-3 ${
                  isTarget
                    ? "border-brand bg-leaf"
                    : "border-line bg-canvas"
                }`}
              >
                <div className="mb-1 flex items-center justify-between text-[10px] font-semibold uppercase text-brand">
                  <span>
                    {chunk.location} {chunk.page_number != null ? `· Page ${chunk.page_number}` : ""}
                  </span>
                  <span>Chunk #{chunk.chunk_index}</span>
                </div>
                <p className="whitespace-pre-wrap leading-relaxed text-ink">{chunk.content}</p>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
