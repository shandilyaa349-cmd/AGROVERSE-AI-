"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";

export function WorkspaceReviewButton({ action, target }: {
  action: "quote_accept"; target: string;
}) {
  const [state, setState] = useState<"idle" | "busy" | "requested" | "error">("idle");
  const [message, setMessage] = useState("");
  async function request() {
    setState("busy");
    try {
      await apiFetch("/workspace/approvals", { method: "POST", body: JSON.stringify({ action, target }) });
      setState("requested");
    } catch (e) { setMessage(e instanceof Error ? e.message : "Review request failed."); setState("error"); }
  }
  return <span><button type="button" className="btn-secondary" disabled={state === "busy" || state === "requested"}
    onClick={() => void request()}>{state === "requested" ? "Review requested" : "Request workspace review"}</button>
    {state === "error" && <small role="alert"> {message}</small>}</span>;
}
