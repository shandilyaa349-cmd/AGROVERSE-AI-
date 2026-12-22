"use client";

import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import { takeHomeAskDraft } from "@/lib/ask-draft";
import {
  ArrowUp,
  Square,
  RotateCcw,
  Paperclip,
  SlidersHorizontal,
} from "lucide-react";
import { AG_CATEGORIES, COMMON_COUNTRIES } from "@/lib/constants";
import type {
  AskAgentTemplate,
  AskDepth,
  AskDocument,
  AskJob,
  AskMode,
  AskReasoningEffort,
  BrowserProfileMeta,
  GoogleDriveFileItem,
  VaultSecretMeta,
} from "@/lib/ask-types";
import { askApi } from "@/lib/ask-api";
import { AIModelSelector, useAISelection } from "@/components/AIModelSelector";

const MODES: Array<{ id: AskMode; label: string }> = [
  { id: "auto", label: "Auto" },
  { id: "agent", label: "Agent" },
  { id: "search", label: "Search" },
  { id: "fetch", label: "Fetch" },
  { id: "browser", label: "Browser" },
  { id: "monitor", label: "Monitor" },
  { id: "research", label: "Research" },
  { id: "datasets", label: "Datasets" },
];

export const SUGGESTED_PROMPTS = [
  "Find UAE buyers for Indian basmati rice.",
  "Compare turmeric suppliers in India.",
  "Research agricultural export requirements.",
  "Analyze this supplier document.",
  "Draft a bulk rice RFQ.",
];

const AGENT_TEMPLATE_OPTIONS: Array<{ id: AskAgentTemplate; label: string; hint: string }> = [
  { id: "", label: "Template: Standard ASK", hint: "Default multi-role agricultural trade intelligence" },
  {
    id: "deep-research",
    label: "Template: Deep Researcher",
    hint: "3-5 sub-questions, primary-first fetch & citation audit + Confidence & Gaps",
  },
  {
    id: "support-agent",
    label: "Template: Support Agent",
    hint: "Notion KB & uploaded docs only; flags <80% confidence for Slack handoff",
  },
  {
    id: "contract-clause-extraction",
    label: "Template: Contract Tracker",
    hint: "Box/PDF/DOCX verbatim clauses, [CONTRACT DATE] priorities & Asana tasks",
  },
];

export interface ComposerSubmitPayload {
  goal: string;
  mode: AskMode;
  depth: AskDepth;
  agentTemplate: AskAgentTemplate;
  reasoningEffort: AskReasoningEffort;
  filters: Record<string, unknown>;
  maxRecords: number;
  budget: { max_seconds: number; max_cost_usd: number; max_urls: number; max_time_seconds?: number; max_fetch_urls?: number };
  outputSchema: Record<string, unknown> | null;
  vaultSecretRefs: string[];
  browserProfileId: string | null;
  attachments: Array<{ name: string; url?: string; kind?: string; document_id?: string }>;
  extraParams: Record<string, unknown>;
}

export function AskComposer({
  mode,
  setMode,
  depth,
  setDepth,
  activeJob,
  submitting,
  jobActionPending,
  vaultSecrets,
  browserProfiles,
  goal,
  setGoal,
  onSubmit,
  onUploadAttachment,
  onCancel,
  onRetry,
  onQuickAction,
  initialDocument,
}: {
  mode: AskMode;
  setMode: (m: AskMode) => void;
  depth: AskDepth;
  setDepth: (d: AskDepth) => void;
  activeJob: AskJob | null;
  submitting: boolean;
  jobActionPending: boolean;
  vaultSecrets: VaultSecretMeta[];
  browserProfiles: BrowserProfileMeta[];
  installedModels?: string[];
  goal: string;
  setGoal: (value: string) => void;
  onSubmit: (payload: ComposerSubmitPayload) => Promise<boolean>;
  onUploadAttachment: (file: File) => Promise<AskDocument>;
  onCancel: (jobId: string) => void;
  onRetry: (jobId: string) => void;
  onQuickAction?: (kind: "start_browser" | "create_monitor" | "create_dataset", params: Record<string, unknown>) => void;
  initialDocument?: AskDocument;
}) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const goalRef = useRef<HTMLTextAreaElement>(null);
  const modelPanelRef = useRef<HTMLDetailsElement>(null);
  const [sendError, setSendError] = useState("");
  useLayoutEffect(() => {
    const input = goalRef.current;
    if (!input) return;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 220)}px`;
  }, [goal]);
  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      const draft = takeHomeAskDraft();
      if (draft) setGoal(draft);
    });
    return () => { active = false; };
  }, [setGoal]);
  const [agentTemplate, setAgentTemplate] = useState<AskAgentTemplate>("");
  const [reasoningEffort, setReasoningEffort] = useState<AskReasoningEffort>("low");
  const aiSelection = useAISelection();
  // Neutral defaults are important: a request such as “find 12 buyers worldwide”
  // must not silently become an UAE/rice query.
  const [countries, setCountries] = useState<string[]>([]);
  const [category, setCategory] = useState("");
  const [hsCode, setHsCode] = useState("");
  const [maxRecords, setMaxRecords] = useState(10);
  const [maxSeconds, setMaxSeconds] = useState(60);
  const [maxCostUsd, setMaxCostUsd] = useState(0);
  const [showAdvanced, setShowAdvanced] = useState(false);

  // Mode-specific inputs
  const [allowedDomains, setAllowedDomains] = useState("");
  const [blockedDomains, setBlockedDomains] = useState("");
  const [fetchUrls, setFetchUrls] = useState("");
  const [fetchFormat, setFetchFormat] = useState<"markdown" | "text" | "structured">("markdown");
  const [cachePref, setCachePref] = useState<"prefer_fresh" | "allow_cached">("prefer_fresh");
  const [includeSelector, setIncludeSelector] = useState("");
  const [excludeSelector, setExcludeSelector] = useState("");
  const [extractLinks, setExtractLinks] = useState(true);
  const [extractImages, setExtractImages] = useState(false);
  const [extractMetadata, setExtractMetadata] = useState(true);

  const [browserUrl, setBrowserUrl] = useState("https://apeda.gov.in/");
  const [browserTimeout, setBrowserTimeout] = useState<5 | 15 | 30 | 60>(15);
  const [browserProfileId, setBrowserProfileId] = useState<string>("");

  const [monitorName, setMonitorName] = useState("");
  const [monitorTarget, setMonitorTarget] = useState("");
  const [monitorCadence, setMonitorCadence] = useState(60);
  const [monitorKind, setMonitorKind] = useState<"research" | "topic" | "url">("research");

  const [datasetName, setDatasetName] = useState("");
  const [datasetColumns, setDatasetColumns] = useState(
    "company_name, country, website, contact_email, verification_state, source_url"
  );

  const [schemaText, setSchemaText] = useState("");
  const [selectedVaultRefs, setSelectedVaultRefs] = useState<string[]>([]);
  const [attachmentUrl, setAttachmentUrl] = useState("");
  const [attachments, setAttachments] = useState<
    Array<{ name: string; url?: string; kind?: string; document_id?: string; preview?: string; status?: string }>
  >([]);
  const previews = useRef(new Set<string>());
  useEffect(() => {
    if (!initialDocument) return;
    const document = initialDocument;
    let active = true;
    queueMicrotask(() => {
      if (active) setAttachments(prev => prev.some(a => a.document_id === document.id) ? prev :
        [...prev, { name: document.original_filename, kind: "document", document_id: document.id, status: document.status }].slice(0, 5));
    });
    return () => { active = false; };
  }, [initialDocument]);
  useEffect(() => {
    const urls = previews.current;
    return () => { urls.forEach(url => URL.revokeObjectURL(url)); urls.clear(); };
  }, []);
  const [uploadingAttachment, setUploadingAttachment] = useState(false);
  const [attachmentError, setAttachmentError] = useState("");
  const [validationError, setValidationError] = useState("");
  const [driveOpen, setDriveOpen] = useState(false);
  const [driveQuery, setDriveQuery] = useState("");
  const [driveFiles, setDriveFiles] = useState<GoogleDriveFileItem[]>([]);
  const [driveLoading, setDriveLoading] = useState(false);
  const [driveError, setDriveError] = useState("");

  const isRunning =
    activeJob && (activeJob.status === "queued" || activeJob.status === "running");

  const handleAddAttachment = () => {
    const trimmed = attachmentUrl.trim();
    if (!trimmed) return;
    if (attachments.length >= 5) { setAttachmentError("Attach up to five items per request."); return; }
    try {
      const url = new URL(trimmed);
      if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) throw new Error();
    } catch { setAttachmentError("Enter a valid HTTP or HTTPS URL without credentials."); return; }
    setAttachmentError("");
    setAttachments((prev) => [
      ...prev,
      { name: trimmed.split("/").pop() || "source-link", url: trimmed, kind: "url" },
    ]);
    setAttachmentUrl("");
  };

  const handleFileAttachment = async (file: File | null) => {
    if (!file) return;
    setAttachmentError("");
    const image = /\.(png|jpe?g|webp)$/i.test(file.name);
    if (image && !aiSelection.vision) {
      setAttachmentError("Select a vision-capable model before attaching an image."); return;
    }
    if (!/\.(pdf|docx|csv|xlsx|txt|png|jpe?g|webp)$/i.test(file.name) || file.size === 0) {
      setAttachmentError("Choose a supported document or image.");
      return;
    }
    if (attachments.length >= 5) {
      setAttachmentError("Attach up to five documents per research request.");
      return;
    }
    if (file.size > (image ? 5 : 10) * 1024 * 1024) {
      setAttachmentError(image ? "Images must be 5 MB or smaller." : "Documents must be 10 MB or smaller.");
      return;
    }
    setUploadingAttachment(true);
    try {
      const document = await onUploadAttachment(file);
      const preview = image ? URL.createObjectURL(file) : undefined;
      if (preview) previews.current.add(preview);
      setAttachments((prev) => [...prev, {
        name: document.original_filename,
        kind: "document",
        document_id: document.id,
        status: document.status,
        preview,
      }]);
    } catch (error) {
      setAttachmentError(error instanceof Error ? error.message : "Document upload failed.");
    } finally {
      setUploadingAttachment(false);
    }
  };

  const handleLoadDriveFiles = async (q = driveQuery) => {
    setDriveError("");
    setDriveLoading(true);
    try {
      const res = await askApi.listDriveFiles(q);
      setDriveFiles(res.files);
    } catch (err) {
      setDriveError(err instanceof Error ? err.message : "Could not load Google Drive files.");
    } finally {
      setDriveLoading(false);
    }
  };

  const handleImportDriveFile = async (file: GoogleDriveFileItem) => {
    if (attachments.length >= 5) {
      setAttachmentError("Attach up to five documents per research request.");
      return;
    }
    setUploadingAttachment(true);
    setDriveError("");
    try {
      const doc = await askApi.importDriveFile(file.id);
      setAttachments((prev) => [
        ...prev,
        { name: doc.original_filename, kind: "document", document_id: doc.id, status: doc.status },
      ]);
      setDriveOpen(false);
    } catch (err) {
      setDriveError(err instanceof Error ? err.message : "Google Drive import failed.");
    } finally {
      setUploadingAttachment(false);
    }
  };

  const handleFormSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isRunning || submitting || uploadingAttachment) return;
    setValidationError("");
    setSendError("");

    if (mode === "browser" && onQuickAction && !goal.trim()) {
      if (!browserUrl.trim()) {
        setValidationError("Enter a public URL to start an isolated browser session.");
        return;
      }
      onQuickAction("start_browser", {
        start_url: browserUrl.trim(),
        timeout_minutes: browserTimeout,
        profile_id: browserProfileId || null,
      });
      return;
    }

    if (mode === "monitor" && onQuickAction && monitorTarget.trim()) {
      onQuickAction("create_monitor", {
        name: monitorName.trim() || `Watch: ${monitorTarget.trim().slice(0, 40)}`,
        target_type: monitorKind === "research" ? "rfq_watch" : monitorKind,
        target_value: monitorTarget.trim(),
        condition_prompt: goal.trim() || "Alert on meaningful agricultural trade changes",
        cadence_minutes: monitorCadence,
        notify_in_app: true,
      });
      return;
    }

    if (mode === "datasets" && onQuickAction && datasetName.trim()) {
      const cols = datasetColumns
        .split(",")
        .map((c) => c.trim())
        .filter(Boolean)
        .map((name) => ({ name, type: "string" }));
      onQuickAction("create_dataset", {
        name: datasetName.trim(),
        prompt: goal.trim() || datasetName.trim(),
        schema_json: cols,
        filters_json: {
          ...(countries.length === 1 ? { country: countries[0] } : {}),
          ...(countries.length > 1 ? { countries } : {}),
          category_slug: category || undefined,
          hs_code: hsCode.trim() || undefined,
        },
        target_count: maxRecords,
      });
      return;
    }

    let parsedSchema: Record<string, unknown> | null = null;
    if (schemaText.trim()) {
      try {
        parsedSchema = JSON.parse(schemaText) as Record<string, unknown>;
      } catch {
        parsedSchema = { raw_schema_prompt: schemaText.trim() };
      }
    }

    const extraParams: Record<string, unknown> = {};
    if (!aiSelection.ready) {
      if (modelPanelRef.current) {
        modelPanelRef.current.open = true;
        modelPanelRef.current.querySelector("summary")?.focus();
      }
      setValidationError("Review model availability and any cloud authorization or cost limit.");
      return;
    }
    if (attachments.some(a => a.preview) && !aiSelection.vision) {
      setValidationError("Choose a vision-capable model or remove the image."); return;
    }
    Object.assign(extraParams, aiSelection.params);
    if (mode === "search") {
      extraParams.allowed_domains = allowedDomains
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      extraParams.blocked_domains = blockedDomains
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      extraParams.limit = maxRecords;
    } else if (mode === "fetch") {
      extraParams.urls = fetchUrls
        .split(/\r?\n|,/)
        .map((s) => s.trim())
        .filter(Boolean)
        .slice(0, 10);
      extraParams.format = fetchFormat;
      extraParams.cache_preference = cachePref;
      extraParams.include_selectors = includeSelector
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      extraParams.exclude_selectors = excludeSelector
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      extraParams.extract_links = extractLinks;
      extraParams.extract_images = extractImages;
      extraParams.extract_metadata = extractMetadata;
    } else if (mode === "browser") {
      extraParams.start_url = browserUrl.trim();
      extraParams.timeout_minutes = browserTimeout;
    } else if (mode === "datasets") {
      extraParams.schema_fields = datasetColumns
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
    }

    const resolvedGoal =
      goal.trim() || (attachments.length ? "Analyze the attached document." : "") ||
      (mode === "fetch" && fetchUrls.trim()
        ? `Fetch ${fetchUrls.split(/\r?\n|,/)[0] || "selected URLs"}`
        : mode === "browser" && browserUrl.trim()
        ? `Browse ${browserUrl}`
        : "");

    if (resolvedGoal.trim().length < 2 || resolvedGoal.length > 4000) {
      setValidationError(
        resolvedGoal ? "Enter a question between 2 and 4,000 characters." : mode === "fetch"
          ? "Enter a research goal or at least one public URL to fetch."
          : mode === "monitor"
          ? "Enter a monitor target (goal, topic, or URL) or a research goal."
          : mode === "datasets"
          ? "Enter a dataset name or a research goal."
          : "Enter a research goal or pick a suggested prompt above."
      );
      return;
    }

    const sent = await onSubmit({
      goal: resolvedGoal,
      mode,
      depth,
      agentTemplate,
      reasoningEffort,
      filters: {
        ...(countries.length === 1 ? { country: countries[0] } : {}),
        ...(countries.length > 1 ? { countries } : {}),
        category_slug: category || undefined,
        hs_code: hsCode.trim() || undefined,
      },
      maxRecords,
      budget: {
        max_seconds: maxSeconds,
        max_cost_usd: maxCostUsd,
        max_urls: 10,
      },
      outputSchema: parsedSchema,
      vaultSecretRefs: selectedVaultRefs,
      browserProfileId: browserProfileId || null,
      attachments: attachments.map(a => ({ name: a.name, url: a.url, kind: a.kind, document_id: a.document_id })),
      extraParams,
    });
    if (!sent) setSendError("Your question could not be sent. Your draft is preserved. Try again.");
    if (sent) {
      previews.current.forEach(url => URL.revokeObjectURL(url)); previews.current.clear();
      setGoal(""); setAttachments([]); setAttachmentError(""); aiSelection.setConsent(false);
    }
  };

  return (
    <form onSubmit={handleFormSubmit} className="ask-composer">
      <label htmlFor="ask-goal" className="sr-only">Research question</label>
      <textarea id="ask-goal" ref={goalRef} rows={2} maxLength={4000} value={goal}
        disabled={submitting}
        onChange={(event) => { setGoal(event.target.value); setSendError(""); }}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault(); event.currentTarget.form?.requestSubmit();
          }
        }}
        placeholder="Ask about agricultural buyers, suppliers or trade requirements..."
      />
      <div className="ask-composer-toolbar">
        <label className="ask-mode-select">
          <span className="sr-only">Research mode</span>
          <select value={mode === "research" && depth === "deep" ? "deep_research" : mode} onChange={(event) => {
            const value = event.target.value;
            if (value === "document_analysis") { setMode("auto"); fileInputRef.current?.click(); return; }
            if (value === "deep_research") { setDepth("deep"); setMode("research"); return; }
            if (value === "research") setDepth("standard");
            setMode(value as AskMode);
          }}>
            <option value="auto">Auto</option>
            <option value="search">Search</option>
            <option value="research">Research</option>
            <option value="deep_research">Deep research</option>
            <option value="document_analysis">Document analysis · attach</option>
            {!["auto", "search", "research"].includes(mode) && <option value={mode}>{mode}</option>}
          </select>
        </label>
        <label className="ask-attach-button">
          <Paperclip size={16} aria-hidden="true" /> Analyze file
          <input ref={fileInputRef} type="file" accept={aiSelection.vision ? ".pdf,.docx,.csv,.xlsx,.txt,.png,.jpg,.jpeg,.webp" : ".pdf,.docx,.csv,.xlsx,.txt"}
            disabled={uploadingAttachment || submitting} className="sr-only"
            onChange={(event) => {
              const file = event.target.files?.[0] || null;
              event.currentTarget.value = "";
              if (file) { setMode("auto"); void handleFileAttachment(file); }
            }} />
        </label>
      <details className="ask-model-panel" ref={modelPanelRef}>
        <summary>Model · {aiSelection.loading ? "Loading" : aiSelection.error || aiSelection.invalid ? "Unavailable" : aiSelection.provider ? `${aiSelection.provider.name} / ${aiSelection.selection.split("|").slice(1).join("|")}` : aiSelection.profile !== "auto" ? aiSelection.profile.replaceAll("_", " ") : "Auto"}</summary>
        <AIModelSelector state={aiSelection} />
      </details>
        <span className="ask-enter-hint">Enter to send · Shift+Enter for a new line</span>
      </div>
      {uploadingAttachment && <p role="status" className="ask-upload-status">Uploading and indexing document…</p>}
      {attachmentError && <p role="alert" className="ask-upload-error">{attachmentError}</p>}
      {attachments.length > 0 && <div className="ask-attachment-list">
        {attachments.map((attachment, index) => <span key={index}>
          {attachment.preview && /* eslint-disable-next-line @next/next/no-img-element */
            <img src={attachment.preview} alt="" width={36} height={36} />}
          {attachment.name} · {attachment.status ? attachment.status.replaceAll("_", " ") : "Attached"}
          <button type="button" aria-label={`Remove ${attachment.name}`}
            onClick={() => {
              if (attachment.preview) { URL.revokeObjectURL(attachment.preview); previews.current.delete(attachment.preview); }
              setAttachments((prev) => prev.filter((_, i) => i !== index));
            }}>×</button>
        </span>)}
      </div>}
      <details className="ask-advanced-controls">
        <summary>Advanced research controls</summary>
        <div className="ask-advanced-body">
          <Link className="ask-workspace-link" href="/ai-workspace?tab=agents">Launch a research agent</Link>
          <label className="ask-advanced-mode">Tool mode
            <select value={mode} onChange={(event) => setMode(event.target.value as AskMode)}>
              {MODES.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
            </select>
          </label>
          {mode === "research" && <p className="text-sm text-muted">Research uses permitted source fetching and browser enrichment when available.</p>}
      {/* Mode-Specific Controls */}
      {mode === "search" && (
        <div className="grid gap-2.5 rounded-lg border border-line bg-canvas p-3 text-xs sm:grid-cols-2">
          <div>
            <label htmlFor="ask-allow-dom" className="mb-1 block text-muted">
              Allowed Domains (comma-separated)
            </label>
            <input
              id="ask-allow-dom"
              value={allowedDomains}
              onChange={(e) => setAllowedDomains(e.target.value)}
              placeholder="apeda.gov.in, dgft.gov.in"
              className="input-dark text-xs"
            />
          </div>
          <div>
            <label htmlFor="ask-block-dom" className="mb-1 block text-muted">
              Blocked Domains
            </label>
            <input
              id="ask-block-dom"
              value={blockedDomains}
              onChange={(e) => setBlockedDomains(e.target.value)}
              placeholder="spam-domain.example"
              className="input-dark text-xs"
            />
          </div>
        </div>
      )}

      {mode === "fetch" && (
        <div className="space-y-2.5 rounded-lg border border-line bg-canvas p-3 text-xs">
          <div>
            <label htmlFor="ask-fetch-urls" className="mb-1 block font-medium text-ink">
              Public HTTP(S) URLs (one per line, max 10)
            </label>
            <textarea
              id="ask-fetch-urls"
              rows={2}
              value={fetchUrls}
              onChange={(e) => setFetchUrls(e.target.value)}
              placeholder="https://apeda.gov.in/"
              className="input-dark font-mono text-xs"
            />
          </div>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            <select
              aria-label="Fetch output format"
              value={fetchFormat}
              onChange={(e) => setFetchFormat(e.target.value as "markdown" | "text" | "structured")}
              className="input-dark text-xs"
            >
              <option value="markdown">Markdown</option>
              <option value="text">Plain Text</option>
              <option value="structured">Structured JSON</option>
            </select>
            <select
              aria-label="Cache preference"
              value={cachePref}
              onChange={(e) => setCachePref(e.target.value as "prefer_fresh" | "allow_cached")}
              className="input-dark text-xs"
            >
              <option value="prefer_fresh">Prefer Fresh</option>
              <option value="allow_cached">Allow Cached</option>
            </select>
            <input
              type="text"
              placeholder="Include CSS selector"
              value={includeSelector}
              onChange={(e) => setIncludeSelector(e.target.value)}
              className="input-dark text-xs"
            />
            <input
              type="text"
              placeholder="Exclude CSS selector"
              value={excludeSelector}
              onChange={(e) => setExcludeSelector(e.target.value)}
              className="input-dark text-xs"
            />
          </div>
          <div className="flex flex-wrap gap-4 text-[11px] text-muted">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={extractLinks} onChange={(e) => setExtractLinks(e.target.checked)} />
              Extract Links
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={extractImages} onChange={(e) => setExtractImages(e.target.checked)} />
              Extract Images
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={extractMetadata} onChange={(e) => setExtractMetadata(e.target.checked)} />
              Extract Metadata
            </label>
          </div>
        </div>
      )}

      {mode === "browser" && (
        <div className="grid gap-2.5 rounded-lg border border-line bg-canvas p-3 text-xs sm:grid-cols-3">
          <div className="sm:col-span-2">
            <label htmlFor="ask-browser-url" className="mb-1 block text-muted">
              Start URL (SSRF-checked public HTTPS/HTTP)
            </label>
            <input
              id="ask-browser-url"
              type="url"
              value={browserUrl}
              onChange={(e) => setBrowserUrl(e.target.value)}
              className="input-dark font-mono text-xs"
            />
          </div>
          <div>
            <label htmlFor="ask-browser-timeout" className="mb-1 block text-muted">
              Session Timeout
            </label>
            <select
              id="ask-browser-timeout"
              value={browserTimeout}
              onChange={(e) => setBrowserTimeout(Number(e.target.value) as 5 | 15 | 30 | 60)}
              className="input-dark text-xs"
            >
              <option value={5}>5 min</option>
              <option value={15}>15 min</option>
              <option value={30}>30 min</option>
              <option value={60}>60 min</option>
            </select>
          </div>
        </div>
      )}

      {mode === "monitor" && (
        <div className="grid gap-2.5 rounded-lg border border-line bg-canvas p-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <input
            type="text"
            placeholder="Monitor Rule Name"
            value={monitorName}
            onChange={(e) => setMonitorName(e.target.value)}
            className="input-dark text-xs"
          />
          <select
            aria-label="Monitor behavior"
            value={monitorKind}
            onChange={(e) => setMonitorKind(e.target.value as "research" | "topic" | "url")}
            className="input-dark text-xs"
          >
            <option value="research">Scheduled customer research</option>
            <option value="topic">Watch topic changes</option>
            <option value="url">Watch URL changes</option>
          </select>
          <input
            type="text"
            placeholder={monitorKind === "research" ? "Research goal (e.g. Find 12 wheat buyers in UAE)" : "URL or topic"}
            value={monitorTarget}
            onChange={(e) => setMonitorTarget(e.target.value)}
            className="input-dark text-xs"
          />
          <select
            aria-label="Monitor cadence"
            value={monitorCadence}
            onChange={(e) => setMonitorCadence(Number(e.target.value))}
            className="input-dark text-xs"
          >
            <option value={15}>Every 15 min</option>
            <option value={60}>Hourly</option>
            <option value={360}>Every 6 hours</option>
            <option value={1440}>Daily</option>
          </select>
          {monitorKind === "research" && (
            <p className="sm:col-span-2 lg:col-span-4 rounded-md border border-line bg-leaf px-2.5 py-2 text-[11px] text-brand">
              Each scheduled run performs bounded ASK Research, refreshes this monitor&apos;s customer dataset, and records changed leads in Monitor History.
            </p>
          )}
        </div>
      )}

      {mode === "datasets" && (
        <div className="grid gap-2.5 rounded-lg border border-line bg-canvas p-3 text-xs sm:grid-cols-2">
          <input
            type="text"
            placeholder="Dataset Name (e.g. UAE Basmati Buyers)"
            value={datasetName}
            onChange={(e) => setDatasetName(e.target.value)}
            className="input-dark text-xs"
          />
          <input
            type="text"
            placeholder="Columns (comma-separated)"
            value={datasetColumns}
            onChange={(e) => setDatasetColumns(e.target.value)}
            className="input-dark font-mono text-xs"
          />
        </div>
      )}

      {/* Agent Template & Reasoning Effort Selector */}
      <div className="grid gap-2.5 rounded-lg border border-line bg-canvas p-2.5 sm:grid-cols-2">
        <div>
          <label htmlFor="ask-agent-template" className="mb-1 block text-[11px] font-semibold text-ink">
            Agent Template
          </label>
          <select
            id="ask-agent-template"
            aria-label="Agent template"
            value={agentTemplate}
            onChange={(e) => setAgentTemplate(e.target.value as AskAgentTemplate)}
            className="input-dark text-xs"
          >
            {AGENT_TEMPLATE_OPTIONS.map((tpl) => (
              <option key={tpl.id || "standard"} value={tpl.id}>
                {tpl.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="ask-reasoning-effort" className="mb-1 block text-[11px] font-semibold text-ink">
            Reasoning Effort
          </label>
          <select
            id="ask-reasoning-effort"
            aria-label="Reasoning effort"
            value={reasoningEffort}
            onChange={(e) => setReasoningEffort(e.target.value as AskReasoningEffort)}
            className="input-dark text-xs"
          >
            <option value="low">Effort: Low (fast / concise)</option>
            <option value="medium">Effort: Medium (balanced)</option>
            <option value="high">Effort: High (deep synthesis)</option>
          </select>
        </div>
        <div className="sm:col-span-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
          <span>
            {AGENT_TEMPLATE_OPTIONS.find((t) => t.id === agentTemplate)?.hint}
          </span>
          <div className="flex flex-wrap gap-1.5">
            <label className="btn-secondary inline-flex cursor-pointer items-center gap-1 px-2.5 py-1 text-[11px]">
              <Paperclip className="h-3 w-3" />
              Attach PDF/DOCX
              <input
                type="file"
                accept=".pdf,.docx,.csv,.xlsx,.txt"
                disabled={uploadingAttachment}
                className="sr-only"
                onChange={(e) => {
                  void handleFileAttachment(e.target.files?.[0] || null);
                  e.currentTarget.value = "";
                }}
              />
            </label>
            <button
              type="button"
              onClick={() => {
                const next = !driveOpen;
                setDriveOpen(next);
                if (next) void handleLoadDriveFiles();
              }}
              className="btn-secondary px-2.5 py-1 text-[11px]"
            >
              Import from Drive
            </button>
          </div>
        </div>
        {!showAdvanced && (uploadingAttachment || attachmentError || attachments.length > 0) && (
          <div className="sm:col-span-2 space-y-1">
            {uploadingAttachment && <p role="status" className="text-[11px] text-muted">Uploading and indexing document…</p>}
            {attachmentError && <p role="alert" className="text-[11px] text-danger">{attachmentError}</p>}
            {attachments.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {attachments.map((att, idx) => (
                  <span
                    key={idx}
                    className="inline-flex items-center gap-1 rounded border border-line bg-paper px-2 py-0.5 text-[11px] text-ink"
                  >
                    {att.name}
                    <button
                      type="button"
                      aria-label={`Remove ${att.name}`}
                      onClick={() => setAttachments((prev) => prev.filter((_, i) => i !== idx))}
                      className="font-bold text-muted"
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Common Filters, Brain & Depth */}
      <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-5">
        <select
          aria-label="Research depth"
          value={depth}
          onChange={(e) => setDepth(e.target.value as AskDepth)}
          className="input-dark text-xs"
        >
          <option value="quick">Depth: Quick</option>
          <option value="standard">Depth: Standard</option>
          <option value="deep">Depth: Deep</option>
        </select>
        <div className="ask-country-control">
          <label htmlFor="ask-country-add">Target countries</label>
          <select id="ask-country-add" value="" onChange={event => {
            const country = event.target.value;
            if (country) setCountries(previous => previous.includes(country) ? previous : [...previous, country]);
          }} className="input-dark text-xs">
            <option value="">{countries.length ? "Add country" : "All countries"}</option>
            {COMMON_COUNTRIES.filter(c => !countries.includes(c.code)).map(c =>
              <option key={c.code} value={c.code}>{c.code} - {c.name}</option>)}
          </select>
          {countries.length > 0 && <div className="ask-country-chips">
            {countries.map(country => <button key={country} type="button" aria-label={"Remove country " + country}
              onClick={() => setCountries(previous => previous.filter(c => c !== country))}>{country} x</button>)}
            <button type="button" onClick={() => setCountries([])}>Clear all</button>
          </div>}
        </div>
        <select
          aria-label="Agricultural category"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="input-dark text-xs"
        >
          <option value="">All Agriculture</option>
          {AG_CATEGORIES.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </select>
        <input
          type="text"
          aria-label="HS code filter"
          placeholder="HS Code (e.g. 100630)"
          value={hsCode}
          onChange={(e) => setHsCode(e.target.value)}
          className="input-dark font-mono text-xs"
        />
      </div>

      {/* Advanced Controls Toggle (Schema, Budgets, Vault, Profiles, Attachments) */}
      <div>
        <button
          type="button"
          aria-expanded={showAdvanced}
          onClick={() => setShowAdvanced((v) => !v)}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-brand hover:underline"
        >
          <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
          {showAdvanced ? "Hide Schema, Budgets, Vault & Attachments" : "Schema, Budgets, Vault & Attachments"}
        </button>

        {showAdvanced && (
          <div className="mt-3 space-y-3 rounded-lg border border-line bg-canvas p-3 text-xs">
            <div className="grid gap-2.5 sm:grid-cols-3">
              <div>
                <label htmlFor="ask-max-rec" className="mb-1 block text-muted">
                  Max Records
                </label>
                <input
                  id="ask-max-rec"
                  type="number"
                  min={1}
                  max={50}
                  value={maxRecords}
                  onChange={(e) => setMaxRecords(Number(e.target.value))}
                  className="input-dark text-xs"
                />
              </div>
              <div>
                <label htmlFor="ask-max-sec" className="mb-1 block text-muted">
                  Time Cap (sec)
                </label>
                <input
                  id="ask-max-sec"
                  type="number"
                  min={10}
                  max={300}
                  value={maxSeconds}
                  onChange={(e) => setMaxSeconds(Number(e.target.value))}
                  className="input-dark text-xs"
                />
              </div>
              <div>
                <label htmlFor="ask-max-usd" className="mb-1 block text-muted">
                  External Spend Cap ($0 = Local Free)
                </label>
                <input
                  id="ask-max-usd"
                  type="number"
                  min={0}
                  step="0.01"
                  value={maxCostUsd}
                  onChange={(e) => setMaxCostUsd(Number(e.target.value))}
                  className="input-dark text-xs"
                />
              </div>
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2">
              <div>
                <label htmlFor="ask-profile-sel" className="mb-1 block text-muted">
                  Browser Profile (Optional)
                </label>
                <select
                  id="ask-profile-sel"
                  value={browserProfileId}
                  onChange={(e) => setBrowserProfileId(e.target.value)}
                  className="input-dark text-xs"
                >
                  <option value="">Ephemeral Isolated Context</option>
                  {browserProfiles.map((bp) => (
                    <option key={bp.id} value={bp.id}>
                      {bp.name} ({bp.domain_scope})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <span className="mb-1 block text-muted">Vault Credential Refs</span>
                {vaultSecrets.length === 0 ? (
                  <p className="text-[11px] text-muted">No Vault secret refs configured</p>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    {vaultSecrets.map((vs) => (
                      <label key={vs.id} className="inline-flex items-center gap-1 text-[11px]">
                        <input
                          type="checkbox"
                          checked={selectedVaultRefs.includes(vs.id)}
                          onChange={() =>
                            setSelectedVaultRefs((prev) =>
                              prev.includes(vs.id)
                                ? prev.filter((x) => x !== vs.id)
                                : [...prev, vs.id]
                            )
                          }
                        />
                        {vs.name}
                      </label>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div>
              <label htmlFor="ask-schema-json" className="mb-1 block text-muted">
                Structured Output Schema (optional JSON)
              </label>
              <textarea
                id="ask-schema-json"
                rows={2}
                value={schemaText}
                onChange={(e) => setSchemaText(e.target.value)}
                placeholder='{"company_name": "string", "hs_code": "string"}'
                className="input-dark font-mono text-xs"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <input
                type="url"
                placeholder="Attach permitted URL (https://...)"
                value={attachmentUrl}
                onChange={(e) => setAttachmentUrl(e.target.value)}
                className="input-dark flex-1 text-xs"
              />
              <button
                type="button"
                onClick={handleAddAttachment}
                className="btn-secondary px-3 py-1.5 text-xs"
              >
                Add URL
              </button>
              <label className="btn-secondary inline-flex cursor-pointer items-center gap-1 px-3 py-1.5 text-xs">
                <Paperclip className="h-3.5 w-3.5" />
                Attach PDF/DOCX/CSV/XLSX
                <input
                  type="file"
                  accept=".pdf,.docx,.csv,.xlsx,.txt"
                  disabled={uploadingAttachment}
                  className="sr-only"
                  onChange={(e) => {
                    void handleFileAttachment(e.target.files?.[0] || null);
                    e.currentTarget.value = "";
                  }}
                />
              </label>
              <button
                type="button"
                onClick={() => {
                  const next = !driveOpen;
                  setDriveOpen(next);
                  if (next) void handleLoadDriveFiles();
                }}
                className="btn-secondary px-3 py-1.5 text-xs"
              >
                Import from Drive
              </button>
            </div>
            {driveOpen && (
              <div className="rounded-lg border border-line bg-paper p-2.5 space-y-2 text-[11px]">
                <div className="flex flex-wrap gap-2">
                  <input
                    type="text"
                    placeholder="Search Google Drive files (PDF, Docs, Sheets)..."
                    value={driveQuery}
                    onChange={(e) => setDriveQuery(e.target.value)}
                    className="input-dark flex-1 text-xs"
                  />
                  <button
                    type="button"
                    onClick={() => void handleLoadDriveFiles()}
                    disabled={driveLoading}
                    className="btn-secondary px-2.5 py-1 text-xs"
                  >
                    {driveLoading ? "Loading…" : "Search Drive"}
                  </button>
                </div>
                {driveError && <p role="alert" className="text-danger">{driveError}</p>}
                {!driveLoading && !driveError && driveFiles.length === 0 && (
                  <p className="text-muted">No readable Drive files found (or enable `google-workspace-optional` in Settings).</p>
                )}
                {driveFiles.length > 0 && (
                  <ul className="max-h-40 space-y-1 overflow-y-auto">
                    {driveFiles.map((f) => (
                      <li key={f.id} className="flex items-center justify-between gap-2 rounded border border-line bg-canvas px-2 py-1">
                        <span className="truncate font-medium text-ink">{f.name}</span>
                        <button
                          type="button"
                          onClick={() => void handleImportDriveFile(f)}
                          disabled={uploadingAttachment}
                          className="btn-primary px-2 py-0.5 text-[10px]"
                        >
                          Import
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            {uploadingAttachment && <p role="status" className="text-[11px] text-muted">Uploading and indexing document…</p>}
            {attachmentError && <p role="alert" className="text-[11px] text-danger">{attachmentError}</p>}
            {attachments.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {attachments.map((att, idx) => (
                  <span
                    key={idx}
                    className="inline-flex items-center gap-1 rounded border border-line bg-paper px-2 py-0.5 text-[11px] text-ink"
                  >
                    {att.name}
                    <button type="button" aria-label={`Remove ${att.name}`} onClick={() => setAttachments((prev) => prev.filter((_, i) => i !== idx))} className="font-bold text-muted">×</button>
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

        </div>
      </details>

      {sendError && <p role="alert" className="ask-upload-error">{sendError}</p>}
      {validationError && (
        <p role="alert" className="rounded-md border border-danger-line bg-danger-surface px-3 py-2 text-xs text-danger">
          {validationError}
        </p>
      )}

      {/* Action Buttons */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
        <span className="text-[11px] text-muted">
          Research is read-only. External actions require approval.
        </span>
        <div className="flex flex-wrap items-center gap-2">
          {isRunning && activeJob && (
            <button
              type="button"
              disabled={jobActionPending}
              onClick={() => onCancel(activeJob.id)}
              className="btn-secondary inline-flex items-center gap-1.5 px-3 py-2 text-xs text-danger"
            >
              <Square className="h-3.5 w-3.5" /> Stop research
            </button>
          )}
          {activeJob && (activeJob.status === "failed" || activeJob.status === "cancelled") && (
            <button
              type="button"
              disabled={jobActionPending}
              onClick={() => onRetry(activeJob.id)}
              className="btn-secondary inline-flex items-center gap-1.5 px-3 py-2 text-xs"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Retry
            </button>
          )}
          <button
            type="submit"
            disabled={Boolean(isRunning) || submitting || uploadingAttachment}
            className="btn-primary inline-flex items-center gap-1.5 px-4 py-2 text-xs"
          >
            <ArrowUp className="h-4 w-4" aria-hidden="true" />
            {uploadingAttachment ? "Indexing…" : submitting ? "Starting…" : isRunning ? "Job in progress" : "Send question"}
          </button>
        </div>
      </div>
    </form>
  );
}
