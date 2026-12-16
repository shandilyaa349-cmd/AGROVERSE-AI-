"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";

type Tool = { name: string; policy: string; read_only: boolean; enabled: boolean; granted: boolean };

export function WorkspaceIntegrationTools({ id }: { id: string }) {
  const [tools, setTools] = useState<Tool[] | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true); setError("");
    try { setTools(await apiFetch<Tool[]>(`/workspace/integrations/${id}/tools`)); }
    catch (e) { setError(e instanceof Error ? e.message : "Unable to load tools."); }
    finally { setBusy(false); }
  }
  async function revoke(name: string) {
    if (!window.confirm("Revoke this tool for the workspace? Platform review is required to grant it again.")) return;
    setBusy(true); setError("");
    try {
      await apiFetch(`/workspace/integrations/${id}/tools/revoke`, { method: "POST", body: JSON.stringify({ tool_name: name, confirmed: true }) });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : "Revocation failed."); }
    finally { setBusy(false); }
  }
  return <div><button type="button" className="btn-secondary" disabled={busy} onClick={() => void load()}>Inspect tool permissions</button>
    {error && <p role="alert">{error}</p>}
    {tools && (!tools.length ? <p>No discovered tools.</p> : tools.map(t => <div className="enterprise-row" key={t.name}>
      <span>{t.name} · {t.read_only ? "Read only" : "Write"} · {t.policy} · {t.granted && t.enabled ? "Granted" : "Blocked"}</span>
      {t.granted && t.enabled && t.name.startsWith("mcp.") && <button type="button" className="btn-secondary" disabled={busy} onClick={() => void revoke(t.name)}>Revoke tool</button>}
    </div>))}</div>;
}
