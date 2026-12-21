import { COMMON_COUNTRIES } from "@/lib/constants";

const KEY = "agroverse:ask-rfq-draft";
const commodities: [RegExp, string, string][] = [
  [/\bwheat\b/i, "grains", "1001"], [/\brice\b/i, "rice", "1006"],
  [/\bmaize\b|\bcorn\b/i, "grains", "1005"], [/\bturmeric\b/i, "spices", "0910"],
  [/\bcoffee\b/i, "other_agricultural_produce", "0901"], [/\bginger\b/i, "spices", "0910"],
  [/\bsoybeans?\b/i, "oilseeds", "1201"], [/\bcashews?\b/i, "nuts", "0801"],
];

export function saveAskRfqQuestion(question: string) {
  try { sessionStorage.setItem(KEY, question); return true; } catch { return false; }
}

export function saveWorkspaceRfqFields(fields: Record<string, unknown>) {
  try { sessionStorage.setItem(KEY, JSON.stringify({ workspace_fields: fields })); return true; } catch { return false; }
}

export function readAskRfqFields() {
  let question = "";
  try {
    question = sessionStorage.getItem(KEY) || "";
    sessionStorage.removeItem(KEY);
  } catch { return {}; }
  if (!question) return {};
  if (question.startsWith("{")) {
    try {
      const fields = JSON.parse(question).workspace_fields as Record<string, unknown> | undefined;
      if (fields) {
        const commodity = String(fields.commodity || "");
        const match = commodities.find(([pattern]) => pattern.test(commodity));
        const qty = String(fields.quantity || "").match(/^(\d+(?:\.\d+)?)\s*(kg|kilograms?|mt|metric\s+ton(?:ne)?s?|tonnes?)?$/i);
        const country = (value: unknown) => COMMON_COUNTRIES.find(c => c.code.toLowerCase() === String(value).toLowerCase()
          || c.name.toLowerCase() === String(value).toLowerCase())?.code || "";
        return { title: commodity ? "Bulk " + commodity + " requirement" : "", category_slug: match?.[1] || "",
          hs_code: match?.[2] || "", quantity: qty?.[1] || "", unit: qty?.[2] && /kg|kilogram/i.test(qty[2]) ? "kg" : "mt",
          origin_country_preference: country(fields.origin), destination_country: country(fields.destination),
          description: String(fields.specifications || fields.description || "") };
      }
    } catch { /* Fall back to the existing text parser. */ }
  }
  const match = commodities.find(([pattern]) => pattern.test(question));
  const qty = question.match(/\b(\d+(?:\.\d+)?)\s*(metric\s+ton(?:ne)?s?|tonnes?|mt|kg|kilograms?)\b/i);
  const destination = COMMON_COUNTRIES.find(c => new RegExp("\\b(?:to|in|for delivery to)\\s+" + c.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b", "i").test(question));
  const origin = COMMON_COUNTRIES.find(c => new RegExp("\\bfrom\\s+" + c.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b", "i").test(question));
  return {
    title: match ? "Bulk " + question.match(match[0])?.[0] + " requirement" : "",
    category_slug: match?.[1] || "", hs_code: question.match(/\bHS(?:\s+code)?\s*[:#-]?\s*(\d{4,10})\b/i)?.[1] || match?.[2] || "",
    quantity: qty?.[1] || "", unit: qty ? (/kg|kilogram/i.test(qty[2]) ? "kg" : "mt") : "mt",
    destination_country: destination?.code || "", origin_country_preference: origin?.code || "",
  };
}
