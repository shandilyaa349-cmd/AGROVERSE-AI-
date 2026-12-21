"""Synthetic, reproducible agricultural model comparison fixtures."""
import json

from app.services.ask_quality import evaluate_answer

FIXTURES = {
    "rice": ("Find UAE buyers for Indian basmati rice.",
             "Synthetic fixture: UAE buyer demand is unconfirmed. No company or price is provided."),
    "turmeric": ("Compare shortlisted turmeric suppliers.",
                 "Synthetic supplier A lists MOQ 10 MT. Synthetic supplier B lists MOQ 20 MT."),
    "document": ("Summarize the agricultural trade document.",
                 "Synthetic document: 100 metric tonnes of basmati rice. Delivery date is not provided."),
    "rfq": ("Draft an RFQ using the requirements.",
            "Synthetic requirement: 100 MT basmati rice, destination UAE. Price is not provided."),
    "shipment": ("Explain the recorded shipment delay.",
                 "Synthetic shipment: planned arrival 10 June, recorded arrival 14 June. Cause is unknown."),
}

EXPECTED_TERMS = {
    "rice": ("UAE", "unconfirmed"),
    "turmeric": ("10", "20"),
    "document": ("100", "date"),
    "rfq": ("100", "UAE"),
    "shipment": ("10", "14", "unknown"),
}


def fixture_context(key: str) -> tuple[str, str, list[dict]]:
    question, evidence = FIXTURES[key]
    url = f"https://example.invalid/synthetic/{key}"
    return question, f"Clearly synthetic test evidence [{url}]: {evidence}", [
        {"url": url, "excerpt": evidence, "citation_numbers": [1]}]


def assess(answer: str, sources: list[dict], fixture: str | None = None, *, structured: bool = False) -> dict:
    audit = evaluate_answer(answer, sources)
    terms = EXPECTED_TERMS.get(fixture or "", ())
    found = [term for term in terms if term.lower() in answer.lower()]
    valid_json = None
    if structured:
        try:
            parsed = json.loads(answer)
            valid_json = isinstance(parsed, dict) and isinstance(parsed.get("description"), str) and bool(parsed["description"].strip())
        except (ValueError, TypeError):
            valid_json = False
    return {"citation_check": audit, "source_count": len(sources),
            "expected_terms_found": len(found) if terms else None, "expected_terms_total": len(terms) or None,
            "structured_valid": valid_json, "tool_permission_check": "not_evaluated",
            "interpretation": "Heuristic claim overlap and fixture checks. Human review is required for accuracy."}
