"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { documentApi, download, fieldNames, human, itemFields, type DocumentDetail } from "@/lib/document-intelligence";

const targetKinds = ["rfq", "quotation", "order", "shipment", "supplier_profile", "research_report"];
export function DocumentReview({ id }: { id: string }) {
  const router = useRouter();
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [values, setValues] = useState<Record<string, string | null>>({});
  const [items, setItems] = useState<Array<Record<string, string | null>>>([]);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState("");
  const [previewError, setPreviewError] = useState("");
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(100);
  const [focusField, setFocusField] = useState("");
  const [targetKind, setTargetKind] = useState("order");
  const [targets, setTargets] = useState<Array<{ id: string; label: string }>>([]);
  const [links, setLinks] = useState<Array<{ record_type: string; record_id: string; created_at: string }>>([]);
  const [targetId, setTargetId] = useState("");
  const [proposal, setProposal] = useState<{ record?: string; effect?: string } | null>(null);

  function apply(d: DocumentDetail) {
    setDoc(d);
    const source = d.reviewed || d.extracted;
    setValues(Object.fromEntries(Object.entries(source.fields || {}).map(([k, v]) => [k, v.value])));
    setItems((source.line_items || []).map((item, index) => ({
      ...Object.fromEntries(itemFields.map(k => [k, item[k] == null ? null : String(item[k])])),
      source_index: d.reviewed ? (item.source_index == null ? null : String(item.source_index)) : String(index),
    })));
    setDirty(false);
  }
  useEffect(() => {
    let active = true;
    void documentApi.get(id).then(d => { if (active) { apply(d); setError(""); } })
      .catch(e => { if (active) setError(e instanceof Error ? e.message : "Could not load document."); });
    return () => { active = false; };
  }, [id, refresh]);
  useEffect(() => {
    let active = true; let url = "";
    void documentApi.original(id).then(blob => {
      if (!active) return;
      url = URL.createObjectURL(blob); setPreview(url);
    }).catch(e => { if (active) setPreviewError(e instanceof Error ? e.message : "Preview unavailable."); });
    return () => { active = false; if (url) URL.revokeObjectURL(url); };
  }, [id]);
  useEffect(() => {
    if (!doc || !["queued", "processing"].includes(doc.status)) return;
    const timer = window.setInterval(() => setRefresh(n => n+1), 5000);
    return () => window.clearInterval(timer);
  }, [doc]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  useEffect(() => {
    if (doc?.status !== "approved") return;
    let active = true;
    void documentApi.targets(targetKind).then(t => { if (active) { setTargets(t); setTargetId(""); setProposal(null); } })
      .catch(e => { if (active) { setTargets([]); setError(e instanceof Error ? e.message : "Could not load records."); } });
    return () => { active = false; };
  }, [doc?.status, targetKind]);
  useEffect(() => {
    if (doc?.status !== "approved") return;
    let active = true;
    void documentApi.links(id).then(rows => { if (active) setLinks(rows); })
      .catch(e => { if (active) setError(e instanceof Error ? e.message : "Could not load links."); });
    return () => { active = false; };
  }, [doc?.status, id, refresh]);
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : "Action failed."); }
    finally { setBusy(false); }
  }
  async function save(decision: "needs_correction" | "approved" | "rejected") {
    if (!doc) return;
    if (decision !== "needs_correction" && !window.confirm(`Mark this document ${decision}? This records your review, not authenticity.`)) return;
    await run(async () => {
      const next = await documentApi.review(id, { version: doc.version, values, line_items: items,
        decision, confirm: decision !== "needs_correction" });
      apply(next); setNotice("Review saved.");
    });
  }
  async function ask() {
    await run(async () => {
      const result = await documentApi.index(id);
      router.push("/ask?" + new URLSearchParams({ document: result.document_id, mode: "auto",
        question: "Analyze this trade document and cite the relevant pages." }));
    });
  }
  function changeValue(key: string, value: string) {
    setValues(old => ({ ...old, [key]: value })); setDirty(true);
  }
  function changeItem(index: number, key: string, value: string) {
    setItems(old => old.map((item, i) => i === index ? { ...item, [key]: value } : item)); setDirty(true);
  }
  const pages = doc?.pages || [];
  const current = pages.find(p => p.page === page) || pages[0];
  const original = focusField ? (doc?.extracted.fields[focusField]?.original || "") : "";
  const text = current?.text || "";
  const index = original ? text.toLowerCase().indexOf(original.toLowerCase()) : -1;
  const editable = doc && ["ready_for_review", "needs_correction"].includes(doc.status);
  const keys = [...new Set([...(doc && ["commercial_invoice","proforma_invoice"].includes(doc.kind) ? fieldNames : []),
    ...Object.keys(doc?.extracted.fields || {}), ...Object.keys(values)])];
  return <main className="di-page">
    <Link className="di-back" href="/document-intelligence">← Document library</Link>
    {!doc ? <p role={error ? "alert" : "status"}>{error || "Loading document…"}</p> : <>
      <header><p className="di-kicker">Document review</p><h1>{doc.filename}</h1>
        <p>{human(doc.kind)} · {human(doc.status)} · Version {doc.version}</p></header>
      {error && <p role="alert" className="di-error">{error} <button onClick={() => {
        if (!dirty || window.confirm("Discard unsaved edits and reload?")) setRefresh(n => n+1);
      }}>Reload</button></p>}
      {notice && <p role="status" className="di-notice">{notice}</p>}
      {["queued","processing"].includes(doc.status) && <section className="di-panel" role="status">
        <h2>{human(doc.status)}</h2><p>Current stage · {human(doc.progress_stage)}. This page refreshes automatically.</p></section>}
      {doc.status === "failed" && <section className="di-panel"><h2>Extraction failed</h2><p>{doc.error}</p>
        <button disabled={busy || doc.attempts >= 3} onClick={() => void run(async () => {
          await documentApi.retry(id); setRefresh(n => n+1); setNotice("Extraction queued.");
        })}>Retry extraction</button></section>}
      <div className="di-split">
        <section className="di-panel di-preview"><h2>Original document</h2>
          <div className="di-actions"><button disabled={page <= 1} onClick={() => setPage(p => p-1)}>Previous page</button>
            <span>Page {current?.page || page} of {pages.length || "—"}</span>
            <button disabled={page >= pages.length} onClick={() => setPage(p => p+1)}>Next page</button>
            <label>Zoom<select value={zoom} onChange={e => setZoom(Number(e.target.value))}>
              {[75,100,125,150,200].map(z => <option key={z} value={z}>{z}%</option>)}</select></label></div>
          {previewError && <p role="alert">{previewError}</p>}
          {preview && (/\.pdf$/i.test(doc.filename) ?
            <iframe className="di-pdf" title="Original PDF preview" src={`${preview}#page=${page}&zoom=${zoom}`} /> :
            /\.(png|jpe?g|webp)$/i.test(doc.filename) ?
              // Blob URLs are authenticated private files and cannot use the image optimizer.
              // eslint-disable-next-line @next/next/no-img-element
              <div className="di-image"><img src={preview} alt="Original uploaded document" style={{width: zoom + "%"}} /></div> :
              <p>Original file is available as extracted text below.</p>)}
          {current && <details open><summary>Extracted text · {current.method}</summary>
            <pre className="di-text">{index >= 0 ? <>{text.slice(0,index)}<mark>{text.slice(index,index+original.length)}</mark>{text.slice(index+original.length)}</> : text || "No readable text on this page."}</pre>
          </details>}
        </section>
        <section className="di-panel"><h2>Extracted fields</h2>
          <p>Values are proposals from the document. Check them against the original.</p>
          {doc.warnings.length > 0 && <div className="di-warning"><strong>Review required</strong>
            <ul>{doc.warnings.map((w,i) => <li key={i}>{w}</li>)}</ul></div>}
          {keys.map(k => <label className="di-field" key={k}>{human(k)}
            <input value={values[k] || ""} disabled={!editable} placeholder="Missing"
              onFocus={() => {setFocusField(k); const n = doc.extracted.fields[k]?.page; if (n) setPage(n);}}
              onChange={e => changeValue(k, e.target.value)} maxLength={500} />
            <small>{doc.extracted.fields[k]?.page ? `Source page ${doc.extracted.fields[k].page}` : "No source location"}</small>
          </label>)}
          {editable && <label className="di-field">Add a field<select value="" onChange={e => {
            if (e.target.value) changeValue(e.target.value, "");
          }}><option value="">Choose field</option>{fieldNames.filter(k => !keys.includes(k)).map(k =>
            <option key={k} value={k}>{human(k)}</option>)}</select></label>}
          <h3>Line items</h3>
          {items.map((item,i) => <fieldset key={i} className="di-item"><legend>Item {i+1}</legend>
            {itemFields.map(k => <label key={k}>{human(k)}<input value={item[k] || ""} disabled={!editable}
              maxLength={500} onChange={e => changeItem(i,k,e.target.value)} /></label>)}
            {editable && <button onClick={() => {setItems(old => old.filter((_,n) => n !== i)); setDirty(true);}}>Remove item</button>}
          </fieldset>)}
          {editable && <><button disabled={items.length >= 200} onClick={() => {setItems(old => [...old, {}]); setDirty(true);}}>Add line item</button>
            <div className="di-actions"><button disabled={busy} onClick={() => void save("needs_correction")}>Save corrections</button>
              <button className="btn-primary" disabled={busy} onClick={() => void save("approved")}>Approve review</button>
              <button disabled={busy} onClick={() => void save("rejected")}>Reject</button></div></>}
          {doc.reviewed_at && <p>Reviewed {new Date(doc.reviewed_at).toLocaleString()}</p>}
          {doc.history.length > 0 && <details><summary>Correction history</summary><ul>{doc.history.map(h =>
            <li key={h.version}>Version {h.version} · {human(h.decision)} · {new Date(h.at).toLocaleString()}</li>)}</ul></details>}
        </section>
      </div>
      {!(["queued","processing","failed"].includes(doc.status)) && <section className="di-panel">
        <h2>Use this document</h2><p>Save corrections before exporting or linking. ASK uses original extracted passages.</p>
        <div className="di-actions"><button className="btn-primary" disabled={busy || dirty} onClick={() => void ask()}>Ask about document</button>
          {["csv","json","pdf"].map(f => <button key={f} disabled={busy || dirty} onClick={() => void run(async () =>
            download(await documentApi.export(id,f), `document-review-${id}.${f}`))}>Download {f.toUpperCase()}</button>)}</div>
        {doc.status === "approved" && <><h3>Link to a trade record</h3>
          <div className="di-actions"><label>Record type<select value={targetKind} onChange={e => {setTargetKind(e.target.value); setProposal(null); setTargetId("");}}>
            {targetKinds.map(k => <option key={k} value={k}>{human(k)}</option>)}</select></label>
            <label>Record<select value={targetId} onChange={e => {setTargetId(e.target.value); setProposal(null);}}>
              <option value="">Choose record</option>{targets.map(t => <option key={t.id} value={t.id}>{t.label}</option>)}</select></label>
            <button disabled={!targetId || busy} onClick={() => void run(async () => setProposal(await documentApi.link(id,targetKind,targetId,false)))}>Preview link</button></div>
          {targets.length > 0 && targets.length % 50 === 0 && <button disabled={busy} onClick={() => void run(async () => {
            const more = await documentApi.targets(targetKind, targets.length);
            setTargets(old => [...old, ...more]);
            if (!more.length) setNotice("No more records.");
          })}>Load more records</button>}
          {proposal && <div className="di-notice"><p>{proposal.record} · {proposal.effect}</p>
            <dl>{Object.entries(doc.reviewed?.fields || {}).map(([k,v]) => <div key={k}>{human(k)} · {v.value || "Missing"}</div>)}</dl>
            <button disabled={busy} onClick={() => void run(async () => {
              await documentApi.link(id,targetKind,targetId,true); setProposal(null); setNotice("Private document snapshot linked.");
              setLinks(await documentApi.links(id));
            })}>Confirm link</button></div>}
          {links.length > 0 && <><h3>Linked records</h3><ul>{links.map(link =>
            <li key={link.record_type + link.record_id}>{human(link.record_type)} · {link.record_id} · {new Date(link.created_at).toLocaleDateString()}</li>
          )}</ul></>}</>}
      </section>}
      <section className="di-panel"><h2>Document controls</h2><button className="di-danger-button" disabled={busy || doc.status === "processing"}
        onClick={() => {if (window.confirm("Permanently delete this document, its index and links?")) void run(async () => {
          await documentApi.remove(id); router.push("/document-intelligence");
        });}}>Delete document</button></section>
    </>}
  </main>;
}
