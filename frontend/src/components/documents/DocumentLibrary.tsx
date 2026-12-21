"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { FileText, Upload } from "lucide-react";
import { documentApi, documentKinds, human, type Difference, type DocumentRow } from "@/lib/document-intelligence";

const statuses = ["queued", "processing", "ready_for_review", "needs_correction", "approved", "rejected", "failed"];
export function DocumentLibrary() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<{ items: DocumentRow[]; total: number } | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [uploadKind, setUploadKind] = useState<string>("commercial_invoice");
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [diff, setDiff] = useState<Difference[] | null>(null);
  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      const p = new URLSearchParams({ q, kind, status, offset: String(offset), limit: "20" });
      if (since) p.set("since", since + "T00:00:00Z");
      if (until) p.set("until", until + "T23:59:59Z");
      void documentApi.list(p).then(r => { if (active) { setData(r); setError(""); } })
        .catch(e => { if (active) setError(e instanceof Error ? e.message : "Could not load documents."); });
    }, 200);
    return () => { active = false; window.clearTimeout(timer); };
  }, [q, kind, status, since, until, offset, refresh]);
  useEffect(() => {
    if (!data?.items.some(d => d.status === "queued" || d.status === "processing")) return;
    const timer = window.setInterval(() => setRefresh(n => n+1), 5000);
    return () => window.clearInterval(timer);
  }, [data]);
  async function upload(e: React.FormEvent) {
    e.preventDefault();
    if (!file || uploading) return;
    if (!/\.(pdf|png|jpe?g|webp|docx|csv|xlsx|txt)$/i.test(file.name) || !file.size || file.size > 20*1024*1024) {
      setError("Choose a supported nonempty file up to 20 MB."); return;
    }
    setUploading(true); setError("");
    try { const row = await documentApi.upload(file, uploadKind); router.push("/document-intelligence/" + row.id); }
    catch (e) { setError(e instanceof Error ? e.message : "Upload failed."); }
    finally { setUploading(false); }
  }
  function toggle(id: string) {
    setDiff(null);
    setSelected(old => old.includes(id) ? old.filter(x => x !== id) : old.length < 2 ? [...old, id] : old);
  }
  async function compare() {
    try { setDiff(await documentApi.compare(selected[0], selected[1])); setError(""); }
    catch (e) { setError(e instanceof Error ? e.message : "Comparison failed."); }
  }
  const reset = () => setOffset(0);
  return <main className="di-page">
    <header><p className="di-kicker">Trade workspace</p><h1>Document Intelligence</h1>
      <p>Extract, review and compare private agricultural trade documents.</p></header>
    <form className="di-panel di-upload" onSubmit={upload}>
      <div><h2><Upload size={19} aria-hidden="true" /> Upload a document</h2>
        <p>Files stay private. Local extraction creates a draft for human review.</p></div>
      <label>Document type<select value={uploadKind} onChange={e => setUploadKind(e.target.value)}>
        {documentKinds.map(k => <option key={k} value={k}>{human(k)}</option>)}</select></label>
      <label>File<input type="file" required accept=".pdf,.png,.jpg,.jpeg,.webp,.docx,.csv,.xlsx,.txt"
        onChange={e => setFile(e.target.files?.[0] || null)} /></label>
      <button className="btn-primary" disabled={!file || uploading}>{uploading ? "Uploading…" : "Upload and queue"}</button>
    </form>
    <section className="di-panel">
      <h2>Document library</h2>
      <div className="di-filters">
        <label>Search filename or text<input value={q} onChange={e => {setQ(e.target.value); reset();}} /></label>
        <label>Type<select value={kind} onChange={e => {setKind(e.target.value); reset();}}><option value="">All types</option>
          {documentKinds.map(k => <option key={k} value={k}>{human(k)}</option>)}</select></label>
        <label>Status<select value={status} onChange={e => {setStatus(e.target.value); reset();}}><option value="">All statuses</option>
          {statuses.map(s => <option key={s} value={s}>{human(s)}</option>)}</select></label>
        <label>From<input type="date" value={since} onChange={e => {setSince(e.target.value); reset();}} /></label>
        <label>Through<input type="date" value={until} onChange={e => {setUntil(e.target.value); reset();}} /></label>
      </div>
      {error && <p role="alert" className="di-error">{error} <button onClick={() => setRefresh(n => n+1)}>Refresh</button></p>}
      {!data ? <p role="status">Loading documents…</p> : !data.items.length ? <p>No documents match. Upload a file or change the filters.</p> :
        <ul className="di-list">{data.items.map(d => <li key={d.id}><FileText size={20} aria-hidden="true" />
          <div><Link href={"/document-intelligence/" + d.id}>{d.filename}</Link>
            <p>{human(d.kind)} · {new Date(d.created_at).toLocaleDateString()} · {human(d.status)}</p></div>
          <label className="di-check"><input type="checkbox" checked={selected.includes(d.id)}
            disabled={!selected.includes(d.id) && (selected.length >= 2 || ["queued","processing","failed"].includes(d.status))}
            onChange={() => toggle(d.id)} /> Compare</label></li>)}</ul>}
      <div className="di-actions"><button disabled={!offset} onClick={() => setOffset(Math.max(0, offset-20))}>Previous</button>
        <span>{data?.total ?? 0} documents</span><button disabled={!data || offset+20 >= data.total} onClick={() => setOffset(offset+20)}>Next</button>
        <button disabled={selected.length !== 2} onClick={() => void compare()}>Compare selected</button>
        {selected.length > 0 && <button onClick={() => {setSelected([]); setDiff(null);}}>Clear selection</button>}</div>
      {diff && <div className="di-table-wrap"><h3>Comparison</h3><table><thead><tr><th>Field</th><th>First document</th>
        <th>Second document</th><th>Result</th></tr></thead><tbody>{diff.map(d => <tr key={d.field}>
          <th>{human(d.field)}</th><td>{String(typeof d.left === "object" ? JSON.stringify(d.left) : d.left ?? "Missing")}</td>
          <td>{String(typeof d.right === "object" ? JSON.stringify(d.right) : d.right ?? "Missing")}</td>
          <td>{human(d.status)}</td></tr>)}</tbody></table><p>Differences require human review. Units are not converted.</p></div>}
    </section>
  </main>;
}
