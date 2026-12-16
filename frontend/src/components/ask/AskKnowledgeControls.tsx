"use client";

import { useEffect, useState } from "react";
import { WorkspaceShareButton } from "@/components/WorkspaceShareButton";
import { askApi } from "@/lib/ask-api";
import type { AskDocument } from "@/lib/ask-types";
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

export function AskMemoryPreference({ onChange, onError }: {
  onChange: (enabled: boolean) => void; onError: (error: unknown) => void;
}) {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    askApi.getMemoryPreferences().then((value) => {
      if (active) { setEnabled(value.enabled); onChange(value.enabled); }
    }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [onChange]);

  const change = async (value: boolean) => {
    setBusy(true);
    try {
      const result = await askApi.setMemoryPreferences(value);
      setEnabled(result.enabled); onChange(result.enabled); setFailed(false);
    } catch (error) { onError(error); } finally { setBusy(false); }
  };
  return <div className="rounded-lg border border-line bg-canvas p-3">
    <label className="flex min-h-11 items-center gap-3 font-semibold text-ink">
      <input type="checkbox" checked={enabled === true} disabled={enabled === null || busy}
        onChange={(event) => void change(event.target.checked)} /> Use saved memories in ASK
    </label>
    <p className="text-muted">Only preferences you explicitly save are used. Turning this off keeps saved entries available to review or delete.</p>
    {failed && <p role="alert" className="text-danger">Could not load the memory setting. Reopen this panel to retry.</p>}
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
