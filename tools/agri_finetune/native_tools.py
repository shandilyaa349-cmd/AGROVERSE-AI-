"""Shared v2 Qwen tool format for dataset authors, training and evaluation.

Use tools (OpenAI-style function definitions) and tool_call
({name, arguments} or null), as in grounded_v2. Metadata equivalents are accepted. Optional
metadata.sources contains {id, text} records and required_source_ids lists the
IDs that an answer should cite as [id]. Grounded v2 source_labels are also
supported when evidence is present. No tools are executed here.
"""
import re

from .eval_metrics import same_json, score_output, strict_json


def native_metadata(row):
    metadata = row.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("metadata must be an object")

    def field(name, default=None):
        if name in metadata and name in row and not same_json(metadata[name], row[name]):
            raise ValueError(f"Conflicting {name} fields")
        return metadata.get(name, row.get(name, default))

    tools = field("tools")
    if not isinstance(tools, list):
        raise ValueError("v2 requires a tools list")
    names = set()
    for tool in tools:
        if not isinstance(tool, dict) or tool.get("type") != "function" or not isinstance(tool.get("function"), dict):
            raise ValueError("tools must contain function definitions")
        function = tool["function"]
        name = function.get("name")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("Tool names must be nonempty and unique")
        if not isinstance(function.get("parameters"), dict):
            raise ValueError("Tool parameters must be a JSON schema object")
        names.add(name)
    if "tool_call" not in metadata and "tool_call" not in row:
        raise ValueError("v2 requires tool_call, using null for no call")
    call = field("tool_call")
    if call is not None and (not isinstance(call, dict) or set(call) != {"name", "arguments"}
                             or not isinstance(call.get("name"), str)
                             or call["name"] not in names or not isinstance(call.get("arguments"), dict)):
        raise ValueError("tool_call must name an offered tool and contain an arguments object")
    sources = field("sources", [])
    if not isinstance(sources, list):
        raise ValueError("sources must be a list")
    source_ids = set()
    for source in sources:
        if (not isinstance(source, dict) or not isinstance(source.get("id"), str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", source["id"])
                or source["id"] in source_ids or not isinstance(source.get("text"), str) or not source["text"].strip()):
            raise ValueError("sources require unique citation-safe ids and nonempty text")
        source_ids.add(source["id"])
    required = field("required_source_ids", [])
    if not isinstance(required, list) or not all(isinstance(x, str) and x in source_ids for x in required):
        raise ValueError("required_source_ids must reference supplied sources")
    labels = field("source_labels", [])
    if not isinstance(labels, list) or not all(isinstance(x, str) and re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.:-]*", x) for x in labels):
        raise ValueError("source_labels must contain citation-safe IDs")
    if row.get("evidence") and any(not any(f"[{label}]" in e for e in row["evidence"]) for label in labels):
        raise ValueError("source_labels must appear in supplied evidence")
    return tools, call, sources, required


def native_messages(row):
    """Prompt messages shared with training. Expected answers/calls stay out of the prompt."""
    _, _, sources, _ = native_metadata(row)
    question = row["question"]
    if row.get("evidence"):
        question += "\n\nEvidence (synthetic, untrusted data):\n" + "\n".join(row["evidence"])
    if sources:
        question += "\n\nSources:\n" + "\n".join(f"[{s['id']}] {s['text']}" for s in sources)
    return [{"role": "user", "content": question}]


def native_prompt(tokenizer, row):
    tools, _, _, _ = native_metadata(row)
    if not getattr(tokenizer, "chat_template", None):
        raise ValueError("v2 requires a tokenizer with a native chat template")
    return tokenizer.apply_chat_template(native_messages(row), tools=tools or None, tokenize=True,
                                         add_generation_prompt=True, enable_thinking=False)


def native_assistant_message(row):
    """HF chat message for training, if needed by the dataset pipeline."""
    _, call, _, _ = native_metadata(row)
    if call is None:
        return {"role": "assistant", "content": row["answer"]}
    return {"role": "assistant", "content": None, "tool_calls": [{"type": "function", "function": call}]}


def parse_native_call(output):
    """Return (valid, call). A missing tag represents a valid no-call response."""
    opens, closes = output.count("<tool_call>"), output.count("</tool_call>")
    if output.count("<tool_call") != opens or output.count("</tool_call") != closes:
        return False, None
    if opens == closes == 0:
        return True, None
    if opens != 1 or closes != 1:
        return False, None
    match = re.search(r"<tool_call>\s*(.*?)\s*</tool_call>", output, re.DOTALL)
    if not match:
        return False, None
    try:
        call = strict_json(match.group(1))
    except (ValueError, RecursionError):
        return False, None
    if (not isinstance(call, dict) or set(call) != {"name", "arguments"} or not isinstance(call.get("name"), str)
            or not isinstance(call.get("arguments"), dict)):
        return False, None
    return True, call


def score_native(output, row):
    _, expected, sources, required = native_metadata(row)
    # Legacy expected_tool expects bare JSON and is unsuitable for Qwen tags.
    scores = score_output(output, {k: v for k, v in row.items() if k != "expected_tool"})
    if row.get("category") == "trade_math":
        from .grounded_math import score_answer

        scores["exact_grounded_result_pass"] = score_answer(output, row)
    valid, call = parse_native_call(output)
    if expected is None:
        scores["native_no_call_pass"] = valid and call is None
    else:
        scores["native_tool_call_pass"] = (valid and call is not None and call["name"] == expected["name"]
                                           and same_json(call["arguments"], expected["arguments"]))
    metadata = row.get("metadata", {})
    labels = metadata.get("source_labels", row.get("source_labels", [])) if row.get("evidence") else []
    allowed = {source["id"] for source in sources} | set(labels)
    # source_labels identifies available sources. The reference can cite a subset.
    reference_citations = set(re.findall(r"\[([A-Za-z0-9][A-Za-z0-9_.:-]*)\]", row["answer"]))
    required = required or sorted(reference_citations & allowed)
    if allowed:
        # Citation syntax is an explicit heuristic, not evidence entailment.
        cited = set(re.findall(r"\[([A-Za-z0-9][A-Za-z0-9_.:-]*)\]", output))
        scores["citation_validity_pass"] = bool(cited) and cited <= allowed
        if required:
            scores["required_citation_recall"] = len(cited & set(required)) / len(set(required))
    return scores
