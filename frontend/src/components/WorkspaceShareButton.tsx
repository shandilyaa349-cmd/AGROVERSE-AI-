"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";

export function WorkspaceShareButton({ kind, id, title }: {
  kind: "shortlist" | "research" | "document" | "trade_document" | "rfq"; id: string; title: string;
}) {
  const [state, setState] = useState<"idle" | "busy" | "shared" | "error">("idle");
  const [error, setError] = useState("");
  async function share() {
    if (!window.confirm("Share this resource with authorized members of your organization?")) return;
    const collection = kind === "document" ? window.prompt("Optional knowledge collection name", "") : null;
    if (kind === "document" && collection === null) return;
    setState("busy");
    try {
      await apiFetch("/workspace/shares", { method: "POST", body: JSON.stringify({ resource_type: kind,
        resource_id: id, title: title.slice(0, 200) || "Shared resource", collection, confirmed: true }) });
      setState("shared");
    } catch (e) { setError(e instanceof Error ? e.message : "Sharing failed."); setState("error"); }
  }
  return <span><button type="button" className="btn-secondary" disabled={state === "busy" || state === "shared"}
    onClick={() => void share()}>{state === "shared" ? "Shared" : state === "busy" ? "Sharing…" : "Share with workspace"}</button>
    {state === "error" && <small role="alert"> {error}</small>}</span>;
}
