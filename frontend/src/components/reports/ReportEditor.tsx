"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowDown, ArrowUp, ArrowUpRight, Download, Plus, Trash2 } from "lucide-react";
import { reportsApi, saveBlob, type Report, type ReportInput, type ReportStatus, type Section, type Source } from "@/lib/research-reports";
import { saveWorkspaceRfqFields } from "@/lib/trade-draft";
import { askApi } from "@/lib/ask-api";

const errorText = (e: unknown) => e instanceof Error ? e.message : "Request failed. Try again.";
const payload = (r: Report): ReportInput => ({ title: r.title, commodity: r.commodity, country: r.country,
  status: r.status, sections: r.sections, version: r.version });
const fingerprint = (r: ReportInput) => JSON.stringify({ ...r, version: 0 });

function safeLink(url?: string | null) {
  if (!url) return undefined;
  if (url === "/business-intelligence") return url;
  if (/^\/products\/[a-f0-9-]+$/i.test(url)) return url;
  try { const parsed = new URL(url); return ["https:", "http:"].includes(parsed.protocol) && !parsed.username && !parsed.password ? url : undefined; }
  catch { return undefined; }
}

function Inline({ text, sources, inspect }: { text: string; sources: Source[]; inspect: (n: number) => void }) {
  return <>{text.split(/(\[\d+\])/g).map((part, i) => {
    const match = /^\[(\d+)\]$/.exec(part);
    return match && sources.some(s => s.number === Number(match[1])) ?
      <button className="report-citation" key={i} onClick={() => inspect(Number(match[1]))}>{part}</button> : <span key={i}>{part}</span>;
  })}</>;
}

function SectionPreview({ section, sources, inspect }: { section: Section; sources: Source[]; inspect: (n: number) => void }) {
  const lines = section.body.split("\n");
  const blocks: React.ReactNode[] = [];
  const inline = (text: string) => <Inline text={text} sources={sources} inspect={inspect} />;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) continue;
    if (line.includes("|") && i+1 < lines.length && /^[\s|:-]+$/.test(lines[i+1])) {
      const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());
      const head = cells(line); const rows: string[][] = []; i++;
      while (i+1 < lines.length && lines[i+1].includes("|")) rows.push(cells(lines[++i]));
      blocks.push(<div className="report-table-wrap" key={i}><table><thead><tr>{head.map((c, n) => <th key={n}>{inline(c)}</th>)}</tr></thead>
        <tbody>{rows.map((row, n) => <tr key={n}>{row.map((c, j) => <td key={j}>{inline(c)}</td>)}</tr>)}</tbody></table></div>);
    } else if (/^#{1,6} /.test(line)) blocks.push(<h4 key={i}>{inline(line.replace(/^#{1,6} /, ""))}</h4>);
    else if (/^[-*] /.test(line)) blocks.push(<p className="report-bullet" key={i}>• {inline(line.slice(2))}</p>);
    else blocks.push(<p key={i}>{inline(line)}</p>);
  }
  return <>{blocks}</>;
}

export function ReportEditor({ id }: { id: string }) {
  const router = useRouter();
  const [report, setReport] = useState<Report | null>(null);
  const [draft, setDraft] = useState<ReportInput | null>(null);
  const [error, setError] = useState("");
  const [saveStatus, setSaveStatus] = useState("Loading…");
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [preview, setPreview] = useState(false);
  const [panel, setPanel] = useState<"sources" | "history" | "sharing">("sources");
  const [selectedSource, setSelectedSource] = useState<number | null>(null);
  const [passage, setPassage] = useState<{ number: number; text: string } | null>(null);
  const [history, setHistory] = useState<Awaited<ReturnType<typeof reportsApi.versions>>>([]);
  const [shareId, setShareId] = useState("");
  const [shareRole, setShareRole] = useState<"viewer" | "editor">("viewer");
  const [members, setMembers] = useState<Array<{ id: string; name: string; can_edit: boolean }>>([]);
  const [savedFingerprint, setSavedFingerprint] = useState("");
  const lock = useRef(false);
  const version = useRef(1);
  const apply = useCallback((r: Report) => {
    const value = payload(r);
    version.current = r.version; setSavedFingerprint(fingerprint(value));
    setReport(r); setDraft(value); setConflict(false); setSaveStatus("Saved"); setError("");
  }, []);
  const load = useCallback(async () => {
    try { apply(await reportsApi.get(id)); }
    catch (e) { setError(errorText(e)); setSaveStatus("Unable to load"); }
  }, [id, apply]);
  useEffect(() => {
    let active = true;
    void reportsApi.get(id).then(r => { if (active) apply(r); }).catch(e => {
      if (active) { setError(errorText(e)); setSaveStatus("Unable to load"); }
    });
    return () => { active = false; };
  }, [id, apply]);

  const save = useCallback(async (value: ReportInput, status: ReportStatus = value.status) => {
    if (lock.current) return false;
    lock.current = true; setSaving(true); setSaveStatus("Saving…");
    const request = { ...value, status, version: version.current, ...(status === "finalized" ? { review_confirmed: true } : {}) };
    try {
      const updated = await reportsApi.update(id, request);
      version.current = updated.version; setSavedFingerprint(fingerprint({ ...request, review_confirmed: undefined }));
      setReport(updated); setError(""); setSaveStatus("Saved");
      if (status !== value.status) setDraft({ ...value, status, version: updated.version });
      return true;
    } catch (e) {
      const message = errorText(e);
      if (typeof e === "object" && e !== null && "status" in e && e.status === 409) {
        setConflict(true); setSaveStatus("Conflict");
      } else setSaveStatus("Save failed");
      setError(message); return false;
    } finally { lock.current = false; setSaving(false); }
  }, [id]);

  useEffect(() => {
    if (!draft || !report || report.role === "viewer" || draft.status !== "draft" || conflict ||
        fingerprint(draft) === savedFingerprint || saving || saveStatus === "Save failed") return;
    const timer = window.setTimeout(() => { void save(draft); }, 900);
    return () => window.clearTimeout(timer);
  }, [draft, report, conflict, saving, save, savedFingerprint, saveStatus]);
  useEffect(() => {
    const before = (e: BeforeUnloadEvent) => {
      if (draft && fingerprint(draft) !== savedFingerprint) { e.preventDefault(); e.returnValue = ""; }
    };
    window.addEventListener("beforeunload", before);
    return () => window.removeEventListener("beforeunload", before);
  }, [draft, savedFingerprint]);
  function changeSection(index: number, patch: Partial<Section>) {
    setDraft(d => d && ({ ...d, sections: d.sections.map((s, i) => i === index ? { ...s, ...patch, edited: true } : s) }));
  }
  function move(index: number, direction: number) {
    setDraft(d => {
      if (!d) return d;
      const sections = [...d.sections]; const target = index+direction;
      if (target < 0 || target >= sections.length) return d;
      [sections[index], sections[target]] = [sections[target], sections[index]];
      return { ...d, sections };
    });
  }
  async function changePanel(next: typeof panel) {
    setPanel(next); setError("");
    if (next === "history") {
      try { setHistory(await reportsApi.versions(id)); } catch (e) { setError(errorText(e)); }
    }
    if (next === "sharing" && report?.role === "owner") {
      try { setMembers(await reportsApi.members()); } catch (e) { setError(errorText(e)); }
    }
  }
  async function restore(v: number) {
    if (!window.confirm("Restore this version as a new draft? Current history will be preserved.")) return;
    try { apply(await reportsApi.restore(id, v, version.current)); await changePanel("history"); }
    catch (e) { setError(errorText(e)); }
  }
  async function share(user: string, role: "viewer" | "editor" | null) {
    if (!window.confirm(role ? "Share this report and its version history with this workspace member?" : "Revoke this member's access?")) return;
    try { const r = await reportsApi.share(id, user, role); setReport(r); setShareId(""); setError(""); }
    catch (e) { setError(errorText(e)); }
  }
  async function download(format: "pdf" | "csv" | "md") {
    if (draft && fingerprint(draft) !== savedFingerprint && !(await save(draft))) return;
    try { saveBlob(await reportsApi.export(id, format), "agroverse-report-" + id + "." + format); }
    catch (e) { setError(errorText(e)); }
  }
  async function saveTemplate() {
    const name = window.prompt("Name this reusable section template");
    if (!name?.trim()) return;
    const share = report?.role === "owner" && window.confirm("Share these section headings with your organization? Cancel keeps the template private.");
    if (draft && fingerprint(draft) !== savedFingerprint && !(await save(draft))) return;
    try { await reportsApi.saveTemplate(id, name.trim(), Boolean(share)); setError(""); setSaveStatus("Template saved"); }
    catch (e) { setError(errorText(e)); }
  }
  async function openPassage(source: Source) {
    if (!source.document_id) return;
    try {
      const result = await askApi.getDocumentChunks(source.document_id, { chunk_index: source.chunk_index, page_number: source.page_number });
      setPassage({ number: source.number, text: result.chunks.map(c => c.content).join("\n\n") || "Passage unavailable." });
    } catch (e) { setError(errorText(e)); }
  }
  if (!report || !draft) return <main className="reports-page"><Link href="/research-reports">← Research Reports</Link>
    <p role={error ? "alert" : "status"}>{error || "Loading report…"}</p>{error && <button onClick={() => void load()}>Retry</button>}</main>;
  const editable = report.role !== "viewer" && draft.status === "draft";
  const activeSource = report.sources.find(s => s.number === selectedSource);
  function inspect(n: number) { setSelectedSource(n); setPanel("sources"); }
  return <main className="reports-page report-editor">
    <Link href="/research-reports" className="report-back">← Research Reports</Link>
    <header className="reports-heading"><div><p className="report-eyebrow">Report workspace · Version {report.version}</p>
      <h1>{draft.title}</h1><p role="status">{draft.status} · {saveStatus}</p></div>
      <div className="report-actions"><button onClick={() => setPreview(!preview)}>{preview ? "Edit report" : "Print preview"}</button>
        <button disabled={saving} onClick={() => void download("pdf")}><Download size={16} /> PDF</button>
        <button disabled={saving} onClick={() => void download("md")}>Markdown</button>
        <button disabled={saving} onClick={() => void download("csv")}>CSV tables</button></div></header>
    {error && <div className="report-error" role="alert">{error} {conflict ? <>
      <button onClick={() => { if (window.confirm("Discard local edits and load the latest version?")) void load(); }}>Reload latest</button>
      <button onClick={() => { if (draft) void navigator.clipboard.writeText(JSON.stringify(draft, null, 2)); }}>Copy local draft</button>
    </> : <button onClick={() => { if (draft && editable) void save(draft); }}>Retry save</button>}</div>}
    <div className="report-editor-grid">
      <aside className="report-panel report-outline"><h2>Outline</h2>
        <nav aria-label="Report outline">{draft.sections.map(s => <a key={s.id} href={"#section-" + s.id}>{s.title}</a>)}</nav></aside>
      <section className="report-paper" aria-label={preview ? "Print preview" : "Report editor"}>
        {!preview && editable && <div className="report-fields"><label>Report title<input maxLength={200} value={draft.title}
          onChange={e => setDraft({ ...draft, title: e.target.value })} /></label>
          <label>Commodity<input maxLength={100} value={draft.commodity} onChange={e => setDraft({ ...draft, commodity: e.target.value })} /></label>
          <label>Country<input maxLength={100} value={draft.country} onChange={e => setDraft({ ...draft, country: e.target.value })} /></label></div>}
        {draft.sections.map((s, i) => <section key={s.id} id={"section-" + s.id} className="report-section">
          {!preview && editable ? <>
            <div className="report-section-tools"><label>Section heading<input maxLength={160} value={s.title}
              onChange={e => changeSection(i, { title: e.target.value })} /></label>
              <button aria-label={"Move " + s.title + " up"} disabled={!i} onClick={() => move(i, -1)}><ArrowUp size={16} /></button>
              <button aria-label={"Move " + s.title + " down"} disabled={i === draft.sections.length-1} onClick={() => move(i, 1)}><ArrowDown size={16} /></button>
              <button aria-label={"Remove " + s.title} disabled={draft.sections.length === 1}
                onClick={() => { if (window.confirm("Remove this section?")) setDraft({ ...draft, sections: draft.sections.filter((_, n) => n !== i) }); }}><Trash2 size={16} /></button></div>
            <label>Content · Markdown supported<textarea rows={Math.min(18, Math.max(4, s.body.split("\n").length+1))}
              maxLength={50000} value={s.body} onChange={e => changeSection(i, { body: e.target.value })} /></label>
            {report.citation_review.find(r => r.section_id === s.id)?.needs_review && <small>Edited claims need human evidence review.</small>}
          </> : <><h2>{s.title}</h2><SectionPreview section={s} sources={report.sources} inspect={inspect} /></>}
        </section>)}
        {!preview && editable && <div className="report-actions">
          <button disabled={draft.sections.length >= 40} onClick={() => setDraft({ ...draft, sections: [...draft.sections,
            { id: crypto.randomUUID(), title: "New section", body: "", edited: true }] })}><Plus size={16} /> Add section</button>
          <button className="report-primary" disabled={saving || conflict || draft.title.trim().length < 3}
            onClick={() => { if (window.confirm("Finalize this version? Review all claims and citations first.")) void save(draft, "finalized"); }}>Finalize</button>
          <button disabled={saving || conflict} onClick={() => void saveTemplate()}>Save as template</button>
        </div>}
        {draft.status === "finalized" && report.role !== "viewer" && <button disabled={saving}
          onClick={() => void save(draft, "draft")}>Reopen as draft</button>}
        {!preview && <button onClick={() => {
          if (saveWorkspaceRfqFields({ commodity: draft.commodity, destination: draft.country })) router.push("/rfqs?compose=1");
          else setError("Could not prepare the RFQ. Open RFQs to enter the requirements manually.");
        }}>Prepare RFQ draft</button>}
        {preview && <section><h2>Sources and references</h2>{report.sources.length ? report.sources.map(s =>
          <p key={s.number}>[{s.number}] {s.title} · {s.retrieved_at || "Retrieval date unknown"}</p>) : <p>No recorded sources.</p>}</section>}
      </section>
      <aside className="report-panel report-side">
        <div className="report-tabs">{(["sources", "history", "sharing"] as const).map(p =>
          <button key={p} aria-pressed={panel === p} onClick={() => void changePanel(p)}>{p}</button>)}</div>
        {panel === "sources" && <><h2>Sources</h2><p>References are preserved across edits. Check edited claims against the original evidence.</p>
          {report.citation_review.some(r => r.unknown.length > 0) && <p className="report-error">Unknown citation numbers in the saved draft.</p>}
          {report.citation_review.some(r => r.stale_sources.length > 0) && <p className="report-error">Some references were retrieved over a year ago. Recheck their freshness.</p>}
          {report.sources.length ? report.sources.map(s => <button key={s.number} className="report-source-card"
            aria-pressed={selectedSource === s.number} onClick={() => setSelectedSource(s.number)}>[{s.number}] {s.title}
            <small>{s.private ? "Private record" : "Recorded source"} · {s.retrieved_at || "Date unknown"}</small></button>) : <p>No sources recorded.</p>}
          {activeSource && <div className="report-source-preview"><h3>{activeSource.title}</h3>
            {activeSource.excerpt && <p>{activeSource.excerpt}</p>}
            {activeSource.provider && <p>ASK runtime · {activeSource.provider}</p>}
            {safeLink(activeSource.url) && <a href={safeLink(activeSource.url)} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1">Open source <ArrowUpRight size={14} aria-hidden="true" /></a>}
            <p>Published {activeSource.published_at || "date unknown"}</p>
            {activeSource.document_id && (activeSource.chunk_index != null || activeSource.page_number != null) &&
              <button onClick={() => void openPassage(activeSource)}>Open authorized passage</button>}
            {passage?.number === activeSource.number && <p className="whitespace-pre-wrap">{passage.text}</p>}
          </div>}</>}
        {panel === "history" && <><h2>Version history</h2>{history.map(v => <p key={v.version}>Version {v.version} · {new Date(v.created_at).toLocaleString()}<br />
          <small>{v.actor_name || v.actor_id || "Unknown actor"}</small> {report.role !== "viewer" && <button disabled={saving || conflict ||
            fingerprint(draft) !== savedFingerprint} onClick={() => void restore(v.version)}>Restore</button>}</p>)}</>}
        {panel === "sharing" && <><h2>Workspace access</h2>{report.role !== "owner" ? <p>Only the owner can manage access.</p> : <>
          <p>Sharing exposes the report and its history to the selected member. Private source records cannot be shared.</p>
          <label>Workspace member<select value={shareId} onChange={e => {
            setShareId(e.target.value);
            if (!members.find(m => m.id === e.target.value)?.can_edit) setShareRole("viewer");
          }}>
            <option value="">Select a member</option>{members.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select></label>
          <label>Access<select value={shareRole} onChange={e => setShareRole(e.target.value as "viewer" | "editor")}>
            <option value="viewer">Viewer</option><option value="editor" disabled={!members.find(m => m.id === shareId)?.can_edit}>Editor</option></select></label>
          <button disabled={!shareId.trim()} onClick={() => void share(shareId.trim(), shareRole)}>Grant access</button>
          {Object.entries(report.grants).map(([user, role]) => <p key={user}>{user} · {role} <button onClick={() => void share(user, null)}>Revoke</button></p>)}
        </>}</>}
      </aside>
    </div>
  </main>;
}
