"use client";

import React from "react";
import { Activity } from "lucide-react";
import type { AskAgentEvent, AskJob } from "@/lib/ask-types";

export function AskJobProgress({ job, events }: { job: AskJob; events: AskAgentEvent[] }) {
  const latest = events[events.length - 1];
  const plan = events.find((event) => event.event_type === "plan")?.payload_json?.plan;
  // Validation is shown only when the worker explicitly reports that phase.
  const phase = job.status === "running" && latest?.payload_json?.phase === "validating" ? "validating" : job.status;
  const labels: Record<string, string> = {
    queued: "Queued", running: "Running", validating: "Validating", completed: "Completed",
    partial: "Partially completed", failed: "Failed", cancelled: "Cancelled",
  };
  return <section className="ask-job-progress" aria-label="Research job progress">
    <div className="ask-progress-heading" role="status">
      <Activity size={17} aria-hidden="true" /> <strong>Research · {labels[phase] || phase}</strong>
      {job.provider_used && <span>{job.provider_used}</span>}
    </div>
    {job.error_message && <p className="ask-progress-error">{job.error_message}</p>}
    {Array.isArray(plan) && <details><summary>Research plan</summary>
      <ol>{plan.filter((step): step is string => typeof step === "string").map((step, index) => <li key={index}>{step}</li>)}</ol>
    </details>}
    {job.usage_summary_json && <details><summary>Usage and budget</summary>
      <p>Tokens recorded · {String(job.usage_summary_json.llm_tokens_used ?? "Not reported")}</p>
      <p>URLs fetched · {String(job.usage_summary_json.urls_fetched ?? "Not reported")}</p>
      <p>Estimated cost (USD, conservative) · {String(job.usage_summary_json.estimated_cost_usd ?? "Not reported")}</p>
    </details>}
    {events.length > 0 && <details>
      <summary>Execution events ({events.length})</summary>
      <ol>{events.map((event) => <li key={event.seq}>
        <strong>{event.event_type.replaceAll("_", " ")}</strong>
        {typeof event.payload_json?.tool === "string" && <span> · {event.payload_json.tool}</span>}
        {typeof event.payload_json?.summary === "string" && <span> · {event.payload_json.summary}</span>}
      </li>)}</ol>
    </details>}
  </section>;
}
