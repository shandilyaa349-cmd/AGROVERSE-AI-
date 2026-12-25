"use client";

import React, { memo, useMemo, useState } from "react";
import { Activity } from "lucide-react";
import type { AskAgentEvent, AskJob } from "@/lib/ask-types";

export const AskJobProgress = memo(function AskJobProgress({ job, events }: { job: AskJob; events: AskAgentEvent[] }) {
  const [eventsOpen, setEventsOpen] = useState(false);
  const currentStart = events.reduce((index, event, i) => event.event_type === "plan" ? i : index, 0);
  const currentEvents = events.slice(currentStart);
  const latest = currentEvents[currentEvents.length - 1];
  const latestPhase = [...currentEvents].reverse().find(event => typeof event.payload_json?.phase === "string")?.payload_json?.phase;
  const leadProgress = [...currentEvents].reverse().find(event =>
    event.payload_json?.tool === "public_lead_round" || event.payload_json?.tool === "public_lead_complete");
  const phaseText: Record<string, string> = {
    searching: "Searching", checking_websites: "Checking company websites",
    verifying_contacts: "Verifying business contacts", preparing_results: "Preparing results",
    waiting_for_rate_limit: "Waiting for the public search limit to reset",
  };
  const earlyLeads = currentEvents.filter(event => event.event_type === "evidence" && event.payload_json?.phase === "evidence_supported_lead");
  const plan = currentEvents.find((event) => event.event_type === "plan")?.payload_json?.plan;
  const preview = useMemo(() => events.slice(currentStart).filter(e => e.payload_json?.tool === "ai_synthesis")
    .map(e => typeof e.payload_json?.delta === "string" ? e.payload_json.delta : "").join(""), [events, currentStart]);
  // Validation is shown only when the worker explicitly reports that phase.
  const phase = job.status === "running" && latest?.payload_json?.phase === "validating" ? "validating" : job.status;
  const labels: Record<string, string> = {
    queued: "Queued", running: "Running", validating: "Validating", completed: "Completed",
    partial: "Partially completed", failed: "Failed", cancelled: "Cancelled",
  };
  return <section className="ask-job-progress" aria-label="Research job progress">
    <div className="ask-progress-heading" role="status">
      <Activity size={17} aria-hidden="true" /> <strong>Research · {job.status === "running" && typeof latestPhase === "string"
        ? phaseText[latestPhase] || labels[phase] || phase : labels[phase] || phase}</strong>
      {job.provider_used && <span>{job.provider_used}</span>}
    </div>
    {job.error_message && <p className="ask-progress-error">{job.error_message}</p>}
    {leadProgress && <p className="text-xs text-muted" role="status">
      Published-contact leads · {String(leadProgress.payload_json.qualified)} / {String(leadProgress.payload_json.target)}
      {" · "}{String(leadProgress.payload_json.pages_checked)} pages checked
      {typeof leadProgress.payload_json.reason === "string" && <> · {leadProgress.payload_json.reason.replaceAll("_", " ")}</>}
    </p>}
    {job.status === "running" && earlyLeads.length > 0 && <div className="ask-stream-preview">
      <strong>Evidence-supported leads found so far · {earlyLeads.length}</strong>
      <ul>{earlyLeads.map(event => {
        const name = String(event.payload_json?.company_name || "Company");
        const source = event.payload_json?.source_url;
        let href: string | null = null;
        try {
          const parsed = new URL(String(source || ""));
          if (["https:", "http:"].includes(parsed.protocol) && !parsed.username && !parsed.password) href = parsed.href;
        } catch { /* no usable source */ }
        return <li key={event.seq}>{name}{event.payload_json?.country ? ` · ${String(event.payload_json.country)}` : ""}
          {href && <> · <a href={href} target="_blank" rel="noopener noreferrer">Source</a></>}
          {typeof event.payload_json?.checked_at === "string" && <> · Checked {new Date(event.payload_json.checked_at).toLocaleDateString()}</>}
        </li>;
      })}</ul>
      <p>Contacts and buying activity appear in the completed, checked results.</p>
    </div>}
    {job.status === "running" && preview && <div className="ask-stream-preview">
      <strong>Live draft · evidence validation pending</strong><p className="whitespace-pre-wrap">{preview}</p>
    </div>}
    {Array.isArray(plan) && <details><summary>Research plan</summary>
      <ol>{plan.filter((step): step is string => typeof step === "string").map((step, index) => <li key={index}>{step}</li>)}</ol>
    </details>}
    {job.usage_summary_json && <details><summary>Usage and budget</summary>
      {typeof job.usage_summary_json.routing === "object" && job.usage_summary_json.routing !== null &&
        <p>Routing · {String((job.usage_summary_json.routing as Record<string, unknown>).reason || "Not recorded")}
          {Boolean((job.usage_summary_json.routing as Record<string, unknown>).fallback_used) &&
            <> · Fallback used {String((job.usage_summary_json.routing as Record<string, unknown>).fallback_used)}</>}</p>}
      <p>Tokens recorded · {String(job.usage_summary_json.llm_tokens_used ?? "Not reported")}</p>
      <p>URLs fetched · {String(job.usage_summary_json.urls_fetched ?? "Not reported")}</p>
      <p>Research time · {String(job.usage_summary_json.duration_seconds ?? "Not reported")} seconds</p>
      <p>First evidence-supported lead · {String(job.usage_summary_json.first_result_seconds ?? "Not reported")} seconds</p>
      <p>Searches with results · {String(job.usage_summary_json.successful_searches ?? "Not reported")} of {String(job.usage_summary_json.search_attempts ?? "Not reported")}</p>
      <p>Searches without results · {String(job.usage_summary_json.failed_searches ?? "Not reported")}</p>
      <p>Provider errors · {String(job.usage_summary_json.provider_errors ?? "Not reported")}</p>
      <p>Estimated cost (USD, conservative) · {String(job.usage_summary_json.estimated_cost_usd ?? "Not reported")}</p>
    </details>}
    {events.length > 0 && <details onToggle={(event) => setEventsOpen(event.currentTarget.open)}>
      <summary>Execution events ({events.length})</summary>
      {eventsOpen && <ol>{events.map((event) => <li key={event.seq}>
        <strong>{event.event_type.replaceAll("_", " ")}</strong>
        {typeof event.payload_json?.tool === "string" && <span> · {event.payload_json.tool}</span>}
        {typeof event.payload_json?.summary === "string" && <span> · {event.payload_json.summary}</span>}
      </li>)}</ol>}
    </details>}
  </section>;
});
