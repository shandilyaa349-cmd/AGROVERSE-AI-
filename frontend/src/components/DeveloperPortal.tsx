"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import { API_BASE_URL } from "@/lib/constants";

type Key = { id: string; app_id: string; name: string; prefix: string; environment: string;
  scopes: string[]; expires_at: string; revoked_at: string | null; last_used_at: string | null; requests_per_minute: number | null };
type Portal = { apps: { id: string; name: string }[]; keys: Key[]; scopes: string[]; live_scopes: string[]; live_enabled: boolean;
  key_rpm: number; org_rpm: number; effective_org_rpm: number };
type Usage = { total: number; successful: number; failed: number; rate_limited: number;
  items: { endpoint: string; key_id: string; status: number; count: number; average_ms: number }[] };
type Schema = { paths: Record<string, Record<string, { summary?: string; tags?: string[]; parameters?: unknown[]; responses?: unknown }>>;
  components?: { schemas?: Record<string, unknown> } };
const origin = API_BASE_URL.replace(/\/api\/v1$/, "");
const partner = origin + "/api/partner/v1";
const tabs = ["Overview", "API keys", "Documentation", "Sandbox explorer", "Usage", "Quickstart"] as const;
type Tab = typeof tabs[number];
const date = (s: string | null) => s ? new Date(s).toLocaleString() : "Never";

export function DeveloperPortal() {
  const [tab, setTab] = useState<Tab>("Overview");
  const [data, setData] = useState<Portal | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [schema, setSchema] = useState<Schema | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [secret, setSecret] = useState("");
  const [appName, setAppName] = useState("");
  const [appId, setAppId] = useState("");
  const [keyName, setKeyName] = useState("");
  const [scopes, setScopes] = useState<string[]>(["marketplace:read"]);
  const [days, setDays] = useState(30);
  const [expiry, setExpiry] = useState(90);
  const [keyLimit, setKeyLimit] = useState("");
  const [environment, setEnvironment] = useState<"sandbox" | "live">("sandbox");
  const [search, setSearch] = useState("");
  const [endpoint, setEndpoint] = useState("products");
  const [query, setQuery] = useState("basmati");
  const [testKey, setTestKey] = useState("");
  const [result, setResult] = useState("");
  const [language, setLanguage] = useState("cURL");

  const refresh = useCallback(async () => {
    const [portal, stats] = await Promise.all([apiFetch<Portal>("/developer"), apiFetch<Usage>("/developer/usage?days=" + days)]);
    setData(portal); setUsage(stats);
  }, [days]);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(refresh).catch(e => { if (active) setError(e instanceof Error ? e.message : "Portal unavailable."); });
    return () => { active = false; };
  }, [refresh]);

  useEffect(() => {
    const controller = new AbortController();
    void fetch(partner + "/openapi.json", { signal: controller.signal, cache: "no-store" })
      .then(r => { if (!r.ok) throw new Error("Documentation unavailable."); return r.json() as Promise<Schema>; })
      .then(setSchema).catch(() => { if (!controller.signal.aborted) setError("API documentation could not be loaded."); });
    return () => controller.abort();
  }, []);

  async function run(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : "Request failed."); }
    finally { setBusy(false); }
  }
  async function post(path: string, body?: unknown) {
    return apiFetch<{ secret?: string; id?: string }>("/developer" + path, { method: "POST",
      ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
  }
  async function copy(text: string) {
    try { await navigator.clipboard.writeText(text); setNotice("Copied to clipboard."); }
    catch { setError("Clipboard unavailable. Select and copy the text manually."); }
  }
  function changeTab(t: Tab) { setTab(t); setError(""); setNotice(""); setSecret(""); setTestKey(""); setResult(""); }
  const operations = useMemo(() => Object.entries(schema?.paths || {}).flatMap(([path, methods]) =>
    Object.entries(methods).filter(([method]) => ["get", "post"].includes(method))
      .map(([method, op]) => ({ path, method, title: op.summary || path, category: op.tags?.at(-1) || "Other" })))
      .filter(op => (op.title + " " + op.path + " " + op.method).toLowerCase().includes(search.toLowerCase())), [schema, search]);
  const example = language === "cURL"
    ? "curl -H \"X-API-Key: $AGROVERSE_API_KEY\" \"" + partner + "/products?q=basmati&limit=20\""
    : language === "Python"
    ? "import os, urllib.request\nurl = \"" + partner + "/products?q=basmati&limit=20\"\nreq = urllib.request.Request(url, headers={\"X-API-Key\": os.environ[\"AGROVERSE_API_KEY\"]})\nprint(urllib.request.urlopen(req, timeout=15).read().decode())"
    : "const response = await fetch(\"" + partner + "/products?q=basmati&limit=20\", {\n  headers: { \"X-API-Key\": process.env.AGROVERSE_API_KEY }\n});\nconsole.log(await response.json());";

  function operationExample(path: string, method: string) {
    const url = origin + path + (method === "get" ? "?limit=20&offset=0" : "");
    const body = path.endsWith("/research") ? '{"topic":"Basmati rice trade"}'
      : '{"commodity":"Basmati rice","quantity":100,"unit":"MT","destination":"UAE"}';
    if (language === "cURL") return "curl " + (method === "post" ? "-X POST -H 'Content-Type: application/json' -H 'Idempotency-Key: example-request-001' --data '" + body + "' " : "") +
      '-H "X-API-Key: $AGROVERSE_API_KEY" "' + url + '"';
    if (language === "Python") return "import os, urllib.request\nheaders = {\"X-API-Key\": os.environ[\"AGROVERSE_API_KEY\"]}" +
      (method === "post" ? "\nheaders.update({\"Content-Type\": \"application/json\", \"Idempotency-Key\": \"example-request-001\"})" : "") +
      "\nreq = urllib.request.Request(" + JSON.stringify(url) + ", headers=headers" +
      (method === "post" ? ", data=" + JSON.stringify(body) + ".encode(), method=\"POST\"" : "") +
      ")\nprint(urllib.request.urlopen(req, timeout=15).read().decode())";
    return "const res = await fetch(" + JSON.stringify(url) + ", {\n  method: \"" + method.toUpperCase() +
      "\", headers: { \"X-API-Key\": process.env.AGROVERSE_API_KEY" +
      (method === "post" ? ', "Content-Type": "application/json", "Idempotency-Key": "example-request-001"' : "") +
      " }" + (method === "post" ? ", body: JSON.stringify(" + body + ")" : "") + "\n});\nconsole.log(await res.json());";
  }

  async function explore() {
    if (!/^agv_sbx_/.test(testKey)) throw new Error("Enter a sandbox key beginning with agv_sbx_. Live keys are never accepted here.");
    const start = performance.now();
    const params = new URLSearchParams({ limit: "20" });
    if (endpoint === "products" && query) params.set("q", query);
    const response = await fetch(partner + "/" + endpoint + "?" + params, {
      headers: { "X-API-Key": testKey }, credentials: "omit", cache: "no-store", redirect: "error",
      signal: AbortSignal.timeout(15000)
    });
    const body: unknown = await response.json();
    setResult(response.status + " · " + Math.round(performance.now() - start) + " ms\n" + JSON.stringify(body, null, 2));
    await refresh();
  }

  return <main className="dev-portal">
    <aside className="dev-sidebar">
      <span className="dev-eyebrow">AGROVERSE / PARTNERS</span>
      <h2>Developer portal</h2>
      <nav aria-label="Developer portal">{tabs.map(t => <button key={t} className={tab === t ? "active" : ""}
        aria-current={tab === t ? "page" : undefined} onClick={() => changeTab(t)}>{t}</button>)}</nav>
    </aside>
    <div className="dev-main">
      <header><span className="dev-eyebrow">Developer workspace</span><h1>{tab}</h1>
        <p>Build agricultural sourcing integrations with scoped access and an isolated sandbox.</p></header>
      {error && <p className="dev-error" role="alert">{error} {!data && <button onClick={() => void run(refresh)}>Retry</button>}</p>}
      {notice && <p role="status" className="dev-notice">{notice}</p>}
      {!data && !error && <p role="status">Loading workspace…</p>}
      {secret && <section className="dev-card dev-secret"><h2>Copy your new key now</h2>
        <p>This secret is shown once. Store it in your server-side secret manager.</p>
        <pre>{secret}</pre><div className="dev-actions"><button className="btn-primary" onClick={() => void copy(secret)}>Copy key</button>
        <button className="btn-secondary" onClick={() => setSecret("")}>Dismiss</button></div></section>}
      {data && tab === "Overview" && <>
        <div className="dev-grid">
          {[["Applications", data.apps.length], ["Active keys", data.keys.filter(k => !k.revoked_at && new Date(k.expires_at) > new Date()).length],
            ["Requests · " + days + " days", usage?.total ?? "—"]].map(([label, value]) =>
            <section className="dev-card" key={label}><span>{label}</span><strong className="dev-stat">{value}</strong></section>)}
        </div>
        <section className="dev-card"><h2>Start an integration</h2>
          <p>Create an application, issue a read-only sandbox key, then try a request in the explorer.</p>
          <div className="dev-actions"><button className="btn-primary" onClick={() => changeTab("API keys")}>Manage keys</button>
          <button className="btn-secondary" onClick={() => changeTab("Quickstart")}>Read quickstart</button></div></section>
        <section className="dev-card"><h2>Access controls</h2><p>Keys are scoped to this organization. Sandbox data is synthetic.
          Live read access is {data.live_enabled ? "enabled by the operator" : "disabled"}.</p>
          <p>Limits · Up to {data.key_rpm} requests per key/minute · {data.effective_org_rpm} per organization/minute.</p></section>
      </>}
      {data && tab === "API keys" && <>
        <section className="dev-card"><h2>Sandbox applications</h2>
          {data.apps.map(a => <div className="dev-row" key={a.id}><span>{a.name}</span>
            <button disabled={busy} className="btn-secondary" onClick={() => {
              if (window.confirm("Reset this application’s synthetic RFQs and research runs?")) void run(async () => {
                await post("/apps/" + a.id + "/reset"); setNotice("Sandbox reset."); await refresh();
              });
            }}>Reset sandbox</button></div>)}
          <form className="dev-actions" onSubmit={e => { e.preventDefault(); void run(async () => {
            const a = await post("/apps", { name: appName }); setAppName(""); setAppId(a.id || ""); await refresh(); setNotice("Application created.");
          }); }}><label>Application name<input required minLength={2} maxLength={100} value={appName} onChange={e => setAppName(e.target.value)} /></label>
            <button className="btn-primary" disabled={busy}>Create application</button></form></section>
        <section className="dev-card"><h2>Create scoped key</h2>
          <form className="dev-form" onSubmit={e => { e.preventDefault(); void run(async () => {
            const r = await post("/keys", { app_id: appId, name: keyName, scopes, environment, expires_in_days: expiry,
              ...(keyLimit ? { requests_per_minute: Number(keyLimit) } : {}) });
            setSecret(r.secret || ""); setKeyName(""); setKeyLimit(""); await refresh(); setNotice("API key created.");
          }); }}>
            <label>Application<select required value={appId} onChange={e => setAppId(e.target.value)}><option value="">Select application</option>
              {data.apps.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
            <label>Key name<input required minLength={2} maxLength={100} value={keyName} onChange={e => setKeyName(e.target.value)} /></label>
            {data.live_enabled && <label>Environment<select value={environment} onChange={e => {
              const next = e.target.value === "live" ? "live" : "sandbox";
              setEnvironment(next); setScopes(old => next === "live" ? old.filter(s => data.live_scopes.includes(s)) : old);
            }}><option value="sandbox">Sandbox</option><option value="live">Live read access</option></select></label>}
            <label>Expires in days<input type="number" min={1} max={365} required value={expiry} onChange={e => setExpiry(Number(e.target.value))} /></label>
            <label>Requests per minute<input type="number" min={1} max={data.key_rpm} placeholder={"Default " + data.key_rpm}
              value={keyLimit} onChange={e => setKeyLimit(e.target.value)} /></label>
            <fieldset><legend>Permissions</legend><div className="dev-checks">{(environment === "live" ? data.live_scopes : data.scopes).map(s => <label key={s}>
              <input type="checkbox" checked={scopes.includes(s)} onChange={e => setScopes(old => e.target.checked ? [...old, s] : old.filter(x => x !== s))} />{s}</label>)}</div></fieldset>
            <button className="btn-primary" disabled={busy || !scopes.length || !appId}>Create {environment} key</button>
          </form></section>
        <section className="dev-card"><h2>Issued keys</h2>{!data.keys.length && <p>No keys have been issued.</p>}
          {data.keys.map(k => <div className="dev-key" key={k.id}><strong>{k.name} · {k.environment}</strong>
            <p>Prefix {k.prefix} · {k.revoked_at ? "Revoked" : new Date(k.expires_at) <= new Date() ? "Expired" : "Active"}</p>
            <p>{k.scopes.join(", ")} · Expires {date(k.expires_at)} · Last used {date(k.last_used_at)}</p>
            {!k.revoked_at && new Date(k.expires_at) > new Date() && <div className="dev-actions">
              <button disabled={busy} className="btn-secondary" onClick={() => { if (window.confirm("Rotate this key? The old key will stop working immediately.")) void run(async () => {
                const r = await post("/keys/" + k.id + "/rotate"); setSecret(r.secret || ""); await refresh(); setNotice("Key rotated.");
              }); }}>Rotate</button>
              <button disabled={busy} className="btn-secondary" onClick={() => { if (window.confirm("Revoke this key immediately?")) void run(async () => {
                await post("/keys/" + k.id + "/revoke"); await refresh(); setNotice("Key revoked.");
              }); }}>Revoke</button></div>}
            {!k.revoked_at && <details><summary>Key limit · {k.requests_per_minute ?? data.key_rpm}/min</summary>
              <form className="dev-actions" onSubmit={e => {
                e.preventDefault(); const limit = Number(new FormData(e.currentTarget).get("limit"));
                void run(async () => { await apiFetch("/developer/keys/" + k.id + "/limit", {
                  method: "PUT", body: JSON.stringify({ requests_per_minute: limit }) }); await refresh(); setNotice("Key limit updated."); });
              }}><label>Requests per minute<input name="limit" type="number" min={1} max={data.key_rpm} required
                defaultValue={k.requests_per_minute ?? data.key_rpm} /></label><button className="btn-secondary" disabled={busy}>Save limit</button></form>
            </details>}</div>)}</section>
        <section className="dev-card"><h2>Organization rate limit</h2>
          <form className="dev-actions" onSubmit={e => {
            e.preventDefault(); const limit = Number(new FormData(e.currentTarget).get("limit"));
            void run(async () => { await apiFetch("/developer/limits", { method: "PUT",
              body: JSON.stringify({ requests_per_minute: limit }) }); await refresh(); setNotice("Organization limit updated."); });
          }}><label>Requests per minute<input name="limit" type="number" min={1} max={data.org_rpm}
            defaultValue={data.effective_org_rpm} key={data.effective_org_rpm} required /></label>
            <button className="btn-secondary" disabled={busy}>Save limit</button></form></section>
      </>}
      {tab === "Documentation" && <section className="dev-card"><h2>Partner API v1</h2>
        <label>Search endpoints<input value={search} onChange={e => setSearch(e.target.value)} placeholder="Products, RFQs…" /></label>
        <label>Example language<select value={language} onChange={e => setLanguage(e.target.value)}>
          {["cURL", "Python", "JavaScript"].map(l => <option key={l}>{l}</option>)}</select></label>
        {!schema && <p>Loading OpenAPI schema…</p>}
        {["Marketplace", "Trade", "Logistics", "Research", "Other"].map(category => operations.some(op => op.category === category) &&
          <div key={category}><h3>{category}</h3>{operations.filter(op => op.category === category).map(op => <details className="dev-operation" key={op.method + op.path}><summary>
          <b>{op.method.toUpperCase()}</b> {op.path} · {op.title}</summary>
          <pre>{JSON.stringify(schema?.paths[op.path][op.method], null, 2)}</pre>
          <pre>{operationExample(op.path, op.method)}</pre>
          <button className="btn-secondary" onClick={() => void copy(operationExample(op.path, op.method))}>Copy example</button></details>)}</div>)}
        <details className="dev-operation"><summary>Request and response schemas</summary>
          <pre>{JSON.stringify(schema?.components?.schemas || {}, null, 2)}</pre></details>
        <p>Authenticate with the X-API-Key header. List endpoints accept limit (1–100) and offset. Errors use HTTP status codes.
          Retry 429 after Retry-After. Writes require Idempotency-Key.</p>
        <a className="btn-secondary" href={partner + "/openapi.json"} target="_blank" rel="noreferrer">Open OpenAPI JSON</a></section>}
      {tab === "Sandbox explorer" && <section className="dev-card"><h2>Run a sandbox request</h2>
        <p>Only synthetic read endpoints are available here. The key stays in memory until you leave this tab.</p>
        <form className="dev-form" onSubmit={e => { e.preventDefault(); void run(explore); }}>
          <label>Sandbox API key<input type="password" autoComplete="off" required value={testKey} onChange={e => setTestKey(e.target.value)} /></label>
          <label>GET endpoint<select value={endpoint} onChange={e => setEndpoint(e.target.value)}>
            {["products", "suppliers", "buyers", "rfqs", "shipments", "research"].map(v => <option key={v}>{v}</option>)}</select></label>
          {endpoint === "products" && <label>Search query<input value={query} onChange={e => setQuery(e.target.value)} maxLength={100} /></label>}
          <button className="btn-primary" disabled={busy}>Send sandbox request</button></form>
        {result && <pre role="status">{result}</pre>}</section>}
      {tab === "Usage" && <section className="dev-card"><h2>Request activity</h2>
        <label>Reporting window<select value={days} onChange={e => setDays(Number(e.target.value))}>{[7, 30, 90, 365].map(d => <option key={d} value={d}>{d} days</option>)}</select></label>
        <p>{usage?.total ?? 0} requests · {usage?.successful ?? 0} successful · {usage?.failed ?? 0} failed · {usage?.rate_limited ?? 0} rate limited</p>
        <div className="dev-table"><table><thead><tr><th>Endpoint</th><th>Key</th><th>Status</th><th>Count</th><th>Mean ms</th></tr></thead>
        <tbody>{usage?.items.map((r, i) => <tr key={i}><td>{r.endpoint}</td><td>{r.key_id.slice(0, 8)}</td>
          <td>{r.status}</td><td>{r.count}</td><td>{r.average_ms}</td></tr>)}</tbody></table></div>
        <button className="btn-secondary" onClick={() => void run(async () => {
          const blob = await apiFetch<Blob>("/developer/usage.csv?days=" + days, { responseType: "blob" });
          const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = "api-usage.csv"; a.click(); URL.revokeObjectURL(url);
        })}>Export CSV</button></section>}
      {tab === "Quickstart" && <section className="dev-card"><h2>Make your first request</h2>
        <ol><li>Create a sandbox application and read-only key.</li><li>Set AGROVERSE_API_KEY in your server environment.</li>
        <li>Run the example below, then paginate using limit and offset.</li><li>Rotate or revoke keys from API keys.</li></ol>
        <label>Example language<select value={language} onChange={e => setLanguage(e.target.value)}>
          {["cURL", "Python", "JavaScript"].map(l => <option key={l}>{l}</option>)}</select></label>
        <pre>{example}</pre><button className="btn-secondary" onClick={() => void copy(example)}>Copy example</button>
        <p>Keep keys out of browsers and source control. On 401, check expiration and rotation. On 403, review scopes.
          Retry reads with bounded backoff. Retry writes only with the same idempotency key and payload.</p></section>}
    </div>
  </main>;
}

