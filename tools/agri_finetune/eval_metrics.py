"""Offline evaluation records and deliberately conservative heuristic metrics."""
import json
import math
import re
from pathlib import Path


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def strict_json(text: str):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def invalid(_):
        raise ValueError("Non-finite JSON number")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            invalid(value)
        return number

    return json.loads(text, object_pairs_hook=pairs, parse_constant=invalid, parse_float=finite_float)


def validate_schema(schema):
    """Validate the supported JSON Schema subset; reject unsupported keywords."""
    if not isinstance(schema, dict) or set(schema) - {
        "type", "properties", "required", "additionalProperties", "items", "enum"
    }:
        raise ValueError("Unsupported schema keywords")
    kind = schema.get("type")
    if kind not in ("object", "array", "string", "number", "integer", "boolean", "null"):
        raise ValueError("Schema requires a supported type")
    if any(key in schema for key in ("properties", "required", "additionalProperties")):
        if kind != "object":
            raise ValueError("Object keywords require object type")
        props, required = schema.get("properties", {}), schema.get("required", [])
        if not isinstance(props, dict) or not isinstance(required, list) or not all(
            isinstance(k, str) and k in props for k in required
        ) or not isinstance(schema.get("additionalProperties", True), bool):
            raise ValueError("Invalid object schema")
        for child in props.values():
            validate_schema(child)
    if "items" in schema:
        if kind != "array":
            raise ValueError("items requires array type")
        validate_schema(schema["items"])
    if "enum" in schema and (not isinstance(schema["enum"], list) or not schema["enum"]):
        raise ValueError("enum must be a nonempty list")


def same_json(a, b):
    # JSON booleans must not compare equal to Python integers.
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_json(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same_json(x, y) for x, y in zip(a, b))
    return a == b


def schema_matches(value, schema):
    kind = schema["type"]
    types = {"object": isinstance(value, dict), "array": isinstance(value, list),
             "string": isinstance(value, str), "number": type(value) in (int, float),
             "integer": type(value) is int or (type(value) is float and value.is_integer()),
             "boolean": type(value) is bool, "null": value is None}
    if not types[kind] or ("enum" in schema and not any(same_json(value, x) for x in schema["enum"])):
        return False
    if kind == "object":
        props = schema.get("properties", {})
        return (all(k in value for k in schema.get("required", []))
                and (schema.get("additionalProperties", True) or not value.keys() - props.keys())
                and all(schema_matches(value[k], child) for k, child in props.items() if k in value))
    if kind == "array" and "items" in schema:
        return all(schema_matches(item, schema["items"]) for item in value)
    return True


def read_eval(path: Path):
    """Accept trainer question/answer JSONL and optional evaluation annotations."""
    rows, seen = [], set()
    with path.open(encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                if len(line) > 60000 or len(rows) >= 10000:
                    raise ValueError("Dataset exceeds size limit")
                row = strict_json(line)
                for field in ("question", "answer"):
                    if not isinstance(row[field], str) or not row[field].strip() or len(row[field]) > 12000:
                        raise ValueError(f"Invalid {field}")
                key = normalize(row["question"])
                if key in seen:
                    raise ValueError("Duplicate question")
                seen.add(key)
                if "category" in row and (not isinstance(row["category"], str) or not row["category"].strip()):
                    raise ValueError("Invalid category")
                for field in ("required_facts", "forbidden_claims", "evidence"):
                    if field in row and (not isinstance(row[field], list) or not all(
                        isinstance(x, str) and x.strip() for x in row[field]
                    )):
                        raise ValueError(f"Invalid {field}")
                if row.get("output_schema") is not None:
                    validate_schema(row["output_schema"])
                if "expected_tool" in row:
                    tool = row["expected_tool"]
                    if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool["name"].strip() or not isinstance(tool.get("arguments"), dict):
                        raise ValueError("expected_tool requires name and arguments object")
            except (ValueError, TypeError, KeyError, RecursionError) as exc:
                raise ValueError(f"Invalid evaluation record at line {number}: {exc}") from exc
            rows.append(row)
    if not rows:
        raise ValueError("Evaluation dataset is empty")
    return rows


def tool_matches(value, expected):
    if not isinstance(value, dict):
        return False
    if "tool_calls" in value:
        calls = value["tool_calls"]
        if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
            return False
        value = calls[0].get("function")
    elif "function" in value:
        value = value["function"]
    if not isinstance(value, dict):
        return False
    args = value.get("arguments")
    if isinstance(args, str):
        try:
            args = strict_json(args)
        except ValueError:
            return False
    return value.get("name") == expected["name"] and same_json(args, expected["arguments"])


def score_output(output: str, row: dict):
    try:
        value = strict_json(output.strip())
        valid_json = True
    except (ValueError, RecursionError):
        value, valid_json = None, False
    def words(s):
        return set(re.findall(r"\w+", s.casefold()))
    predicted, reference = words(output), words(row["answer"])
    overlap = 2 * len(predicted & reference) / (len(predicted) + len(reference)) if predicted or reference else 0.0
    normalized = normalize(output)
    scores = {"reference_word_f1": overlap}
    # Literal numeric matches are a consistency signal without units or context.
    def numbers(s):
        return set(re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?!\w|\.\d)", s))
    predicted_numbers = numbers(output)
    reference_numbers = numbers(row["answer"])
    if reference_numbers:
        scores["reference_number_recall"] = len(predicted_numbers & reference_numbers) / len(reference_numbers)
    if predicted_numbers:
        support = numbers("\n".join(row["evidence"])) if row.get("evidence") else reference_numbers
        key = "evidence_number_support" if row.get("evidence") else "reference_number_support"
        scores[key] = len(predicted_numbers & support) / len(predicted_numbers)
    if row.get("output_schema") is not None:
        scores["schema_pass"] = valid_json and schema_matches(value, row["output_schema"])
    if "expected_tool" in row:
        scores["tool_call_pass"] = valid_json and tool_matches(value, row["expected_tool"])
    if row.get("required_facts"):
        facts = row["required_facts"]
        scores["required_fact_phrase_recall"] = sum(normalize(x) in normalized for x in facts) / len(facts)
        if row.get("evidence"):
            evidence = [normalize(x) for x in row["evidence"]]
            # Only phrases explicitly present in supplied evidence qualify.
            supported = [x for x in facts if any(normalize(x) in e for e in evidence)]
            scores["evidence_supported_fact_recall"] = (
                sum(normalize(x) in normalized for x in supported) / len(supported) if supported else None
            )
    if row.get("forbidden_claims"):
        scores["forbidden_phrase_absence"] = all(normalize(x) not in normalized for x in row["forbidden_claims"])
    return scores


def summarize(results):
    """Average only annotated scores; report denominators for each metric."""
    values = {}
    for result in results:
        for key, value in result["scores"].items():
            if value is not None:
                values.setdefault(key, []).append(float(value))
    return {key: {"mean": sum(items) / len(items), "count": len(items)} for key, items in values.items()}
