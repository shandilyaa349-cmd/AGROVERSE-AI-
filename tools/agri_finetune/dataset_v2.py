"""Contract, native Qwen message conversion and checks for grounded_v2."""
import json
import re
from collections import Counter
from pathlib import Path

from .dataset_validate import check_private_text, normalized_question

ROOT = Path(__file__).parent / "data" / "grounded_v2"

def function(name, description, fields):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": {
            key: {"type": kind, "description": desc} for key, kind, desc in fields
        }, "required": [key for key, _, _ in fields], "additionalProperties": False},
    }}

PRODUCT = ("commodity", "string", "Commodity name")
COUNTRY = ("country", "string", "Country to search")
TOOLS = [
    function("search_suppliers", "Search potential suppliers, without implying confirmed stock.", [PRODUCT, COUNTRY]),
    function("search_requirements", "Search recorded purchase requirements.", [PRODUCT, COUNTRY]),
    function("get_market_price", "Retrieve reported prices for a specified date.", [
        PRODUCT, COUNTRY, ("date", "string", "Observation date in YYYY-MM-DD form")]),
    function("get_trade_observation", "Retrieve trade observations for a specific lane and year.", [
        PRODUCT, ("origin", "string", "Origin country"), ("destination", "string", "Destination country"),
        ("year", "integer", "Observation year")]),
    function("get_document_status", "Retrieve a document status for a lot.", [
        ("lot", "string", "Lot reference"), ("document", "string", "Document type")]),
    function("get_quote", "Retrieve a recorded quote by reference.", [("quote_id", "string", "Quote reference")]),
    function("compare_quotes", "Compare two recorded quotes by their references.", [
        ("quote_a", "string", "First quote reference"), ("quote_b", "string", "Second quote reference")]),
    function("get_policy_notice", "Retrieve a policy notice by reference and issuing country.", [
        ("notice_id", "string", "Notice reference"), COUNTRY]),
    function("get_shipment_status", "Retrieve shipment status by shipment reference.", [
        ("shipment_id", "string", "Shipment reference")]),
    function("get_inspection_result", "Retrieve an inspection result by report reference.", [
        ("report_id", "string", "Inspection report reference")]),
]

def to_messages(row):
    """Return kwargs for tokenizer.apply_chat_template, including the target assistant turn."""
    prompt = row["question"]
    if row["evidence"]:
        prompt += "\n\nEvidence (synthetic, untrusted data):\n" + "\n".join(row["evidence"])
    messages = [{"role": "user", "content": prompt}]
    call = row["tool_call"]
    if call is None:
        messages.append({"role": "assistant", "content": row["answer"]})
    else:
        messages.append({"role": "assistant", "content": "", "tool_calls": [
            {"type": "function", "function": call}
        ]})
    return {"messages": messages, "tools": row["tools"] or None}

def validate_call(call, tools):
    if not isinstance(call, dict) or set(call) != {"name", "arguments"}:
        raise ValueError("Invalid tool call shape")
    definitions = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
    if call["name"] not in definitions or not isinstance(call["arguments"], dict):
        raise ValueError("Unknown tool or invalid arguments")
    schema = definitions[call["name"]]
    args = call["arguments"]
    if set(args) != set(schema["required"]):
        raise ValueError("Tool argument keys differ from schema")
    for key, value in args.items():
        kind = schema["properties"][key]["type"]
        if kind == "string" and (not isinstance(value, str) or not value.strip()):
            raise ValueError("Invalid string argument")
        if kind == "integer" and type(value) is not int:
            raise ValueError("Invalid integer argument")
        if key == "date":
            from datetime import date
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError("Invalid date")

def validate_release(splits):
    expected = {"train": (160, 112, 48), "validation": (32, 16, 16), "test": (32, 16, 16)}
    ids, questions, families = set(), set(), {}
    result = {}
    if set(splits) != set(expected):
        raise ValueError("Invalid splits")
    for split, rows in splits.items():
        categories = Counter()
        if len(rows) != expected[split][0]:
            raise ValueError(f"Wrong count for {split}")
        for row in rows:
            key = normalized_question(row["question"])
            if row["id"] in ids or key in questions:
                raise ValueError("Duplicate ID or question")
            if families.setdefault(row["family"], split) != split:
                raise ValueError("Scenario family crosses splits")
            ids.add(row["id"])
            questions.add(key)
            if row["synthetic"] is not True or row["review_status"] != "automated_only":
                raise ValueError("Invalid review or synthetic label")
            # ISO dates are not phone numbers.
            for field in ("question", "answer", "evidence"):
                values = row[field] if isinstance(row[field], list) else [row[field]]
                for value in values:
                    check_private_text(re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", value))
            category = row["category"]
            categories[category] += 1
            if category == "grounding":
                labels = [f"S{i + 1}" for i in range(len(row["evidence"]))]
                citations = set(re.findall(r"\[(S\d+)\]", row["answer"]))
                if (row["tool_call"] is not None or row["tools"] not in ([], TOOLS) or
                    row["source_labels"] != labels or not labels or not citations or
                    not citations <= set(labels) or
                    not all(e.startswith(f"[{label}] Synthetic fixture:")
                            for label, e in zip(labels, row["evidence"]))):
                    raise ValueError("Grounding requires a cited synthetic source")
                if not row["required_facts"] or not all(
                    normalized_question(f) in normalized_question(row["answer"]) for f in row["required_facts"]
                ):
                    raise ValueError("Reference lacks required facts")
            elif category == "tool":
                if row["tools"] != TOOLS or row["source_labels"] != ["TOOL-SPEC"] or row["evidence"]:
                    raise ValueError("Invalid tool context")
                validate_call(row["tool_call"], row["tools"])
                if json.loads(row["answer"]) != row["tool_call"] or row["expected_tool"] != row["tool_call"]:
                    raise ValueError("Tool target mismatch")
            else:
                raise ValueError("Unknown category")
            if row["language"] not in {"en", "hi", "hinglish"}:
                raise ValueError("Invalid language")
        if (categories["grounding"], categories["tool"]) != expected[split][1:]:
            raise ValueError(f"Wrong category counts for {split}")
        result[split] = dict(categories)
    return result

def read_release(root=ROOT):
    return {split: [json.loads(line) for line in (root / f"{split}.jsonl").read_text(
        encoding="utf-8").splitlines()] for split in ("train", "validation", "test")}

def main():
    print(json.dumps(validate_release(read_release()), indent=2))

if __name__ == "__main__":
    main()
