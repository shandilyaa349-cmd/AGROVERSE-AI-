import type { SavedLeadOut } from "./types";

export function resolveLeadHref(lead: SavedLeadOut): string {
  if (lead.target_url) return lead.target_url;
  switch (lead.target_type) {
    case "product":
      return `/products/${lead.target_id}`;
    case "company":
      return `/companies/${lead.target_id}`;
    case "rfq":
      return `/rfqs/${lead.target_id}`;
    case "observation":
      return "/trade-intelligence";
    default:
      return "/shortlist";
  }
}

export function inferCompanyRoleFromLead(lead: SavedLeadOut): "buyer" | "supplier" | null {
  if (lead.company_type === "buyer") return "buyer";
  if (lead.company_type === "supplier") return "supplier";
  const hay = [
    lead.target_subtitle || "",
    lead.notes || "",
    ...(lead.tags || []),
  ]
    .join(" ")
    .toLowerCase();
  if (hay.includes("buyer") || hay.includes("importer")) return "buyer";
  if (hay.includes("supplier") || hay.includes("exporter")) return "supplier";
  return null;
}
