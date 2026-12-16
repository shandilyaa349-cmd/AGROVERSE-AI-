"use client";

import React from "react";
import { Download, FileText, Link2 } from "lucide-react";
import type { AskCitation, AskMessage } from "@/lib/ask-types";

function safeUrl(value?: string): string | null {
  if (!value) return null;
  if (/^\/trade-operations\?shipment=[0-9a-f-]{36}#timeline$/i.test(value)) return value;
  try { const url = new URL(value); return ["https:", "http:"].includes(url.protocol) ? url.href : null; }
  catch { return null; }
}

function inline(text: string, citations: AskCitation[], onInspect: (citation: AskCitation) => void): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s)]+\)|\[\d+\]|https?:\/\/[^\s<>]+)/g);
  return parts.map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={index}>{part.slice(1, -1)}</code>;
    const number = part.match(/^\[(\d+)\]$/);
    if (number) {
      const citation = citations.find((item) => item.source_type === "uploaded_document" && item.citation_numbers?.includes(Number(number[1])));
      if (citation) return <button key={index} type="button" className="ask-inline-citation" onClick={() => onInspect(citation)}
        aria-label={`Inspect ${citation.title || "document"} citation ${number[1]}`}>{part}</button>;
    }
    const link = part.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/);
    if (link) {
      const url = safeUrl(link[2]);
      if (url && citations.some((citation) => safeUrl(citation.url) === url)) {
        return <a key={index} href={url} target="_blank" rel="noopener noreferrer">{link[1]}</a>;
      }
      return <span key={index}>{link[1]} <small>(unverified link)</small></span>;
    }
    const urlText = part.replace(/[.,;:)]+$/, "");
    if (safeUrl(urlText) && citations.some((citation) => safeUrl(citation.url) === safeUrl(urlText))) {
      return <React.Fragment key={index}><a href={safeUrl(urlText)!} target="_blank" rel="noopener noreferrer">{urlText}</a>{part.slice(urlText.length)}</React.Fragment>;
    }
    return <React.Fragment key={index}>{part}</React.Fragment>;
  });
}

function richBlocks(lines: string[], citations: AskCitation[], onInspect: (citation: AskCitation) => void): React.ReactNode[] {
  const blocks: React.ReactNode[] = [];
  const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());
  const separator = (line: string) => cells(line).every((cell) => /^:?-{3,}:?$/.test(cell));
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index];
    if (!line.trim()) continue;
    if (line.includes("|") && index + 1 < lines.length && separator(lines[index + 1])) {
      const start = index;
      const headers = cells(line);
      const rows: string[][] = [];
      index += 2;
      while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
        rows.push(cells(lines[index])); index++;
      }
      index--;
      blocks.push(<div key={start} className="ask-table-scroll" tabIndex={0} aria-label="Research findings table">
        <table><thead><tr>{headers.map((header, i) => <th key={i} scope="col">{inline(header, citations, onInspect)}</th>)}</tr></thead>
          <tbody>{rows.map((row, r) => <tr key={r}>{headers.map((_, c) => <td key={c}>{inline(row[c] || "", citations, onInspect)}</td>)}</tr>)}</tbody>
        </table>
      </div>);
      continue;
    }
    const heading = line.match(/^#{1,6}\s+(.+)$/);
    if (heading) { blocks.push(<h3 key={index}>{inline(heading[1], citations, onInspect)}</h3>); continue; }
    const bullet = line.match(/^\s*(?:[-*]|\d+\.)\s+(.+)$/);
    if (bullet) { blocks.push(<p key={index} className="ask-rich-bullet"><span aria-hidden="true">•</span><span>{inline(bullet[1], citations, onInspect)}</span></p>); continue; }
    if (/^\s*---+\s*$/.test(line)) { blocks.push(<hr key={index} />); continue; }
    blocks.push(<p key={index}>{inline(line, citations, onInspect)}</p>);
  }
  return blocks;
}

export function AskMessageContent({ message, onInspect, onDownload }: {
  message: AskMessage;
  onInspect: (citation: AskCitation) => void;
  onDownload: (id: string) => void;
}) {
  const citations = message.citations_json ?? [];
  const lines = message.content.split(/\r?\n/);
  return (
    <article className={`ask-message ${message.role === "user" ? "is-user" : "is-assistant"}`}>
      <div className="ask-message-label">{message.role === "user" ? "You" : message.role === "assistant" ? "ASK AI" : message.role}</div>
      {message.role === "user" ? <p className="whitespace-pre-wrap">{message.content}</p> : (
        <div className="ask-rich-text">
          {richBlocks(lines, citations, onInspect)}
        </div>
      )}
      {message.attachments_json?.length ? <p className="ask-message-attachments">Attached {message.attachments_json.map((a) => a.name || "document").join(", ")}</p> : null}
      {citations.length > 0 && <details className="ask-message-sources" open={citations.length <= 6}>
        <summary>Sources ({citations.length})</summary>
        {citations.map((citation, index) => {
          const title = citation.title || citation.url || `Source ${index + 1}`;
          const url = safeUrl(citation.url);
          const date = citation.retrieved_at && !Number.isNaN(Date.parse(citation.retrieved_at))
            ? new Date(citation.retrieved_at).toLocaleDateString() : null;
          return <div key={index} className="ask-source-item">
            {citation.source_type === "uploaded_document" ? (
              <button type="button" onClick={() => onInspect(citation)}><FileText size={15} aria-hidden="true" /> {title}</button>
            ) : url ? <a href={url} target="_blank" rel="noopener noreferrer"><Link2 size={15} aria-hidden="true" /> {title}</a> : <span>{title}</span>}
            {url && citation.source_type !== "uploaded_document" && <small>{url}</small>}
            {date && <small>Retrieved {date}</small>}
          </div>;
        })}
      </details>}
      {message.role === "assistant" && message.job_id && <button type="button" className="ask-report-button" onClick={() => onDownload(message.job_id!)}>
        <Download size={16} aria-hidden="true" /> Download report PDF
      </button>}
    </article>
  );
}
