"use client";

import React, { useEffect, useRef, useState } from "react";
import { FileStack, MessageSquare, Plus, Search, X } from "lucide-react";
import { askApi } from "@/lib/ask-api";
import type { AskConversation, DatasetDefinition } from "@/lib/ask-types";
import { WorkspaceLinks } from "@/components/WorkspaceSidebar";

export function AskSidebar({ conversations, datasets, activeId, mobileOpen, collapsed, onClose, onNew, onSelect, onDataset, hasMore, loadingMore, onLoadMore }: {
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
}) {
  const [query, setQuery] = useState("");
  const [searchResult, setSearchResult] = useState<{ query: string; items: AskConversation[]; failed?: boolean; hasMore?: boolean; moreError?: boolean } | null>(null);
  const [searchLoading, setSearchLoading] = useState(false);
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
        const controls = [...(sidebarRef.current?.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), input:not([disabled])") ?? [])]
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
  }, [search]);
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
        ? { query: search, items: [...previous.items, ...page], hasMore: page.length === 50 } : previous);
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
        <div className="ask-sidebar-heading"><strong>ASK workspace</strong>
          <button ref={closeRef} type="button" className="ask-mobile-close" aria-label="Close sidebar" onClick={onClose}><X size={20} /></button>
        </div>
        <WorkspaceLinks onNavigate={onClose} />
        <button type="button" className="ask-new-chat" onClick={() => { onNew(); onClose(); }}><Plus size={18} aria-hidden="true" /> New Chat</button>
        <label className="ask-history-search"><Search size={17} aria-hidden="true" />
          <span className="sr-only">Search conversations and saved research</span>
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search history" />
        </label>
        <div className="ask-sidebar-scroll">
          <h2>Recent conversations</h2>
          {search && !result && <p className="ask-sidebar-empty" role="status">Searching messages…</p>}
          {result?.failed && <p className="ask-sidebar-empty" role="status">Message search unavailable. Showing title matches.</p>}
          {matches.length ? matches.map((item) => (
            <button key={item.id} type="button" className="ask-sidebar-item" aria-current={activeId === item.id ? "page" : undefined}
              onClick={() => { onSelect(item.id); onClose(); }}>
              <MessageSquare size={16} aria-hidden="true" /><span>{item.title || "Untitled conversation"}</span>
            </button>
          )) : <p className="ask-sidebar-empty">{search ? "No matching conversations." : "Your conversations will appear here."}</p>}
          {!search && hasMore && <button type="button" className="ask-sidebar-item" disabled={loadingMore}
            onClick={onLoadMore}>{loadingMore ? "Loading…" : "Load more conversations"}</button>}
          {search && result?.hasMore && <button type="button" className="ask-sidebar-item" disabled={searchLoading}
            onClick={() => void loadMoreSearch()}>{searchLoading ? "Loading…" : "Load more search results"}</button>}
          {search && result?.moreError && <p role="status" className="ask-sidebar-empty">Could not load more results. Try again.</p>}
          <h2>Saved research</h2>
          {saved.length ? saved.map((item) => (
            <button key={item.id} type="button" className="ask-sidebar-item" onClick={() => { onDataset(item.id); onClose(); }}>
              <FileStack size={16} aria-hidden="true" /><span>{item.name}</span>
            </button>
          )) : <p className="ask-sidebar-empty">{search ? "No matching saved research." : "Saved datasets will appear here."}</p>}
        </div>
      </aside>
    </>
  );
}
