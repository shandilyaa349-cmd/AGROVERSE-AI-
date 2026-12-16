"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";

export function WorkspaceSharedDownload({ id, title }: { id: string; title: string }) {
  const [error, setError] = useState("");
  async function download() {
    setError("");
    try {
      const blob = await apiFetch<Blob>(`/workspace/shares/${id}/download`, { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a"); link.href = url; link.download = title; link.click();
      URL.revokeObjectURL(url);
    } catch (e) { setError(e instanceof Error ? e.message : "Download failed."); }
  }
  return <span><button type="button" className="btn-secondary" onClick={() => void download()}>Download</button>
    {error && <small role="alert"> {error}</small>}</span>;
}
