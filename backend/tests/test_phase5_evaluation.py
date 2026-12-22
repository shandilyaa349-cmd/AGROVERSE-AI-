"""Synthetic scorer contracts. No model or network required."""
import json

import pytest

from evaluations import phase5_eval as evaluation


def test_suite_coverage_and_unique_goals():
    cases = evaluation.load_cases()
    assert len(cases) >= 100
    assert set(evaluation.FIELDS) <= {c["decision"] for c in cases}
    assert {c["decision"] for c in cases} >= evaluation.NON_TOOLS
    assert len({c["goal"].casefold() for c in cases}) == len(cases)


def test_tagged_scoring_is_strict():
    case = evaluation.load_cases()[0]
    proposal = {"name": case["decision"], "arguments": case["arguments"]}
    tagged = "<tool_call>" + json.dumps(proposal) + "</tool_call>"
    assert evaluation.score_tagged(case, tagged)["exact_pass"]
    assert not evaluation.score_tagged(case, "Here: " + tagged)["exact_pass"]
    assert not evaluation.score_tagged(case, tagged + tagged)["exact_pass"]
    assert not evaluation.score_tagged(case, "<tool_call>{\"name\":1,\"name\":2}</tool_call>")["valid"]
    proposal["arguments"] = {**case["arguments"], "country": "Elsewhere"}
    assert not evaluation.score_tagged(case, "<tool_call>" + json.dumps(proposal) + "</tool_call>")["exact_pass"]


def test_native_api_is_separate_from_tagged_text():
    case = evaluation.load_cases()[0]
    function = {"name": case["decision"], "arguments": json.dumps(case["arguments"])}
    response = {"choices": [{"finish_reason": "tool_calls", "message": {
        "role": "assistant", "content": None, "tool_calls": [{"type": "function", "function": function}]
    }}]}
    assert evaluation.score_native_api(case, response)["exact_pass"]
    response["choices"][0]["message"] = {
        "role": "assistant", "content": "<tool_call>" + json.dumps(function) + "</tool_call>"
    }
    response["choices"][0]["finish_reason"] = "stop"
    assert not evaluation.score_native_api(case, response)["exact_pass"]


def test_no_call_and_truncation_are_scored():
    case = next(c for c in evaluation.load_cases() if c["decision"] == "no_match")
    assert evaluation.score_tagged(case, "The total is 10.")["exact_pass"]
    assert not evaluation.score_tagged(case, "")["exact_pass"]
    assert not evaluation.score_tagged(case, "<tool_call>broken")["exact_pass"]
    response = {"choices": [{"finish_reason": "length", "message": {
        "role": "assistant", "content": "A partial answer"
    }}]}
    assert not evaluation.score_native_api(case, response)["exact_pass"]


@pytest.mark.parametrize("value", ['{"x":1,"x":2}', '{"x":NaN}'])
def test_strict_json_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        evaluation.strict_json(value)
