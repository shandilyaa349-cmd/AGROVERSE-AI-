/**
 * Typed Next.js API client for the Autonomous Company Intelligence Engine
 * (`/api/v1/company-intelligence/*`).
 */

import { apiFetch, buildQueryString } from "./api";

export type VerificationState = "verified" | "estimated" | "unverified" | "unavailable";

export interface EvidenceRef {
  source_id: string;
  source_name: string;
  url: string;
  retrieved_at: string;
  license_note: string;
  snippet: string;
  state: VerificationState;
}

export interface ProviderStatus {
  provider_id: string;
  name: string;
  status: "available" | "preview" | "unavailable" | "degraded";
  configured: boolean;
  keyless: boolean;
  license_note: string;
  official_docs_url: string;
  reason: string;
  capabilities: Record<string, boolean>;
  checked_at: string;
}

export interface PublicApiCatalogItem {
  id: string;
  name: string;
  base_url: string;
  auth: string;
  domain: string;
  license: string;
  adapter_present: boolean;
  runtime_status: string;
}

export interface CompanyCandidate {
  name: string;
  country?: string | null;
  jurisdiction?: string | null;
  registration_number?: string | null;
  lei?: string | null;
  cik?: string | null;
  iec?: string | null;
  gstin?: string | null;
  apeda_rcmc?: string | null;
  website?: string | null;
  address?: string | null;
  entity_status?: string | null;
  role_hint?: string | null;
  source_type?: "internal" | "external";
  verification_state?: VerificationState;
  confidence_score?: number;
  public_emails?: string[];
  public_phones?: string[];
  commodities?: string[];
  identifiers?: Record<string, string>;
  evidence?: EvidenceRef[];
}

export interface LeadScoreResult {
  company_name: string;
  score: number;
  tier: "high" | "medium" | "low";
  verification_state: VerificationState;
  factors: Array<{ factor: string; points: number; max_points: number; note: string }>;
}

export interface ComplianceChecklistResult {
  origin_country: string;
  destination_country: string;
  hs_code: string;
  disclaimer: string;
  items: Array<{ id: string; title: string; authority: string; status: string; note: string }>;
}

export interface ResearchJob {
  job_id: string;
  org_id: string;
  user_id: string;
  query: string;
  country: string | null;
  commodities: string[];
  status: "queued" | "running" | "completed" | "failed";
  created_at: string;
  updated_at: string;
  candidates: CompanyCandidate[];
  lead_scores: LeadScoreResult[];
  ai_summary: Record<string, unknown>;
  error: string | null;
}

export async function getCompanyIntelProviders(): Promise<{
  providers: ProviderStatus[];
  discovered_public_apis: PublicApiCatalogItem[];
}> {
  return apiFetch("/api/v1/company-intelligence/providers/status");
}

export async function discoverCompanies(input: {
  query: string;
  country?: string;
  product?: string;
  industry?: string;
  role_hint?: string;
  limit?: number;
  provider_ids?: string[];
  persist?: boolean;
}) {
  return apiFetch<{
    query: string;
    candidates: CompanyCandidate[];
    matches: Array<Record<string, unknown>>;
    providers: Array<Record<string, unknown>>;
  }>("/api/v1/company-intelligence/discover", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function listStoredCompanies(params: {
  q?: string;
  country?: string;
  product?: string;
  industry?: string;
  role?: string;
  verification_state?: string;
  has_website?: boolean;
  has_email?: boolean;
  has_phone?: boolean;
  min_confidence?: number;
  limit?: number;
  offset?: number;
} = {}) {
  const qs = buildQueryString(params);
  return apiFetch<{ total: number; limit: number; offset: number; items: Array<CompanyCandidate & { id: string; industry?: string | null; updated_at?: string | null }> }>(
    `/api/v1/company-intelligence/companies${qs}`
  );
}

export async function listDemandSignals(product = "", destination_country = "") {
  const qs = buildQueryString({
    ...(product ? { product } : {}),
    ...(destination_country ? { destination_country } : {}),
    limit: 20,
  });
  return apiFetch<{
    count: number;
    signals: Array<{
      id: string;
      source_type: string;
      source_name: string;
      title: string;
      destination_country: string | null;
      deadline: string | null;
      source_url: string;
      verification_state: string;
    }>;
  }>(`/api/v1/company-intelligence/demand${qs}`);
}

export async function refreshDemandSignals() {
  return apiFetch<{ added: number; total_demand_signals: number; ungm_status: string }>(
    "/api/v1/company-intelligence/demand/refresh",
    { method: "POST" }
  );
}

export async function getMacroTradeIndicators(country_code = "IND", indicator = "TM.VAL.FOOD.ZS.UN") {
  const qs = buildQueryString({ country_code, indicator, per_page: 5 });
  return apiFetch<{ status: VerificationState; trade_rows: Array<Record<string, unknown>>; evidence: EvidenceRef[] }>(
    `/api/v1/company-intelligence/trade/macro${qs}`
  );
}

export async function getTradeSummary(hs_code: string, reporter = "IN", partner = "GB", period = "2023") {
  const qs = buildQueryString({ hs_code, reporter, partner, period });
  return apiFetch<{ status: VerificationState; trade_rows: Array<Record<string, unknown>>; evidence: EvidenceRef[]; message: string }>(
    `/api/v1/company-intelligence/trade/summary${qs}`
  );
}

export async function verifyCompany(input: {
  name?: string;
  identifier?: string;
  identifier_type?: string;
  country?: string;
}) {
  return apiFetch<{
    overall_status: VerificationState;
    candidates: CompanyCandidate[];
    evidence: EvidenceRef[];
    providers: Array<Record<string, unknown>>;
  }>("/api/v1/company-intelligence/verify", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function matchCompanyEntities(candidates: CompanyCandidate[]) {
  return apiFetch<{
    input_count: number;
    deduplicated_count: number;
    entities: CompanyCandidate[];
    matches: Array<Record<string, unknown>>;
  }>("/api/v1/company-intelligence/entities/match", {
    method: "POST",
    body: JSON.stringify({ candidates }),
  });
}

export async function scoreCompanyLead(
  candidate: CompanyCandidate,
  target_commodities: string[] = [],
  target_countries: string[] = []
): Promise<LeadScoreResult> {
  return apiFetch<LeadScoreResult>("/api/v1/company-intelligence/score", {
    method: "POST",
    body: JSON.stringify({ candidate, target_commodities, target_countries }),
  });
}

export async function getComplianceChecklist(
  origin: string,
  destination: string,
  hs_code = ""
): Promise<ComplianceChecklistResult> {
  const qs = buildQueryString({ origin, destination, hs_code });
  return apiFetch<ComplianceChecklistResult>(`/api/v1/company-intelligence/compliance/checklist${qs}`);
}

export async function createResearchJob(input: {
  query: string;
  country?: string;
  commodities?: string[];
  use_ollama_summary?: boolean;
}): Promise<ResearchJob> {
  return apiFetch<ResearchJob>("/api/v1/company-intelligence/research/jobs", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function getResearchJob(jobId: string): Promise<ResearchJob> {
  return apiFetch<ResearchJob>(`/api/v1/company-intelligence/research/jobs/${encodeURIComponent(jobId)}`);
}

export async function validateContactEmail(email: string, check_dns = true) {
  return apiFetch<{
    email: string;
    syntax_valid: boolean;
    domain: string | null;
    mx_records: string[];
    status: string;
    deliverability_confirmed: boolean;
    note: string;
  }>("/api/v1/company-intelligence/contacts/validate-email", {
    method: "POST",
    body: JSON.stringify({ email, check_dns }),
  });
}

export async function runAutonomousAgents(input: {
  query: string;
  country?: string;
  product?: string;
  hs_code?: string;
  limit?: number;
  enrich_websites?: boolean;
  check_email_mx?: boolean;
  use_ollama?: boolean;
}) {
  return apiFetch<{
    query: string;
    records: Array<{
      company: CompanyCandidate;
      verification: { classification: string; dimensions: Record<string, string>; note: string };
      lead_score: LeadScoreResult;
    }>;
    agent_trace: Array<{ agent: string; status: string; [key: string]: unknown }>;
    trade_context: Record<string, unknown>;
    ai_summary: Record<string, unknown>;
  }>("/api/v1/company-intelligence/agents/run", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function saveCompanyToCrm(companyId: string) {
  return apiFetch<{
    prospect_id: string;
    company_name: string;
    stage: string;
    lifecycle_stage: string;
    opt_in_verified: boolean;
    note: string;
  }>(`/api/v1/company-intelligence/companies/${encodeURIComponent(companyId)}/save-to-crm`, {
    method: "POST",
  });
}

export function getCompaniesExportUrl(format: "csv" | "xlsx", params: Record<string, string> = {}) {
  const qs = buildQueryString({ ...params, format });
  return `/api/v1/company-intelligence/companies/export${qs}`;
}

export async function getIntelStatsOverview() {
  return apiFetch<{
    total_companies: number;
    verified_legal: number;
    with_website: number;
    with_emails: number;
    total_evidence: number;
    by_country: Record<string, number>;
    by_role: Record<string, number>;
    by_verification_state: Record<string, number>;
  }>("/api/v1/company-intelligence/stats/overview");
}

export async function matchSupplyToBuyers(input: {
  product: string;
  hs_code?: string;
  destination_country?: string;
  quantity_mt?: number;
  quality_grade?: string;
  limit?: number;
}) {
  return apiFetch<{
    product: string;
    count: number;
    matches: Array<{
      company_id: string;
      company_name: string;
      country: string | null;
      match_score: number;
      tier: string;
      verification_state: string;
      disclaimer: string;
      reasons: Array<{ factor: string; points: number; max: number; note: string }>;
    }>;
  }>("/api/v1/company-intelligence/match-supply-demand", {
    method: "POST",
    body: JSON.stringify(input),
  });
}
