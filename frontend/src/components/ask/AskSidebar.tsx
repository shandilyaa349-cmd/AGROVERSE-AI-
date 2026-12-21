"use client";

import React, { useEffect, useRef, useState } from "react";
import { FileStack, MessageSquare, MoreHorizontal, Pencil, Plus, Search, Trash2, X } from "lucide-react";
import Link from "next/link";
import { askApi } from "@/lib/ask-api";
import type { AskConversation, DatasetDefinition } from "@/lib/ask-types";
import { WorkspaceLinks } from "@/components/WorkspaceSidebar";

function dateGroup(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Older";
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const yesterday = new Date(today); yesterday.setDate(today.getDate() - 1);
  const week = new Date(today); week.setDate(today.getDate() - 7);
  return date >= today ? "Today" : date >= yesterday ? "Yesterday" : date >= week ? "Previous 7 days" : "Older";
}

export function AskSidebar({ conversations, datasets, activeId, mobileOpen, collapsed, onClose, onNew, onSelect, onDataset, hasMore, loadingMore, onLoadMore, onRename, onDelete, historyError, datasetsError, onRetryHistory, onRetryDatasets }: {
  conversations: AskConversation[];
  datasets: DatasetDefinition[];
  activeId: string | null;
  mobileOpen: boolean;
  collapsed: boolean;
  onClose: () => void;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDataset: (id: string) => void;
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
  onRename: (id: string, title: string) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
  historyError: boolean;
  datasetsError: boolean;
  onRetryHistory: () => void;
  onRetryDatasets: () => void;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [searchResult, setSearchResult] = useState<{ query: string; items: AskConversation[]; failed?: boolean; hasMore?: boolean; moreError?: boolean } | null>(null);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchAttempt, setSearchAttempt] = useState(0);
  const searchMoreLock = useRef(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!mobileOpen) return;
    const previous = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      if (event.key === "Tab") {
        const controls = [...(sidebarRef.current?.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), input:not([disabled]), summary") ?? [])]
          .filter(element => element.getClientRects().length > 0);
        const first = controls[0];
        const last = controls[controls.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      }
    };
    const media = window.matchMedia("(min-width: 901px)");
    const onResize = () => { if (media.matches) onClose(); };
    document.addEventListener("keydown", onKey);
    media.addEventListener("change", onResize);
    return () => { document.removeEventListener("keydown", onKey); media.removeEventListener("change", onResize); previous?.focus(); };
  }, [mobileOpen, onClose]);
  const search = query.trim().toLocaleLowerCase();
  useEffect(() => {
    if (!search) return;
    let active = true;
    const timer = window.setTimeout(() => {
      void askApi.listConversations(search, 50).then((items) => {
        if (active) setSearchResult({ query: search, items, hasMore: items.length === 50 });
      }).catch(() => { if (active) setSearchResult({ query: search, items: [], failed: true }); });
    }, 300);
    return () => { active = false; window.clearTimeout(timer); };
  }, [search, searchAttempt]);
  const result = searchResult?.query === search ? searchResult : null;
  const matches = search && result && !result.failed
    ? result.items
    : conversations.filter((item) => item.title.toLocaleLowerCase().includes(search));
  const saved = datasets.filter((item) => item.name.toLocaleLowerCase().includes(search));
  const loadMoreSearch = async () => {
    if (!result || searchMoreLock.current) return;
    searchMoreLock.current = true;
    setSearchLoading(true);
    try {
      const page = await askApi.listConversations(search, 50, result.items.length);
      setSearchResult(previous => previous?.query === search
        ? { query: search, items: [...previous.items, ...page.filter(item => !previous.items.some(p => p.id === item.id))], hasMore: page.length === 50 } : previous);
    } catch {
      setSearchResult(previous => previous?.query === search ? { ...previous, moreError: true } : previous);
    } finally {
      searchMoreLock.current = false;
      setSearchLoading(false);
    }
  };

  return (
    <>
      {mobileOpen && <button type="button" className="ask-sidebar-backdrop" aria-label="Close conversation sidebar" onClick={onClose} />}
      <aside ref={sidebarRef} className={`ask-sidebar ${mobileOpen ? "is-mobile-open" : ""} ${collapsed ? "is-collapsed" : ""}`}
        role={mobileOpen ? "dialog" : undefined} aria-modal={mobileOpen || undefined} aria-label="Conversation sidebar">
        <div className="ask-sidebar-heading"><strong>AGROVERSE ASK</strong>
          <button ref={closeRef} type="button" className="ask-mobile-close" aria-label="Close sidebar" onClick={onClose}><X size={20} /></button>
        </div>
        <button type="button" className="ask-new-chat" onClick={() => { onNew(); onClose(); }}><Plus size={18} aria-hidden="true" /> New Chat</button>
        <label className="ask-history-search"><Search size={17} aria-hidden="true" />
          <span className="sr-only">Search conversations and saved research</span>
          <input type="search" maxLength={100} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search history" />
        </label>
        <div className="ask-sidebar-scroll">
          {actionError && <p role="alert" className="ask-upload-error">{actionError}</p>}
          {historyError && !search && <p role="status" className="ask-sidebar-empty">History could not be loaded. <button type="button" onClick={onRetryHistory}>Retry</button></p>}
          {search && !result && <p className="ask-sidebar-empty" role="status">Searching messages…</p>}
          {result?.failed && <p className="ask-sidebar-empty" role="status">Message search unavailable. Showing title matches. <button type="button" onClick={() => { setSearchResult(null); setSearchAttempt(n => n + 1); }}>Retry</button></p>}
          {matches.length ? ["Today", "Yesterday", "Previous 7 days", "Older"].map(group => {
            const items = matches.filter(item => dateGroup(item.updated_at || item.created_at) === group);
            return items.length > 0 && <section key={group} aria-label={group}><h2>{group}</h2>
              {items.map(item => <div key={item.id} className="ask-history-row">
                {editing === item.id ? <form className="ask-history-edit" onSubmit={async event => {
                  event.preventDefault();
                  if (!title.trim() || busy) return;
                  setBusy(true); setActionError("");
                  try {
                    await onRename(item.id, title.trim());
                    setSearchResult(previous => previous ? { ...previous, items: previous.items.map(row => row.id === item.id ? { ...row, title: title.trim() } : row) } : previous);
                    setEditing(null);
                  }
                  catch { setActionError("Could not rename this conversation. Try again."); }
                  finally { setBusy(false); }
                }}>
                  <input aria-label="Conversation title" autoFocus maxLength={220} value={title} onChange={e => setTitle(e.target.value)} />
                  <button type="submit" disabled={busy || !title.trim()}>Save</button>
                  <button type="button" onClick={() => setEditing(null)}>Cancel</button>
                </form> : <>
                  <button type="button" className="ask-sidebar-item" aria-current={activeId === item.id ? "page" : undefined}
                    onClick={() => { onSelect(item.id); onClose(); }}>
                    <MessageSquare size={16} aria-hidden="true" /><span>{item.title || "Untitled conversation"}</span>
                  </button>
                  <details className="ask-history-actions"><summary aria-label={`Actions for ${item.title}`}><MoreHorizontal size={18} /></summary>
                    <div><button type="button" onClick={event => {
                      event.currentTarget.closest("details")?.removeAttribute("open"); setTitle(item.title); setEditing(item.id); setActionError("");
                    }}><Pencil size={15} /> Rename</button>
                    <button type="button" disabled={busy} onClick={async event => {
                      event.currentTarget.closest("details")?.removeAttribute("open");
                      if (!window.confirm("Delete this conversation? This cannot be undone.")) return;
                      setBusy(true); setActionError("");
                      try {
                        await onDelete(item.id);
                        setSearchResult(previous => previous ? { ...previous, items: previous.items.filter(row => row.id !== item.id) } : previous);
                      } catch { setActionError("Could not delete this conversation. Try again."); }
                      finally { setBusy(false); }
                    }}><Trash2 size={15} /> Delete</button></div>
                  </details>
                </>}
              </div>)}
            </section>;
          }) : !historyError && (!search || result) ? <p className="ask-sidebar-empty">{search ? "No matching conversations." : "Your conversations will appear here."}</p> : null}
          {!search && hasMore && <button type="button" className="ask-sidebar-item" disabled={loadingMore}
            onClick={onLoadMore}>{loadingMore ? "Loading…" : "Load more conversations"}</button>}
          {search && result?.hasMore && <button type="button" className="ask-sidebar-item" disabled={searchLoading}
            onClick={() => void loadMoreSearch()}>{searchLoading ? "Loading…" : "Load more search results"}</button>}
          {search && result?.moreError && <p role="status" className="ask-sidebar-empty">Could not load more results. Try again.</p>}
          <h2>Saved research</h2>
          {datasetsError && <p role="status" className="ask-sidebar-empty">Saved research could not be loaded. <button type="button" onClick={onRetryDatasets}>Retry</button></p>}
          {saved.length ? saved.map((item) => (
            <button key={item.id} type="button" className="ask-sidebar-item" onClick={() => { onDataset(item.id); onClose(); }}>
              <FileStack size={16} aria-hidden="true" /><span>{item.name}</span>
            </button>
          )) : !datasetsError ? <p className="ask-sidebar-empty">{search ? "No matching saved research." : "Saved datasets will appear here."}</p> : null}
        </div>
        <nav className="ask-sidebar-footer" aria-label="ASK settings">
          <Link href="/settings/ai-providers" onClick={onClose}>AI Providers</Link>
          <Link href="/settings" onClick={onClose}>Settings</Link>
          <details><summary>Workspace navigation</summary><WorkspaceLinks onNavigate={onClose} /></details>
        </nav>
      </aside>
    </>
  );
}
