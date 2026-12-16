import { apiFetch } from "@/lib/api";
import { COMMON_COUNTRIES } from "@/lib/constants";

export interface OrganizationWorkspace {
  business_name: string;
  country: string;
  commodities: string[];
  markets: string[];
  verification_status: string;
  moderation_status: string;
  completion_fields: Record<string, boolean>;
  can_edit: boolean;
  focus: "buyer" | "supplier" | null;
  verification_documents: { type: string; label: string; status: string }[];
  draft: OnboardingDraft | null;
  completed_at: string | null;
}

export interface OnboardingDraft {
  step: number;
  focus: "buyer" | "supplier" | null;
  business_name: string;
  country: string;
  commodities: string[];
  markets: string[];
}

export function countryCode(value: string): string {
  const match = COMMON_COUNTRIES.find(c => c.code === value.toUpperCase() || c.name.toLowerCase() === value.toLowerCase());
  return match?.code ?? "";
}

export const accountApi = {
  organization: () => apiFetch<OrganizationWorkspace>("/account-workspace/organization"),
  saveDraft: (draft: OnboardingDraft, complete = false) => apiFetch<OrganizationWorkspace>(
    `/account-workspace/onboarding?complete=${complete}`, { method: "PUT", body: JSON.stringify(draft) }),
  editOrganization: (data: Pick<OnboardingDraft, "business_name" | "country" | "commodities" | "markets">) =>
    apiFetch<OrganizationWorkspace>("/account-workspace/organization", { method: "PATCH", body: JSON.stringify(data) }),
  editProfile: (full_name: string) => apiFetch("/account-workspace/profile", { method: "PATCH", body: JSON.stringify({ full_name }) }),
};
