"use client";

import React, { memo, useState } from "react";
import Link from "next/link";
import { Copy, Download, FileText, Link2 } from "lucide-react";
import type { AskCitation, AskMessage } from "@/lib/ask-types";
import { AskAnswerFeedback } from "./AskAnswerFeedback";
import { parseAskAnswer } from "./ask-answer-blocks";
import { publicSourceUrl } from "@/lib/ask-source-url";

function safeUrl(value?: string): string | null {
  if (!value || /[\s\\\u0000-\u001f\u007f]/.test(value)) return null;
  if (value === "/business-intelligence") return value;
  if (/^\/products\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value)) return value;
  if (/^\/trade-operations\?shipment=[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}#timeline$/i.test(value)) return value;
  return publicSourceUrl(value);
}

function inline(text: string, citations: AskCitation[], onInspect: (citation: AskCitation) => void): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\((?:https?:\/\/[^\s)]+|(?:mailto|tel):[^\s)]+|\/products\/[0-9a-f-]+)\)|\[\d+\]|https?:\/\/[^\s<>]+)/g);
  return parts.map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={index}>{part.slice(1, -1)}</code>;
    const number = part.match(/^\[(\d+)\]$/);
    if (number) {
      const citation = citations.find((item) => item.citation_numbers?.includes(Number(number[1])));
      if (citation?.source_type === "uploaded_document") return <button key={index} type="button" className="ask-inline-citation" onClick={() => onInspect(citation)}
        aria-label={`Inspect ${citation.title || "document"} citation ${number[1]}`}>{part}</button>;
      const url = safeUrl(citation?.url);
      if (url) return <a key={index} className="ask-inline-citation" href={url} target="_blank" rel="noopener noreferrer"
        aria-label={`Open ${citation?.title || "source"} citation ${number[1]}`}>{part}</a>;
      return <span key={index} title="No usable source is available for this citation">{part}<small> (source unavailable)</small></span>;
    }
    const contactLink = part.match(/^\[([^\]]+)\]\((mailto:|tel:)([^\s)]+)\)$/i);
    if (contactLink) {
      const [, label, scheme, value] = contactLink;
      const valid = scheme.toLowerCase() === "mailto:"
        ? /^(?:info|sales|exports?|imports?|buying|procurement|purchasing|purchase|trade|contact|enquiries|inquiries|office)(?:[._-](?:sales|exports?|imports?|trade|office|department|dept))?@[a-z0-9.-]+\.[a-z]{2,}$/i.test(value)
        : /^\+?\d{8,15}$/.test(value);
      return valid && label.toLowerCase() === value.toLowerCase()
        ? <a key={index} href={scheme.toLowerCase() + value}>{label}</a> : <span key={index}>{label}</span>;
    }
    const link = part.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+|\/products\/[0-9a-f-]+)\)$/);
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

function richBlocks(content: string, citations: AskCitation[], onInspect: (citation: AskCitation) => void): React.ReactNode[] {
  const render = (text: string) => inline(text, citations, onInspect);
  return parseAskAnswer(content).map((block, index) => {
    switch (block.kind) {
      case "heading": return <h3 key={index}>{render(block.text)}</h3>;
      case "paragraph": return <p key={index}>{render(block.text)}</p>;
      case "code": return <pre key={index}><code>{block.text}</code></pre>;
      case "rule": return <hr key={index} />;
      case "list": {
        const items = block.items.map((item, i) => <li key={i}>{render(item)}</li>);
        return block.ordered ? <ol key={index} start={block.start}>{items}</ol> : <ul key={index}>{items}</ul>;
      }
      case "table": return <div key={index} className="ask-table-scroll" tabIndex={0} role="region" aria-label="Research findings table">
        <table><thead><tr>{block.headers.map((header, i) => <th key={i} scope="col">{render(header)}</th>)}</tr></thead>
          <tbody>{block.rows.map((row, r) => <tr key={r}>{block.headers.map((_, c) => <td key={c}>{render(row[c] || "")}</td>)}</tr>)}</tbody>
        </table>
      </div>;
    }
  });
}

export const AskMessageContent = memo(function AskMessageContent({ message, onInspect, onDownload }: {
  message: AskMessage;
  onInspect: (citation: AskCitation) => void;
  onDownload: (id: string) => void;
}) {
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const citations = message.citations_json ?? [];
  return (
    <article className={`ask-message ${message.role === "user" ? "is-user" : "is-assistant"}`}>
      <div className="ask-message-label">{message.role === "user" ? "You" : message.role === "assistant" ? "ASK AI" : message.role}
        {message.role === "assistant" && message.provider_used && <span> · {message.provider_used}</span>}
      </div>
      {message.role === "user" ? <p className="whitespace-pre-wrap">{message.content}</p> : (
        <div className="ask-rich-text">
          {message.content.trim() ? richBlocks(message.content, citations, onInspect) : <p>No answer text is available.</p>}
        </div>
      )}
      {message.role === "assistant" && message.job_id && citations.length === 0 &&
        <p className="ask-message-sources">No sources were provided for this answer. Evidence could not be checked.</p>}
      {message.attachments_json?.length ? <p className="ask-message-attachments">Attached {message.attachments_json.map((a) => a.name || "document").join(", ")}</p> : null}
      {citations.length > 0 && <details className="ask-message-sources" open={citations.length <= 6}>
        <summary>Sources ({citations.length})</summary>
        {citations.map((citation, index) => {
          const url = safeUrl(citation.url);
          const title = citation.title || url || `Source ${index + 1}`;
          const date = citation.retrieved_at && !Number.isNaN(Date.parse(citation.retrieved_at))
            ? new Date(citation.retrieved_at).toLocaleDateString() : null;
          const published = citation.published_at && !Number.isNaN(Date.parse(citation.published_at))
            ? new Date(citation.published_at) : null;
          const sourceKind = citation.source_type === "uploaded_document" ? "Private document"
            : citation.source_type === "fetched_page" ? "Retrieved page"
            : citation.source_type === "public_web" ? "Public web reference"
            : "Search or reference · unverified";
          return <div key={index} className="ask-source-item">
            {citation.source_type === "uploaded_document" ? (
              <button type="button" onClick={() => onInspect(citation)}><FileText size={15} aria-hidden="true" /> {title}</button>
            ) : url ? <a href={url} target="_blank" rel="noopener noreferrer"><Link2 size={15} aria-hidden="true" /> {title}</a> : <span>{title}</span>}
            {url && citation.source_type !== "uploaded_document" && <small>{url}</small>}
            {citation.citation_numbers?.length ? <small>Citations {citation.citation_numbers.map(n => `[${n}]`).join(", ")}</small> : null}
            <small>{sourceKind}</small>
            {date && <small>Retrieved {date}</small>}
            {published ? <small>Published {published.toLocaleDateString()}
              {Date.now() - published.getTime() > 365 * 86400000 ? " · Older evidence" : ""}</small>
              : <small>Publication date unavailable</small>}
          </div>;
        })}
      </details>}
      {message.role === "assistant" && message.job_id && <>
        <button type="button" className="ask-report-button" onClick={() => onDownload(message.job_id!)}>
          <Download size={16} aria-hidden="true" /> Download report PDF
        </button>
        <Link className="ask-report-button" href={`/research-reports?job=${encodeURIComponent(message.job_id)}`}>
          <FileText size={16} aria-hidden="true" /> Build editable report
        </Link>
      </>}
      {message.role === "assistant" && <div className="ask-answer-actions">
        <button type="button" onClick={async () => {
          try { await navigator.clipboard.writeText(message.content); setCopyState("copied"); }
          catch { setCopyState("failed"); }
        }}><Copy size={15} aria-hidden="true" /> {copyState === "copied" ? "Copied" : "Copy answer"}</button>
        {copyState === "failed" && <span role="status">Copy unavailable. Select the answer text to copy it.</span>}
      </div>}
      {message.role === "assistant" && <AskAnswerFeedback messageId={message.id} />}
    </article>
  );
});
