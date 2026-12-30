/**
 * Typed Expo mobile API client for `/api/v1/company-intelligence/*`.
 */

import { request } from "./http";

export type VerificationState = "verified" | "estimated" | "unverified" | "unavailable";

export interface IntelCompanyCandidate {
  name: string;
  country?: string | null;
  lei?: string | null;
  cik?: string | null;
  iec?: string | null;
  gstin?: string | null;
  apeda_rcmc?: string | null;
  website?: string | null;
  verification_state?: VerificationState;
  confidence_score?: number;
  public_emails?: string[];
  commodities?: string[];
}

export function getIntelProviders(token: string) {
  return request<{ providers: Array<Record<string, unknown>>; discovered_public_apis: Array<Record<string, unknown>> }>(
    "/api/v1/company-intelligence/providers/status",
    { token }
  );
}

export function discoverIntelCompanies(
  token: string,
  body: { query: string; country?: string; limit?: number }
) {
  return request<{ query: string; candidates: IntelCompanyCandidate[]; providers: Array<Record<string, unknown>> }>(
    "/api/v1/company-intelligence/discover",
    { method: "POST", token, body }
  );
}

export function verifyIntelCompany(
  token: string,
  body: { name?: string; identifier?: string; identifier_type?: string; country?: string }
) {
  return request<{ overall_status: VerificationState; candidates: IntelCompanyCandidate[]; evidence: Array<Record<string, unknown>> }>(
    "/api/v1/company-intelligence/verify",
    { method: "POST", token, body }
  );
}

export function getComplianceChecklist(token: string, origin: string, destination: string, hsCode = "") {
  const params = new URLSearchParams({ origin, destination, hs_code: hsCode });
  return request<{ origin_country: string; destination_country: string; hs_code: string; disclaimer: string; items: Array<Record<string, string>> }>(
    `/api/v1/company-intelligence/compliance/checklist?${params.toString()}`,
    { token }
  );
}

export function createIntelResearchJob(
  token: string,
  body: { query: string; country?: string; commodities?: string[]; use_ollama_summary?: boolean }
) {
  return request<Record<string, unknown>>("/api/v1/company-intelligence/research/jobs", {
    method: "POST",
    token,
    body,
  });
}

export function listStoredIntelCompanies(
  token: string,
  params: { q?: string; country?: string; product?: string; industry?: string; role?: string; limit?: number } = {}
) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && String(v).trim()) qs.set(k, String(v).trim());
  });
  return request<{ total: number; items: Array<IntelCompanyCandidate & { id: string; evidence?: Array<{ source_name: string; url: string }> }> }>(
    `/api/v1/company-intelligence/companies?${qs.toString()}`,
    { token }
  );
}
