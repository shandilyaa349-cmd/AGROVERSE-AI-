"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { ASK_API_BASE } from "@/lib/ask-api";

type Rating = "helpful" | "unhelpful" | "incorrect_citation";
type Feedback = { rating: Rating | null; comment: string | null; quality?: {
  claims: number; cited: number; supported: number; review_required: boolean;
} | null };

export function AskAnswerFeedback({ messageId }: { messageId: string }) {
  const [data, setData] = useState<Feedback | null>(null);
  const [rating, setRating] = useState<Rating | null>(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const endpoint = ASK_API_BASE + "/messages/" + encodeURIComponent(messageId) + "/feedback";

  async function load() {
    if (data || busy) return;
    setBusy(true); setError("");
    try {
      const result = await apiFetch<Feedback>(endpoint);
      setData(result); setRating(result.rating); setComment(result.comment || "");
    } catch { setError("Could not load answer feedback. Try opening this panel again."); }
    finally { setBusy(false); }
  }

  async function save() {
    if (!rating || busy) return;
    setBusy(true); setError(""); setSaved(false);
    try {
      await apiFetch(endpoint, { method: "PUT", body: JSON.stringify({ rating, comment }) });
      setSaved(true);
    } catch { setError("Feedback could not be saved. Please retry."); }
    finally { setBusy(false); }
  }

  return <details className="ask-message-sources" onToggle={event => { if (event.currentTarget.open) void load(); }}>
    <summary>Answer quality and feedback</summary>
    {busy && <p role="status">Loading or saving…</p>}
    {data?.quality && <p>Evidence check · {data.quality.cited}/{data.quality.claims} candidate claims cited,
      {" "}{data.quality.supported} matched excerpts. {data.quality.review_required && "Human review recommended."}
      {" "}This automatic check cannot establish factual accuracy.</p>}
    {data && !data.quality && <p>No automatic evidence check is available for this answer.</p>}
    <fieldset disabled={busy || !data}>
      <legend>Rate this answer</legend>
      {([["helpful", "Helpful"], ["unhelpful", "Unhelpful"], ["incorrect_citation", "Incorrect citation"]] as const).map(([value, label]) =>
        <label key={value} className="me-3"><input type="radio" name={messageId} checked={rating === value}
          onChange={() => { setRating(value); setSaved(false); }} /> {label}</label>)}
      <label className="mt-2 block">Optional comment
        <textarea className="input-dark block w-full" maxLength={1000} value={comment}
          onChange={event => { setComment(event.target.value); setSaved(false); }} />
      </label>
      <button type="button" className="btn-secondary mt-2" disabled={!rating || busy} onClick={() => void save()}>Save feedback</button>
    </fieldset>
    {saved && <p role="status">Feedback saved.</p>}
    {error && <p role="alert">{error}</p>}
  </details>;
}
