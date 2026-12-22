"""Pure native-tool routing and validation. No provider calls or tool execution.

The argument names follow the grounded_v2 native tool contracts. Output contracts
describe the evidence envelope expected from a future tool adapter. Callers must
supply their authorized tool allowlist before presenting or accepting proposals.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Collection
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError


class NativeRouterError(ValueError):
    """A proposal or result violates the native tool contract."""


def _object(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


def _string() -> dict[str, Any]:
    return {"type": "string", "minLength": 1, "maxLength": 400, "pattern": r"\S"}


def _fields(names: str) -> dict[str, Any]:
    return {name: _string() for name in names.split()}


# Argument order is stable for native tool descriptions.
_SPECS = {
    "search_suppliers": ("Search potential suppliers.", "commodity country"),
    "search_requirements": ("Search recorded purchase requirements.", "commodity country"),
    "get_market_price": ("Retrieve reported prices on an observation date.", "commodity country date"),
    "get_trade_observation": ("Retrieve trade observations for a lane and year.",
                              "commodity origin destination year"),
    "get_document_status": ("Retrieve document status for a lot.", "lot document"),
    "get_quote": ("Retrieve a recorded quote.", "quote_id"),
    "compare_quotes": ("Compare two recorded quotes.", "quote_a quote_b"),
    "get_policy_notice": ("Retrieve a policy notice.", "notice_id country"),
    "get_shipment_status": ("Retrieve shipment status.", "shipment_id"),
    "get_inspection_result": ("Retrieve an inspection result.", "report_id"),
}

# Each record carries source IDs. Numeric values are reported values in the
# accompanying unit or currency, never inferred values.
_RECORD_FIELDS = {
    "search_suppliers": ("name commodity country", {}),
    "search_requirements": ("requirement_id commodity country", {}),
    "get_market_price": ("commodity country date currency unit", {"price": {"type": "number", "minimum": 0}}),
    "get_trade_observation": ("commodity origin destination unit", {
        "year": {"type": "integer", "minimum": 1, "maximum": 9999},
        "quantity": {"type": "number", "minimum": 0},
    }),
    "get_document_status": ("lot document status", {}),
    "get_quote": ("quote_id currency unit", {"price": {"type": "number", "minimum": 0}}),
    "compare_quotes": ("quote_id currency unit", {"price": {"type": "number", "minimum": 0}}),
    "get_policy_notice": ("notice_id country summary", {}),
    "get_shipment_status": ("shipment_id status", {}),
    "get_inspection_result": ("report_id result", {}),
}


def _arguments_schema(name: str) -> dict[str, Any]:
    props = _fields(_SPECS[name][1])
    if "date" in props:
        props["date"]["format"] = "date"
    if "year" in props:
        props["year"] = {"type": "integer", "minimum": 1, "maximum": 9999}
    return _object(props)


def _output_schema(name: str) -> dict[str, Any]:
    fields, extra = _RECORD_FIELDS[name]
    props = _fields(fields)
    props.update(deepcopy(extra))
    if "date" in props:
        props["date"]["format"] = "date"
    props["source_ids"] = {"type": "array", "minItems": 1, "uniqueItems": True, "items": _string()}
    source = _object({"id": _string(), "url": {"type": "string", "format": "uri"}}, ["id"])
    return _object({
        "status": {"enum": ["ok", "not_found", "unavailable", "conflict"]},
        "records": {"type": "array", "items": _object(props)},
        "sources": {"type": "array", "items": source},
    })


def native_tool_definitions(names: Collection[str] | None = None) -> list[dict[str, Any]]:
    """Return fresh native function definitions in stable registry order."""
    selected = set(_SPECS if names is None else names)
    if selected - _SPECS.keys():
        raise NativeRouterError("Unknown tool in allowlist")
    return [
        {"type": "function", "function": {
            "name": name, "description": description, "parameters": _arguments_schema(name),
        }}
        for name, (description, _) in _SPECS.items() if name in selected
    ]


def native_tool_output_schema(name: str) -> dict[str, Any]:
    """Return a fresh JSON Schema for a tool's evidence envelope."""
    _require_tool(name, None)
    return _output_schema(name)


@dataclass(frozen=True)
class NativeRoute:
    """Only a routed decision exposes a tool name."""

    status: str
    tool_name: str | None = None


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


def route_native_task(goal: str, *, allowed_tools: Collection[str] | None = None) -> NativeRoute:
    """Classify the user's goal alone. Ambiguity requires clarification.

    An omitted allowlist means all registered tools are eligible for routing.
    No context, model output, network state or time participates in routing.
    """
    allowed = set(_SPECS if allowed_tools is None else allowed_tools)
    if allowed - _SPECS.keys():
        raise NativeRouterError("Unknown tool in allowlist")
    if not isinstance(goal, str) or not goal.strip() or len(goal) > 2000:
        return NativeRoute("no_match")
    text = " ".join(goal.split())
    # Route only direct retrieval requests. Mentioning a tool's subject in an
    # explanation, hypothetical, or quoted instruction must not trigger a call.
    prefix = r"(?:(?:please|can you|could you|would you)\s+)?(?:please\s+)?"
    if _has(r"^" + prefix + r"(?:send|create|update|delete|approve|draft|write|place|cancel|pay)\b", text):
        return NativeRoute("no_match")
    if _has(r"\b(?:do not|don't|never|without)\s+(?:search|find|get|retrieve|check|fetch|compare|look up)\b", text):
        return NativeRoute("no_match")
    if _has(r"(?:[;.!?]\s*|\band\s+)(?:please\s+)?(?:send|create|update|delete|approve|draft|write|place|cancel|pay)\b", text):
        return NativeRoute("no_match")
    if _has(r"^" + prefix + r"(?:explain|describe|define|summarize|tell|show how|find (?:a |the )?definition|"
            r"search for (?:examples|definitions|tutorials)|find (?:examples|definitions|tutorials))\b", text):
        return NativeRoute("no_match")
    action = r"(?:find|search|list|identify|discover|locate|show|get|retrieve|lookup|look up|check|fetch|compare)\b"
    noun = (r"(?:suppliers?|exporters?|purchase requirements?|buying requirements?|rfqs?|purchase requests?|"
            r"market prices?|reported prices?|price observations?|trade (?:observations?|statistics|data|flows?)|"
            r"import statistics|export statistics|document status|certificate status|documentation status|"
            r"quotes?|policy notices?|policy notifications?|trade notices?|shipment (?:status|tracking)|"
            r"inspection (?:results?|reports?))\b")
    if not _has(r"^" + prefix + r"(?:" + action + "|" + noun + r")", text):
        return NativeRoute("no_match")
    candidates: set[str] = set()
    if _has(r"\bcompar(?:e|ing|ison)\b.*\bquotes?\b|\bquotes?\b.*\bcompar(?:e|ison)\b", text):
        candidates.add("compare_quotes")
    elif _has(r"\b(?:get|find|retrieve|show|lookup|look up|check|fetch)\b.*\bquote\b", text):
        candidates.add("get_quote")
    rules = {
        "search_suppliers": r"\b(?:find|search(?: for)?|list|identify|discover|locate|show)\s+(?:(?!(?:and|from|for|of|with)\b)\w+\s+){0,4}(?:suppliers?|exporters?)\b|^(?:suppliers?|exporters?)\b",
        "search_requirements": r"\b(?:purchase|buying) requirements?\b|\b(?:rfqs?|purchase requests?)\b",
        "get_market_price": r"\b(?:market prices?|reported prices?|price observations?)\b",
        "get_trade_observation": r"\b(?:trade (?:observations?|statistics|data)|trade flows?|import statistics|export statistics)\b",
        "get_document_status": r"\b(?:document|certificate|certification|documentation) (?:status|progress)\b|\bstatus of (?:the )?(?:document|certificate)\b",
        "get_policy_notice": r"\b(?:policy notice|policy notification|trade notice)s?\b",
        "get_shipment_status": r"\bshipment (?:status|tracking)\b|\bstatus of (?:the )?shipment\b",
        "get_inspection_result": r"\binspection (?:results?|reports?)\b",
    }
    for name, pattern in rules.items():
        if _has(pattern, text):
            candidates.add(name)
    if not candidates:
        return NativeRoute("no_match")
    if _has(r"\b(?:and|then)\s+(?:get|retrieve|fetch|check|find|show|search)\b", text):
        return NativeRoute("ambiguous")
    if len(candidates) != 1:
        return NativeRoute("ambiguous")
    name = next(iter(candidates))
    if name not in allowed:
        return NativeRoute("blocked")
    return NativeRoute("routed", name)


def _validate(schema: dict[str, Any], value: Any, label: str) -> None:
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise NativeRouterError(f"Invalid {label}") from exc
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    if not validator.is_valid(value):
        # Do not include untrusted values in error messages.
        raise NativeRouterError(f"Invalid {label}")


def _require_tool(name: str, allowed_tools: Collection[str] | None) -> None:
    if not isinstance(name, str) or name not in _SPECS:
        raise NativeRouterError("Unknown tool")
    if allowed_tools is not None and name not in allowed_tools:
        raise NativeRouterError("Tool is not allowed")


def validate_tool_arguments(name: str, arguments: Any, *,
                            allowed_tools: Collection[str] | None = None) -> dict[str, Any]:
    """Validate without coercion and return an independent copy."""
    _require_tool(name, allowed_tools)
    _validate(_arguments_schema(name), arguments, "tool arguments")
    if "year" in arguments and type(arguments["year"]) is not int:
        raise NativeRouterError("Invalid observation year")
    # Check real calendar dates even if a format checker lacks a date dependency.
    if "date" in arguments:
        try:
            if date.fromisoformat(arguments["date"]).isoformat() != arguments["date"]:
                raise ValueError
        except ValueError as exc:
            raise NativeRouterError("Invalid observation date") from exc
    if name == "compare_quotes" and arguments["quote_a"].strip().casefold() == arguments["quote_b"].strip().casefold():
        raise NativeRouterError("Quote references must differ")
    return deepcopy(arguments)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise NativeRouterError("Duplicate JSON key")
        result[key] = value
    return result


def validate_tool_proposal(proposal: Any, *, route: NativeRoute) -> dict[str, Any]:
    """Accept one native function object or one native tool-call wrapper.

    JSON-encoded arguments are accepted for providers that serialize them.
    The route must already have been selected and authorized by the caller.
    """
    if route.status != "routed" or not route.tool_name:
        raise NativeRouterError("No authorized route")
    if not isinstance(proposal, dict):
        raise NativeRouterError("Invalid tool proposal")
    if "function" in proposal:
        if set(proposal) - {"function", "type", "id"} or proposal.get("type", "function") != "function":
            raise NativeRouterError("Invalid tool call wrapper")
        proposal = proposal["function"]
    if not isinstance(proposal, dict) or set(proposal) != {"name", "arguments"}:
        raise NativeRouterError("Invalid tool proposal")
    if proposal["name"] != route.tool_name:
        raise NativeRouterError("Tool does not match route")
    arguments = proposal["arguments"]
    if isinstance(arguments, str):
        if len(arguments) > 16384:
            raise NativeRouterError("Invalid argument JSON")
        try:
            arguments = json.loads(arguments, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as exc:
            raise NativeRouterError("Invalid argument JSON") from exc
    return {"name": route.tool_name, "arguments": validate_tool_arguments(
        route.tool_name, arguments, allowed_tools=(route.tool_name,))}


def validate_tool_output(name: str, output: Any, *, arguments: dict[str, Any] | None = None,
                         allowed_tools: Collection[str] | None = None) -> dict[str, Any]:
    """Validate evidence structure and references, optionally against the call."""
    _require_tool(name, allowed_tools)
    if arguments is not None:
        arguments = validate_tool_arguments(name, arguments, allowed_tools=allowed_tools)
    _validate(_output_schema(name), output, "tool output")
    records, sources = output["records"], output["sources"]
    if (output["status"] == "ok") != bool(records):
        raise NativeRouterError("Inconsistent result status")
    ids = [source["id"] for source in sources]
    if len(ids) != len(set(ids)):
        raise NativeRouterError("Duplicate source ID")
    for source in sources:
        if "url" in source:
            try:
                parsed = urlsplit(source["url"])
                if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
                    raise ValueError
                _ = parsed.port  # Reject malformed or out-of-range ports.
            except ValueError as exc:
                raise NativeRouterError("Invalid source URL") from exc
    for record in records:
        if any(isinstance(value, float) and not math.isfinite(value) for value in record.values()):
            raise NativeRouterError("Invalid numeric result")
        if not set(record["source_ids"]).issubset(ids):
            raise NativeRouterError("Unknown source ID")
        if arguments:
            for key in arguments.keys() & record.keys():
                if str(arguments[key]).strip().casefold() != str(record[key]).strip().casefold():
                    raise NativeRouterError("Result does not match arguments")
    if name == "compare_quotes" and records:
        refs = [record["quote_id"].strip().casefold() for record in records]
        if len(refs) != 2 or len(set(refs)) != 2:
            raise NativeRouterError("Comparison requires two distinct quotes")
        if arguments and set(refs) != {arguments["quote_a"].strip().casefold(),
                                      arguments["quote_b"].strip().casefold()}:
            raise NativeRouterError("Comparison references do not match")
    return deepcopy(output)


def prepare_ask_call(
    route: NativeRoute,
    proposal: Any,
    *,
    allowed_native_tools: Collection[str],
    allowed_ask_tools: Collection[str],
    ask_definitions: Collection[dict[str, Any]],
) -> dict[str, Any]:
    """Translate a validated native proposal to a supported ASK tool call.

    The caller supplies the current authorized ASK definitions and allowlists.
    This prepares a call only. The caller remains responsible for authenticated
    tenant context, feature gates and execution through the existing ASK server.
    """
    call = validate_tool_proposal(proposal, route=route)
    _require_tool(call["name"], allowed_native_tools)
    # Other native contracts have no equivalent in the outbound ASK server.
    if call["name"] != "search_suppliers":
        raise NativeRouterError("No supported ASK mapping")
    target = "ask_find_suppliers"
    if target not in allowed_ask_tools:
        raise NativeRouterError("ASK tool is not allowed")
    matches = [definition for definition in ask_definitions
               if isinstance(definition, dict) and definition.get("name") == target]
    if len(matches) != 1 or matches[0].get("read_only") is not True:
        raise NativeRouterError("Invalid ASK tool definition")
    arguments = {"commodity": call["arguments"]["commodity"], "origin_country": call["arguments"]["country"]}
    schema = matches[0].get("input_schema")
    if not isinstance(schema, dict):
        raise NativeRouterError("Invalid ASK tool definition")
    try:
        Draft202012Validator.check_schema(schema)
        _validate(schema, arguments, "ASK arguments")
    except SchemaError as exc:
        raise NativeRouterError("Invalid ASK arguments or definition") from exc
    return {"name": target, "arguments": arguments}


def validate_ask_supplier_result(output: Any) -> dict[str, Any]:
    """Check the ASK supplier response before downstream use.

    ASK returns company profiles rather than the native evidence envelope.
    Preserve the original response and its limitations without manufacturing
    source IDs or treating discovered companies as verified suppliers.
    """
    schema = {
        "type": "object",
        "required": ["companies", "limitations"],
        "additionalProperties": False,
        "properties": {
            "companies": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["legal_name", "company_type", "evidences"],
                    "properties": {
                        "legal_name": _string(),
                        "company_type": {"enum": ["supplier", "both"]},
                        "evidences": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["field_name", "field_value", "source_url"],
                                "properties": {
                                    "field_name": _string(),
                                    "source_url": {"type": "string", "format": "uri",
                                                   "pattern": r"^https?://[^/@\s]+(?:/|$)"},
                                },
                            },
                        },
                    },
                },
            },
            "limitations": {"type": "array", "items": {"type": "string"}},
        },
    }
    _validate(schema, output, "ASK supplier output")
    return deepcopy(output)
