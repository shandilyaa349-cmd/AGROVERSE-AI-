export type AskMode =
  | "auto"
  | "agent"
  | "search"
  | "fetch"
  | "browser"
  | "monitor"
  | "research"
  | "datasets";

export type AskDepth = "quick" | "standard" | "deep";

export type AskAgentTemplate =
  | ""
  | "deep-research"
  | "support-agent"
  | "contract-clause-extraction";

export type AskReasoningEffort = "low" | "medium" | "high";

export type IntegrationStatus =
  | "not_installed"
  | "not_configured"
  | "disabled"
  | "connected"
  | "degraded"
  | "failed"
  | "update_available"
  | "unsupported";

export interface AskConversation {
  id: string;
  title: string;
  default_mode: AskMode;
  default_depth: AskDepth;
  language_hint?: string | null;
  context_json?: Record<string, unknown>;
  created_at: string;
  updated_at?: string;
}

export interface AskCitation {
  title?: string;
  url?: string;
  source_type?: string;
  retrieved_at?: string;
  published_at?: string | null;
  excerpt?: string;
  document_id?: string;
  page_number?: number | null;
  location?: string;
  chunk_index?: number | null;
  citation_numbers?: number[];
}

export interface CitationAuditSummary {
  primary_count: number;
  company_primary_count: number;
  secondary_only_count: number;
  fetched_count: number;
  authority_tiers?: Record<string, string>;
  secondary_only_sources?: string[];
  unfetched_sources?: string[];
}

export interface ContractDateItem {
  title: string;
  event: string;
  due_date: string;
  days_until_due: number;
  priority: "urgent" | "medium" | "low";
  source_clause: string;
  ambiguous?: boolean;
  document_citation?: AskCitation | null;
}

export interface ContractObligationItem {
  title: string;
  categories: string[];
  primary_category: string;
  verbatim_quote: string;
  ambiguous?: boolean;
  document_citation?: AskCitation | null;
}

export interface ContractTrackerResult {
  has_source_text: boolean;
  metadata: {
    contract_name?: string;
    parties?: string[];
    counterparty?: string;
    contract_type?: string;
    effective_date?: string | null;
    expiration_date?: string | null;
    contract_value?: string | null;
    box_file_id?: string | null;
  };
  timeline_dates: ContractDateItem[];
  obligations: ContractObligationItem[];
  ambiguous_flags?: Array<{ summary: string; verbatim_quote: string; reason: string }>;
  asana_draft?: {
    list_name: string;
    custom_fields?: Record<string, string>;
    tasks?: Array<{
      title: string;
      due_date?: string | null;
      priority?: string;
      tags?: string[];
      comment?: string;
    }>;
    status: string;
    note?: string;
  };
}

export interface SupportEscalationResult {
  confidence_score: number;
  threshold: number;
  escalated: boolean;
  searched_queries: string[];
  quoted_passages: Array<{
    title: string;
    quote: string;
    source_url?: string | null;
    document_id?: string | null;
    page_number?: number | null;
    location?: string | null;
    chunk_index?: number | null;
    source_type?: string;
  }>;
  source_links: string[];
  hypothesis: string;
  slack_status: string;
  review_status: "pending_review" | "handed_off" | "resolved";
  slack_draft?: { channel: string; message: string } | null;
  note?: string;
}

export interface ContractTrackerRunSummary {
  job_id: string;
  goal: string;
  status: string;
  created_at?: string | null;
  contract_tracker: ContractTrackerResult;
}

export interface SupportEscalationRunSummary {
  job_id: string;
  goal: string;
  status: string;
  created_at?: string | null;
  support_escalation: SupportEscalationResult;
}

export interface McpExecutionRecord {
  server: string;
  action: string;
  ok?: boolean;
  executed?: boolean;
  status?: string;
  tool_name?: string;
  message?: string;
}

export interface AskDocumentChunkItem {
  id: string;
  chunk_index: number;
  page_number?: number | null;
  location: string;
  content: string;
}

export interface AskDocumentChunksResponse {
  document: AskDocument;
  chunks: AskDocumentChunkItem[];
}

export interface AskDocument {
  id: string;
  original_filename: string;
  language_hint?: string | null;
  localized_titles?: Partial<Record<"en" | "hi" | "ar" | "fr" | "es" | "pt", string>> | null;
  content_type: string;
  size_bytes: number;
  status: "ready" | string;
  semantic_indexed?: boolean;
  can_manage?: boolean;
  created_at: string;
}

export interface AskMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  attachments_json?: Array<{ name?: string; url?: string; kind?: string }>;
  citations_json?: AskCitation[];
  job_id?: string | null;
  provider_used?: string | null;
  created_at: string;
}

export interface AskJob {
  id: string;
  conversation_id?: string | null;
  job_type?: string;
  mode: AskMode;
  depth?: AskDepth;
  status: "queued" | "running" | "completed" | "failed" | "cancelled" | "partial";
  provider_used?: string | null;
  cancel_requested?: boolean;
  budget_json?: Record<string, unknown>;
  usage_summary_json?: Record<string, unknown>;
  result_summary?: Record<string, unknown> | null;
  error_message?: string | null;
  created_at?: string;
  started_at?: string | null;
  completed_at?: string | null;
}

export interface AskAgentEvent {
  id?: string;
  job_id: string;
  seq: number;
  event_type:
    | "plan"
    | "tool_start"
    | "tool_result"
    | "evidence"
    | "warning"
    | "budget"
    | "completed"
    | "failed"
    | "cancelled";
  payload_json: Record<string, unknown>;
  created_at?: string;
}

export interface EvidenceObservation {
  id?: string;
  field_name: string;
  field_value?: string | null;
  source_url?: string | null;
  source_type?: string | null;
  provider_name?: string | null;
  excerpt?: string | null;
  record_period?: string | null;
  verification_status?: string | null;
  confidence_reason?: string | null;
  limitations?: string | null;
  is_conflicting?: boolean;
  freshness?: "recent" | "stale" | "conflicting" | "unknown";
  retrieved_at?: string | null;
}

export interface ContactObservation {
  id?: string;
  contact_type: string;
  normalized_value: string;
  label?: string;
  syntax_valid?: boolean;
  mx_checked?: boolean | null;
  domain_matches_website?: boolean | null;
  is_published_official?: boolean;
  source_url?: string | null;
  opt_out_status?: string;
  retrieved_at?: string | null;
  notes?: string | null;
}

export interface RegistryCheck {
  id?: string;
  registry_type: string;
  jurisdiction?: string;
  identifier_masked?: string | null;
  status: string;
  source_url?: string | null;
  limitations?: string | null;
  checked_at?: string | null;
}

export interface LeadScore {
  identity_score: number;
  product_relevance_score: number;
  contact_availability_score: number;
  activity_score: number;
  freshness_score: number;
  overall_score: number;
  explanation?: string | null;
  country_score?: number;
  trade_lane_score?: number;
  match_reasons?: string[];
  match_warnings?: string[];
}

export interface DiscoveredCompany {
  id: string;
  legal_name: string;
  trading_name?: string | null;
  website?: string | null;
  city?: string | null;
  state_region?: string | null;
  country_code?: string | null;
  company_type?: string;
  buyer_activity_status?: "active" | "potential" | "unknown" | string;
  categories_json?: string[];
  hs_codes_json?: string[];
  moq_summary?: string | null;
  price_summary?: string | null;
  verification_state?: string;
  approval_status?: string;
  has_direct_public_contact?: boolean;
  contacts?: ContactObservation[];
  registry_checks?: RegistryCheck[];
  evidence?: EvidenceObservation[];
  lead_score?: LeadScore | null;
}

export interface SearchResultItem {
  title: string;
  url: string;
  snippet?: string;
  source_provider?: string;
  retrieved_at?: string;
}

export interface FetchResultItem {
  url: string;
  ok?: boolean;
  status?: number | null;
  http_status?: number | null;
  format?: string;
  content?: string | null;
  title?: string | null;
  links?: string[];
  images?: string[];
  metadata?: Record<string, unknown>;
  error?: string | null;
  retrieved_at?: string;
}

export interface BuyingRequirement {
  id: string; title: string; buyer?: string | null; commodity: string; specifications?: string | null;
  quantity?: number | null; unit?: string | null; buyer_country?: string | null; destination_country?: string | null;
  published_at?: string | null; closing_date?: string | null; status: "active" | "expired" | "unknown";
  original_page_checked: boolean; reference?: string | null; source_url: string; checked_at: string;
  contacts: Array<{ type: string; value: string; source_url: string }>;
  evidence: { title: string; commodity: string; reference?: string | null };
}

export interface PublicPriceRow {
  supplier: string;
  commodity: string;
  product: string;
  price: string;
  currency: string;
  unit: string;
  unit_price: number | null;
  moq: string;
  basis: string;
  source_url: string;
  checked_at: string;
  unusual: boolean;
}

export interface AskJobResults {
  job: AskJob;
  fetch_parent_job_id?: string | null;
  agent_template?: string | null;
  reasoning_effort?: AskReasoningEffort | null;
  sub_questions?: string[];
  citation_audit?: CitationAuditSummary | null;
  mcp_executions?: McpExecutionRecord[];
  contract_tracker?: ContractTrackerResult | null;
  support_escalation?: SupportEscalationResult | null;
  document_citations?: AskCitation[];
  answer_markdown?: string | null;
  public_price_rows?: PublicPriceRow[];
  report_markdown?: string | null;
  coverage?: string | null;
  limitations?: string[];
  search_results?: SearchResultItem[];
  fetch_results?: FetchResultItem[];
  citations?: AskCitation[];
  discovered_companies?: DiscoveredCompany[];
  buying_requirements?: BuyingRequirement[];
  evidence_observations?: EvidenceObservation[];
  evidences?: EvidenceObservation[];
}

export interface BrowserSession {
  id: string;
  status: "starting" | "active" | "paused" | "stopped" | "expired" | "failed";
  start_url: string;
  current_url?: string | null;
  timeout_minutes: number;
  screenshot_url?: string | null;
  extracted_text?: string | null;
  expires_at?: string | null;
  created_at?: string;
}

export interface BrowserProfileMeta {
  id: string;
  name: string;
  domain_scope: string;
  consent_confirmed: boolean;
  status: string;
  expires_at?: string | null;
  created_at?: string;
}

export interface VaultSecretMeta {
  id: string;
  name: string;
  domain_scope?: string | null;
  secret_type?: string;
  masked_hint?: string | null;
  created_at?: string;
}

export interface MonitorRule {
  id: string;
  name: string;
  target_type: "url" | "topic" | "rfq_watch";
  target_value: string;
  condition_prompt: string;
  cadence_minutes: number;
  status: "active" | "paused" | "expired" | "deleted";
  notify_in_app: boolean;
  last_run_at?: string | null;
  next_run_at?: string | null;
  expires_at?: string | null;
  created_at?: string;
}

export interface MonitorRun {
  id: string;
  rule_id: string;
  status: "unchanged" | "changed" | "failed";
  diff_summary?: string | null;
  snapshot_excerpt?: string | null;
  notification_created?: boolean;
  ran_at: string;
}

export interface DatasetRow {
  id: string;
  dataset_id: string;
  row_data_json: Record<string, unknown>;
  cell_provenance_json?: Record<
    string,
    { source_url?: string; retrieved_at?: string; status?: string; reason?: string }
  >;
  approval_status: "private" | "pending_review" | "approved_for_marketplace" | "rejected";
  created_at?: string;
}

export interface DatasetDefinition {
  id: string;
  name: string;
  prompt: string;
  schema_json: Array<{ name: string; type?: string; description?: string }>;
  filters_json?: Record<string, unknown>;
  target_count: number;
  status: "draft" | "running" | "partial" | "completed" | "failed";
  rows?: DatasetRow[];
  created_at?: string;
}

export interface ProviderStatusResponse {
  embeddings?: { provider: string; status: string; model?: string | null };
  active_provider?: string;
  ollama_available?: boolean;
  local_only_ready?: boolean;
  ollama?: {
    available: boolean;
    status?: string;
    base_url?: string;
    models?: string[];
    installed_models?: string[];
    active_model?: string | null;
    error?: string | null;
  };
  searxng?: {
    available: boolean;
    configured?: boolean;
    error?: string | null;
  };
  playwright?: {
    available: boolean;
    error?: string | null;
  };
  local_runtime?: {
    ollama?: {
      status?: string;
      available: boolean;
      base_url?: string;
      default_model?: string;
      active_model?: string | null;
      installed_models?: string[];
      error?: string | null;
    };
    tinyfish?: {
      status: "disabled" | "not_configured" | "connected" | string;
      configured?: boolean;
      mode?: string;
      message?: string | null;
    };
  };
  flags?: {
    ASK_OPTIONAL_INTEGRATIONS_ENABLED?: boolean;
    ASK_MCP_CLIENT_ENABLED?: boolean;
    ASK_MCP_SERVER_ENABLED?: boolean;
  };
  providers?: Array<{
    provider_key: string;
    display_name: string;
    provider_kind: string;
    is_enabled: boolean;
    health_status: string;
    notes?: string | null;
  }>;
}

export interface IntegrationCatalogItem {
  id: string;
  slug: string;
  name: string;
  publisher: string;
  semver: string;
  license_spdx: string;
  integration_type: string;
  capabilities_json?: string[];
  config_schema_json?: Record<string, unknown>;
  required_scopes_json?: string[];
  network_allowlist_json?: string[];
  is_builtin?: boolean;
}

export interface IntegrationInstance {
  id: string;
  catalog_id?: string;
  slug?: string;
  display_name: string;
  status: IntegrationStatus;
  is_enabled: boolean;
  active_version?: string | null;
  config_json?: Record<string, unknown>;
  last_health_at?: string | null;
  last_error?: string | null;
  updated_at?: string;
}

export interface IntegrationToolItem {
  id: string;
  namespaced_tool_name: string;
  description?: string | null;
  input_schema?: Record<string, unknown>;
  output_schema?: Record<string, unknown>;
  is_read_only: boolean;
  requires_confirmation: boolean;
  is_enabled: boolean;
}

export type MCPExecutionPolicy = "blocked" | "read_only" | "draft_only" | "crm_write";

export interface MCPDiscoveredTool {
  tool_name: string;
  namespaced_tool_name: string;
  description?: string;
  input_schema: Record<string, unknown>;
  output_schema?: Record<string, unknown> | null;
  server_read_only_hint: boolean;
  is_read_only: false;
  requires_confirmation: true;
  disabled_by_policy: boolean;
  execution_policy: MCPExecutionPolicy;
  is_enabled: boolean;
}

export interface IntegrationUsageItem {
  id: string;
  tool_name: string;
  status: string;
  duration_ms?: number | null;
  tokens_or_units?: number | null;
  created_at: string;
}

export interface GoogleDriveFileItem {
  id: string;
  name: string;
  mime_type: string;
  size_bytes?: number | null;
  modified_time?: string | null;
  web_view_link?: string | null;
}

export interface GmailConnectionStatus {
  connected: boolean;
  has_access_token: boolean;
  has_refresh_token: boolean;
  has_client_credentials: boolean;
  expires_at?: string | null;
  mode: string;
}

export interface ImportedOutreachResult {
  imported_count: number;
  skipped_count: number;
  prospects: Array<{
    id: string;
    company_name: string;
    contact_email?: string | null;
    contact_status: string;
    opt_in_verified: boolean;
  }>;
}

export interface AgentMemoryItem {
  id: string;
  namespace: string;
  memory_key: string;
  content: string;
  updated_at: string;
}
