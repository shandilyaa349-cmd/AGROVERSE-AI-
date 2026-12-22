"""Synthetic, offline tests for native routing and evidence contracts."""

from copy import deepcopy

import pytest

from app.trade_ai.ask.native_router import (
    NativeRoute,
    NativeRouterError,
    native_tool_definitions,
    native_tool_output_schema,
    prepare_ask_call,
    route_native_task,
    validate_ask_supplier_result,
    validate_tool_arguments,
    validate_tool_output,
    validate_tool_proposal,
)

CASES = [
    ("Find suppliers of rice in India", "search_suppliers", {"commodity": "rice", "country": "India"}),
    ("Search purchase requirements for rice", "search_requirements", {"commodity": "rice", "country": "India"}),
    ("Get market price for rice", "get_market_price",
     {"commodity": "rice", "country": "India", "date": "2026-12-01"}),
    ("Retrieve trade observations for rice", "get_trade_observation",
     {"commodity": "rice", "origin": "India", "destination": "UAE", "year": 2025}),
    ("Check document status for lot L1", "get_document_status", {"lot": "L1", "document": "invoice"}),
    ("Get quote Q1", "get_quote", {"quote_id": "Q1"}),
    ("Compare quotes Q1 and Q2", "compare_quotes", {"quote_a": "Q1", "quote_b": "Q2"}),
    ("Get policy notice N1", "get_policy_notice", {"notice_id": "N1", "country": "India"}),
    ("Check shipment status S1", "get_shipment_status", {"shipment_id": "S1"}),
    ("Get inspection result R1", "get_inspection_result", {"report_id": "R1"}),
]


@pytest.mark.parametrize(("goal", "name", "arguments"), CASES)
def test_route_and_proposal(goal, name, arguments):
    route = route_native_task(goal)
    assert route == NativeRoute("routed", name)
    assert validate_tool_arguments(name, arguments) == arguments
    proposal = {"type": "function", "function": {"name": name, "arguments": arguments}}
    result = validate_tool_proposal(proposal, route=route)
    assert result == proposal["function"]
    assert result["arguments"] is not arguments
    assert route_native_task(goal, allowed_tools=()).status == "blocked"


def test_route_is_deterministic_and_fails_closed():
    assert route_native_task("  GET   quote Q1 ") == route_native_task("get quote Q1")
    assert route_native_task("Find suppliers and get market prices").status == "ambiguous"
    assert route_native_task("Get shipment status and document status").status == "ambiguous"
    assert route_native_task("Do not search suppliers").status == "no_match"
    assert route_native_task("Send an email to suppliers").status == "no_match"
    assert route_native_task("Draft a policy notice N1").status == "no_match"
    assert route_native_task("Calculate 30 minus 20 tonnes").status == "no_match"
    assert route_native_task("Get market price from suppliers").tool_name == "get_market_price"
    assert route_native_task("Find market price from suppliers").tool_name == "get_market_price"
    with pytest.raises(NativeRouterError):
        route_native_task("Get quote Q1", allowed_tools=["unknown"])


def test_definitions_are_stable_and_independent():
    definitions = native_tool_definitions()
    assert len(definitions) == len(CASES)
    definitions[0]["function"]["parameters"]["properties"].clear()
    assert native_tool_definitions()[0]["function"]["parameters"]["properties"]
    assert len(native_tool_definitions(["get_quote"])) == 1
    with pytest.raises(NativeRouterError):
        native_tool_definitions(["unknown"])


@pytest.mark.parametrize(("name", "arguments"), [
    ("search_suppliers", {"commodity": "rice"}),
    ("search_suppliers", {"commodity": " ", "country": "India"}),
    ("get_quote", {"quote_id": "Q1", "extra": True}),
    ("get_market_price", {"commodity": "rice", "country": "India", "date": "2026-02-30"}),
    ("get_market_price", {"commodity": "rice", "country": "India", "date": "20261201"}),
    ("get_trade_observation", {"commodity": "rice", "origin": "India", "destination": "UAE", "year": True}),
    ("get_trade_observation", {"commodity": "rice", "origin": "India", "destination": "UAE", "year": 2025.0}),
    ("compare_quotes", {"quote_a": "Q1", "quote_b": " q1 "}),
    ("unknown", {}),
])
def test_invalid_arguments(name, arguments):
    with pytest.raises(NativeRouterError):
        validate_tool_arguments(name, arguments)


def test_proposals_cannot_switch_tools_or_bypass_route():
    route = route_native_task("Get quote Q1")
    assert validate_tool_proposal(
        {"name": "get_quote", "arguments": '{"quote_id":"Q1"}'}, route=route
    )["arguments"] == {"quote_id": "Q1"}
    for proposal in [
        {"name": "get_quote", "arguments": '{"quote_id":"Q1","quote_id":"Q2"}'},
        {"name": "get_quote", "arguments": "not json"},
        {"name": "get_shipment_status", "arguments": {"shipment_id": "S1"}},
        {"name": "get_quote", "arguments": {"quote_id": "Q1"}, "extra": 1},
        [{"name": "get_quote", "arguments": {"quote_id": "Q1"}}],
    ]:
        with pytest.raises(NativeRouterError):
            validate_tool_proposal(proposal, route=route)
    with pytest.raises(NativeRouterError):
        validate_tool_proposal({"name": "get_quote", "arguments": {"quote_id": "Q1"}},
                               route=NativeRoute("blocked"))
    with pytest.raises(NativeRouterError):
        validate_tool_arguments("get_quote", {"quote_id": "Q1"}, allowed_tools=[])


def test_output_checks_evidence_and_call_identity():
    output = {
        "status": "ok",
        "records": [{"quote_id": "Q1", "price": 12.5, "currency": "USD", "unit": "tonne",
                     "source_ids": ["S1"]}],
        "sources": [{"id": "S1", "url": "https://example.org/quote"}],
    }
    result = validate_tool_output("get_quote", output, arguments={"quote_id": "Q1"})
    assert result == output and result is not output
    for mutate in (
        lambda x: x["records"][0].update(quote_id="Q2"),
        lambda x: x["records"][0].update(source_ids=["missing"]),
        lambda x: x["records"][0].update(price=float("nan")),
        lambda x: x["sources"].append({"id": "S1"}),
        lambda x: x["sources"][0].update(url="javascript:alert(1)"),
        lambda x: x.update(status="unavailable"),
        lambda x: x["records"][0].update(verified=True),
    ):
        invalid = deepcopy(output)
        mutate(invalid)
        with pytest.raises(NativeRouterError):
            validate_tool_output("get_quote", invalid, arguments={"quote_id": "Q1"})


def test_comparison_requires_both_references_and_missing_results_are_explicit():
    record = {"quote_id": "Q1", "price": 10, "currency": "USD", "unit": "tonne", "source_ids": ["S1"]}
    output = {"status": "ok", "records": [record, dict(record, quote_id="Q2")], "sources": [{"id": "S1"}]}
    args = {"quote_a": "Q1", "quote_b": "Q2"}
    assert validate_tool_output("compare_quotes", output, arguments=args) == output
    with pytest.raises(NativeRouterError):
        validate_tool_output("compare_quotes", output, arguments=dict(args, quote_b="Q3"))
    with pytest.raises(NativeRouterError):
        validate_tool_output("compare_quotes", dict(output, records=[record]), arguments=args)
    missing = {"status": "not_found", "records": [], "sources": []}
    assert validate_tool_output("get_quote", missing) == missing
    with pytest.raises(NativeRouterError):
        validate_tool_output("get_quote", dict(missing, status="ok"))


@pytest.mark.parametrize(("name", "record"), [
    ("search_suppliers", {"name": "Synthetic Co", "commodity": "rice", "country": "India"}),
    ("search_requirements", {"requirement_id": "R1", "commodity": "rice", "country": "India"}),
    ("get_market_price", {"commodity": "rice", "country": "India", "date": "2026-12-01",
                          "currency": "USD", "unit": "tonne", "price": 10}),
    ("get_trade_observation", {"commodity": "rice", "origin": "India", "destination": "UAE",
                               "year": 2025, "unit": "tonne", "quantity": 20}),
    ("get_document_status", {"lot": "L1", "document": "invoice", "status": "pending"}),
    ("get_quote", {"quote_id": "Q1", "currency": "USD", "unit": "tonne", "price": 10}),
    ("get_policy_notice", {"notice_id": "N1", "country": "India", "summary": "Synthetic notice"}),
    ("get_shipment_status", {"shipment_id": "S1", "status": "pending"}),
    ("get_inspection_result", {"report_id": "R1", "result": "pending"}),
])
def test_each_output_contract(name, record):
    output = {"status": "ok", "records": [dict(record, source_ids=["S1"])], "sources": [{"id": "S1"}]}
    assert validate_tool_output(name, output) == output
    schema = native_tool_output_schema(name)
    schema["properties"].clear()
    assert native_tool_output_schema(name)["properties"]


def test_phase4_routing_evaluation():
    from evaluations.phase4_native_eval import evaluate

    report = evaluate()
    assert report["total"] >= 100
    assert report["failed"] == 0, report["failures"]
    assert {"no_match", "ambiguous", "blocked"} <= report["by_expected"].keys()


@pytest.mark.parametrize("goal", [
    None, "", " " * 10, "Get quote Q1 " + "x" * 2000,
    "Explain market prices", "How can I find suppliers?", "What is shipment tracking?",
    "If I get quote Q1, what happens?", "Find suppliers and send them an email",
    "Get quote Q1; delete quote Q2", "Calculate market price",
])
def test_non_retrieval_goals_never_route(goal):
    assert route_native_task(goal) == NativeRoute("no_match")


@pytest.mark.parametrize(("name", "arguments"), [
    ("get_quote", {"quote_id": None}),
    ("get_quote", {"quote_id": "x" * 401}),
    ("get_quote", {"quote_id": ["Q1"]}),
    ("get_quote", {"quote_id": float("inf")}),
    ("search_suppliers", {"commodity": "rice", "country": ""}),
    ("get_trade_observation", {"commodity": "rice", "origin": "IN", "destination": "AE", "year": 0}),
    ("get_trade_observation", {"commodity": "rice", "origin": "IN", "destination": "AE", "year": "2025"}),
    ("get_market_price", {"commodity": "rice", "country": "IN", "date": "2025-02-29"}),
    ("get_market_price", {"commodity": "rice", "country": "IN", "date": "2024-02-29T00:00:00"}),
    ("compare_quotes", {"quote_a": "ABC", "quote_b": " abc "}),
])
def test_invalid_argument_boundaries(name, arguments):
    with pytest.raises(NativeRouterError):
        validate_tool_arguments(name, arguments)


@pytest.mark.parametrize("arguments", [
    '{"quote_id":"Q1","quote_id":"Q2"}', '{"quote_id":NaN}', "[]",
    '{"quote_id":"Q1"}' + " " * 17000, '{"quote_id":',
])
def test_encoded_proposals_reject_invalid_json(arguments):
    with pytest.raises(NativeRouterError):
        validate_tool_proposal({"name": "get_quote", "arguments": arguments}, route=NativeRoute("routed", "get_quote"))


def test_ask_mapping_uses_real_definitions_and_permissions():
    from app.trade_ai.ask.mcp_server import ASKMCPServer

    definitions = ASKMCPServer.list_tool_definitions()
    route = route_native_task("Find suppliers of rice in India", allowed_tools=["search_suppliers"])
    proposal = {"name": "search_suppliers", "arguments": {"commodity": "rice", "country": "India"}}
    kwargs = dict(allowed_native_tools=["search_suppliers"], allowed_ask_tools=["ask_find_suppliers"],
                  ask_definitions=definitions)
    assert prepare_ask_call(route, proposal, **kwargs) == {
        "name": "ask_find_suppliers", "arguments": {"commodity": "rice", "origin_country": "India"},
    }
    for key in ("allowed_native_tools", "allowed_ask_tools", "ask_definitions"):
        with pytest.raises(NativeRouterError):
            prepare_ask_call(route, proposal, **dict(kwargs, **{key: []}))
    modified = deepcopy(definitions)
    next(d for d in modified if d["name"] == "ask_find_suppliers")["read_only"] = False
    with pytest.raises(NativeRouterError):
        prepare_ask_call(route, proposal, **dict(kwargs, ask_definitions=modified))
    with pytest.raises(NativeRouterError):
        prepare_ask_call(NativeRoute("routed", "get_quote"),
                         {"name": "get_quote", "arguments": {"quote_id": "Q1"}},
                         **dict(kwargs, allowed_native_tools=["get_quote"]))


def test_ask_supplier_result_preserves_provenance_and_rejects_bad_shapes():
    result = {"companies": [{"legal_name": "Synthetic Supply", "company_type": "supplier",
                             "evidences": [{"field_name": "legal_name", "field_value": "Synthetic Supply",
                                            "source_url": "https://example.org/company"}]}],
              "limitations": ["Synthetic fixture"]}
    checked = validate_ask_supplier_result(result)
    assert checked == result and checked["companies"] is not result["companies"]
    for mutation in (
        lambda r: r["companies"][0].update(company_type="buyer"),
        lambda r: r["companies"][0]["evidences"][0].update(source_url="javascript:alert(1)"),
        lambda r: r["companies"][0]["evidences"][0].pop("field_value"),
        lambda r: r.update(limitations=None),
    ):
        invalid = deepcopy(result)
        mutation(invalid)
        with pytest.raises(NativeRouterError):
            validate_ask_supplier_result(invalid)
