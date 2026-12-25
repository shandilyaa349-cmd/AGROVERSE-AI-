"use client";

import { useEffect, useEffectEvent, useState } from "react";
import { WorkspaceShareButton } from "@/components/WorkspaceShareButton";
import { askApi } from "@/lib/ask-api";
import type { AgentMemoryItem, AskDocument } from "@/lib/ask-types";
import { apiFetch } from "@/lib/api";
import { languageNames, locales, type Locale } from "@/lib/i18n";
import { useI18n } from "@/components/LocaleProvider";

function DocumentLanguage({ doc, onRefresh, onError }: {
  doc: AskDocument; onRefresh: () => void; onError: (error: unknown) => void;
}) {
  const { locale } = useI18n();
  const [selected, setSelected] = useState<Locale>(locale);
  const [title, setTitle] = useState(doc.localized_titles?.[locale] || "");
  const [hint, setHint] = useState(doc.language_hint || "");
  const [busy, setBusy] = useState(false);
  return <details className="mt-2">
    <summary className="cursor-pointer text-sm">Document language and translated title</summary>
    <form onSubmit={e => {
      e.preventDefault(); if (busy) return;
      setBusy(true);
      void apiFetch("/api/ask/documents/" + doc.id + "/locale", { method: "PATCH",
        body: JSON.stringify({ locale: selected, title, language_hint: hint || null }) })
        .then(onRefresh).catch(onError).finally(() => setBusy(false));
    }}>
      <label className="block">Title language
        <select value={selected} onChange={e => {
          const next = e.target.value as Locale;
          setSelected(next); setTitle(doc.localized_titles?.[next] || "");
        }}>{locales.map(l => <option key={l} value={l}>{languageNames[l]}</option>)}</select>
      </label>
      <label className="block">Translated title (optional)
        <input value={title} maxLength={200} onChange={e => setTitle(e.target.value)} />
      </label>
      <label className="block">Original document language
        <select value={hint} onChange={e => setHint(e.target.value)}>
          <option value="">Unspecified</option>{locales.map(l => <option key={l} value={l}>{languageNames[l]}</option>)}
        </select>
      </label>
      <button className="btn-secondary" disabled={busy}>Save metadata</button>
    </form>
  </details>;
}

function MemoryReview({ enabled, onError }: {
  enabled: boolean; onError: (error: unknown) => void;
}) {
  const [items, setItems] = useState<AgentMemoryItem[] | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<AgentMemoryItem | null>(null);
  const [content, setContent] = useState("");
  const reportLoadError = useEffectEvent((error: unknown) => onError(error));

  useEffect(() => {
    let active = true;
    askApi.listMemories().then(result => { if (active) setItems(result); })
      .catch(error => {
        if (active) {
          setError("Could not load saved memories.");
          reportLoadError(error);
        }
      });
    return () => { active = false; };
  }, []);

  const reload = async () => {
    setBusy(true); setError(""); setNotice("");
    try { setItems(await askApi.listMemories()); }
    catch (error) { setError("Could not load saved memories."); onError(error); }
    finally { setBusy(false); }
  };

  const save = async () => {
    if (!editing || !enabled || !content.trim() || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const updated = await askApi.saveMemory({
        namespace: editing.namespace, memory_key: editing.memory_key, content: content.trim(),
      });
      setItems(previous => previous?.map(item => item.id === updated.id ? updated : item) ?? null);
      setEditing(null); setNotice("Memory updated.");
    } catch (error) {
      setError("Could not update this memory. Your changes are still here."); onError(error);
    } finally { setBusy(false); }
  };

  const remove = async (item: AgentMemoryItem) => {
    if (busy || !window.confirm(`Delete saved memory ${item.memory_key}?`)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await askApi.deleteMemory(item.id);
      setItems(previous => previous?.filter(entry => entry.id !== item.id) ?? null);
      if (editing?.id === item.id) setEditing(null);
      setNotice("Memory deleted.");
    } catch (error) {
      setError("Could not delete this memory."); onError(error);
    } finally { setBusy(false); }
  };

  return <div className="mt-3 space-y-2 border-t border-line pt-3">
    {error && <p role="alert" className="text-danger">{error}</p>}
    {notice && <p role="status" className="text-muted">{notice}</p>}
    {items === null && !error && <p role="status" className="text-muted">Loading saved memories…</p>}
    {items?.length === 0 && <p className="text-muted">No saved memories yet.</p>}
    {items?.map(item => <article key={item.id} className="rounded-lg border border-line bg-canvas p-3">
      <p className="break-words font-semibold text-ink">{item.memory_key}</p>
      <p className="text-muted">{item.namespace}</p>
      {editing?.id === item.id ? <form className="mt-2 space-y-2" onSubmit={event => {
        event.preventDefault(); void save();
      }}>
        <label className="block">Memory content
          <textarea className="input-dark mt-1 w-full" value={content} maxLength={4000} required
            disabled={busy || !enabled} onChange={event => setContent(event.target.value)} />
        </label>
        <div className="flex flex-wrap gap-2">
          <button className="btn-primary" disabled={busy || !enabled || !content.trim()}>Save changes</button>
          <button type="button" className="btn-secondary" disabled={busy}
            onClick={() => setEditing(null)}>Cancel</button>
        </div>
      </form> : <>
        <p className="mt-1 whitespace-pre-wrap break-words text-ink">{item.content}</p>
        <div className="mt-2 flex flex-wrap gap-2">
          <button type="button" className="btn-secondary" disabled={busy || !enabled}
            onClick={() => { setEditing(item); setContent(item.content); setError(""); setNotice(""); }}>Edit</button>
          <button type="button" className="btn-secondary text-danger" disabled={busy}
            onClick={() => void remove(item)}>Delete</button>
        </div>
      </>}
    </article>)}
    {!enabled && <p className="text-muted">Enable memory to edit saved entries. You can still delete them.</p>}
    <button type="button" className="btn-secondary" disabled={busy} onClick={() => void reload()}>
      {busy ? "Working…" : "Refresh memories"}
    </button>
  </div>;
}

export function AskMemoryPreference({ onChange, onError }: {
  onChange: (enabled: boolean) => void; onError: (error: unknown) => void;
}) {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [failure, setFailure] = useState("");
  const [reviewOpen, setReviewOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const reportPreference = useEffectEvent((value: boolean) => onChange(value));
  const reportLoadError = useEffectEvent((error: unknown) => onError(error));
  useEffect(() => {
    let active = true;
    askApi.getMemoryPreferences().then((value) => {
      if (active) { setEnabled(value.enabled); reportPreference(value.enabled); setFailed(false); }
    }).catch(error => {
      if (active) { setFailed(true); reportLoadError(error); }
    });
    return () => { active = false; };
  }, [attempt]);

  const change = async (value: boolean) => {
    setBusy(true); setFailure("");
    try {
      const result = await askApi.setMemoryPreferences(value);
      setEnabled(result.enabled); onChange(result.enabled); setFailed(false);
    } catch (error) {
      setFailure("Could not change the memory setting. Please try again."); onError(error);
    } finally { setBusy(false); }
  };
  return <div className="rounded-lg border border-line bg-canvas p-3">
    <label className="flex min-h-11 items-center gap-3 font-semibold text-ink">
      <input type="checkbox" checked={enabled === true} disabled={enabled === null || busy}
        onChange={(event) => void change(event.target.checked)} /> Use saved memories in ASK
    </label>
    <p className="text-muted">Opt in to let ASK use preferences you explicitly save. Turning this off keeps saved entries available to review or delete.</p>
    {enabled === null && !failed && <p role="status" className="text-muted">Loading memory setting…</p>}
    {failed && <div><p role="alert" className="text-danger">Could not load the memory setting.</p>
      <button type="button" className="btn-secondary" onClick={() => { setFailed(false); setAttempt(value => value + 1); }}>Retry</button>
    </div>}
    {failure && <p role="alert" className="text-danger">{failure}</p>}
    {enabled !== null && <>
      <button type="button" className="btn-secondary mt-2" aria-expanded={reviewOpen}
        onClick={() => setReviewOpen(value => !value)}>{reviewOpen ? "Close memory review" : "Review saved memories"}</button>
      {reviewOpen && <MemoryReview enabled={enabled} onError={onError} />}
    </>}
  </div>;
}

export function AskDocumentLibrary({ documents, onInspect, onRefresh, onNotice, onError }: {
  documents: AskDocument[]; onInspect?: (doc: AskDocument) => void;
  onRefresh: () => void; onNotice: (message: string) => void; onError: (error: unknown) => void;
}) {
  const { locale } = useI18n();
  const [busy, setBusy] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const act = async (doc: AskDocument, action: "delete" | "reindex") => {
    if (action === "delete" && !window.confirm(`Delete ${doc.original_filename} and its searchable passages? Previous conversations may still contain excerpts.`)) return;
    setBusy(doc.id); setFailure(null);
    try {
      if (action === "delete") await askApi.deleteDocument(doc.id);
      else await askApi.reindexDocument(doc.id);
      onNotice(action === "delete" ? "Document deleted." : "Document indexed for semantic search.");
      onRefresh();
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "Document action failed."); onError(error);
    } finally { setBusy(null); }
  };
  return <section className="border-t border-line pt-4">
    <h3 className="mb-2 font-semibold text-ink">Private document library ({documents.length})</h3>
    <p className="mb-3 text-muted">Upload PDF, DOCX, CSV, XLSX or TXT from the composer. Ready documents can be attached to a question.</p>
    {failure && <p role="alert" className="mb-2 text-danger">{failure}</p>}
    {!documents.length && <p className="text-muted">No documents indexed yet.</p>}
    <div className="grid gap-2 sm:grid-cols-2">{documents.map((doc) => <article key={doc.id}
      className="min-w-0 rounded-lg border border-line bg-canvas p-3">
      <p className="break-words font-semibold text-ink">{doc.localized_titles?.[locale] || doc.original_filename}</p>
      {doc.localized_titles?.[locale] && <p>Original: <bdi>{doc.original_filename}</bdi></p>}
      <p className="mt-1 text-muted">{doc.status} · {doc.semantic_indexed ? "Semantic and keyword index" : "Keyword index"} · {Math.max(1, Math.round(doc.size_bytes / 1024))} KB</p>
      <div className="mt-2 flex flex-wrap gap-2">
        {onInspect && <button type="button" className="btn-secondary px-3 py-1" onClick={() => onInspect(doc)}>Inspect</button>}
        {doc.can_manage && <><WorkspaceShareButton kind="document" id={doc.id} title={doc.original_filename} /><button type="button" disabled={busy !== null} className="btn-secondary px-3 py-1"
          onClick={() => void act(doc, "reindex")}>Reindex</button>
          <button type="button" disabled={busy !== null} className="btn-secondary px-3 py-1 text-danger"
          onClick={() => void act(doc, "delete")}>Delete</button></>}
      </div>
      {busy === doc.id && <p role="status" className="text-muted">Processing…</p>}
      {doc.can_manage && <DocumentLanguage doc={doc} onRefresh={onRefresh} onError={onError} />}
    </article>)}</div>
  </section>;
}
