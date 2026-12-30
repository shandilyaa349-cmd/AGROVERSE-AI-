import re
from unittest.mock import patch
from urllib.parse import urlparse

import httpx
import pytest

from app.services.ai_providers import ProviderError, _generate
from app.trade_ai.ask.native_grounding import unsupported_literals
from app.trade_ai.ask.native_math import (
    MathInputError,
    Quantity,
    arithmetic,
    format_calculation,
    recognize_calculation,
    subtract_quantities,
)
from app.trade_ai.ask.native_runtime import MODEL, NativeRuntime, NativeRuntimeError
from app.trade_ai.ask.orchestrator import ASKOrchestrator
from app.trade_ai.ask.schemas import ASKRunRequest


def test_remaining_cargo_and_conversion():
    result = subtract_quantities(Quantity(30, "tonnes"), Quantity(20000, "kg"))
    assert result.value == 10
    assert format_calculation(recognize_calculation(
        "Requested cargo: 30 tonnes. Allocated cargo: 20 tonnes. Remaining cargo?"
    )) == "10 tonnes"
    assert arithmetic("0.1", "+", "0.2") == Quantity("0.3", "kg").value
    with pytest.raises(MathInputError):
        subtract_quantities(Quantity(10, "kg"), Quantity(20, "kg"))
    with pytest.raises(MathInputError):
        arithmetic(1, "/", 0)


def test_ask_uses_deterministic_cargo_without_model():
    result = ASKOrchestrator().run(ASKRunRequest(goal="30 tonnes minus 20 tonnes"))
    assert result.answer_markdown == "10 tonnes"
    assert result.provider_used == "deterministic:trade_math"
    assert result.status == "completed"


def test_disabled_runtime_and_wrong_model_fail_closed(monkeypatch):
    monkeypatch.delenv("AGROVERSE_NATIVE_ENABLED", raising=False)
    runtime = NativeRuntime()
    assert not runtime.health()
    with pytest.raises(NativeRuntimeError, match="model_unavailable"):
        runtime.generate("other", [])
    with pytest.raises(NativeRuntimeError, match="provider_disabled"):
        runtime.generate(MODEL, [])


def test_native_provider_forwards_and_rejects_images():
    with patch("app.trade_ai.ask.native_runtime.runtime.generate", return_value=("answer", 7)) as generate:
        assert _generate("agroverse_native", MODEL, None, "", "question", "system", 32, None, []) == ("answer", 7)
        assert generate.call_args.args[1][0]["role"] == "system"
        with pytest.raises(ProviderError, match="vision_model_required"):
            _generate("agroverse_native", MODEL, None, "", "q", "s", 32, None, [("image/png", b"x")])


def test_native_literal_guard_does_not_match_partial_numbers_or_contacts():
    assert unsupported_literals("Price USD 5 and a@b.example", "Price USD 50 and aa@b.example") == [
        "contact_or_url", "measurement"
    ]
    assert unsupported_literals("30 tonnes", "Requested 30 tonnes") == []
    with patch("app.trade_ai.ask.native_runtime.runtime.generate", return_value=("Price USD 50", 0)):
        with pytest.raises(ProviderError, match="unsupported_evidence"):
            _generate("agroverse_native", MODEL, None, "", "Price USD 5", "system", 32, None, [])


def test_hs_lookup_is_labeled_as_local_suggestion():
    result = ASKOrchestrator().run(ASKRunRequest(goal="What is the HS code for basmati rice?"))
    assert result.provider_used == "deterministic:local_hs_taxonomy"
    assert "Verify product form" in result.answer_markdown


def test_rice_heading_and_rfq_draft_are_grounded():
    heading = ASKOrchestrator().run(ASKRunRequest(
        goal="What is the HS heading for rice, and what details are needed for a more specific code?"
    ))
    assert heading.provider_used == "deterministic:local_hs_taxonomy"
    assert "1006" in heading.answer_markdown and any(
        (host := (urlparse(url).hostname or "").lower()) == "unstats.un.org"
        or host.endswith(".unstats.un.org")
        for url in re.findall(r"https?://[^\s)\]>]+", heading.answer_markdown)
    )
    draft = ASKOrchestrator().run(ASKRunRequest(
        goal="Draft an RFQ for 30 tonnes of Indian basmati rice delivered to UAE. Do not invent a price or supplier."
    ))
    assert draft.provider_used == "deterministic:rfq_draft"
    assert "30 tonnes" in draft.answer_markdown and "not specified" in draft.answer_markdown


def test_stream_cancellation_releases_slot(monkeypatch):
    runtime = NativeRuntime()
    monkeypatch.setattr(runtime, "start", lambda: ("http://127.0.0.1:1", "test"))
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=(
        'data: {"choices":[{"delta":{"content":"hello"}}]}\n\ndata: [DONE]\n\n'
    )))
    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport))
    def cancel(_):
        raise RuntimeError("cancelled")
    with pytest.raises(RuntimeError, match="cancelled"):
        runtime.generate(MODEL, [{"role": "user", "content": "test"}], on_delta=cancel)
    assert runtime.generate(MODEL, [{"role": "user", "content": "test"}])[0] == "hello"


def test_unpromoted_native_is_manual_only(monkeypatch):
    from uuid import uuid4

    from app.services import ai_routing as routing

    native = f"agroverse_native|{MODEL}"
    config = routing.RoutingConfig(default_model=native, custom_order=[native], fallbacks=[native])
    monkeypatch.setattr(routing, "config_for", lambda *_: config)
    monkeypatch.setattr(routing, "available", lambda *_: [native])
    assert routing.select_route(None, uuid4(), "auto", "text", "private", "local_only", [])[0] is None
    assert routing.plan_route(None, uuid4(), routing.RoutingRequest(), "text", "local_only", native)[0] == native
    monkeypatch.setattr(routing, "available", lambda *_: [native, "ollama|local"])
    primary, fallbacks, _, _ = routing.plan_route(
        None, uuid4(), routing.RoutingRequest(allow_fallback=True), "text", "local_only", "ollama|local"
    )
    assert primary == "ollama|local"
    assert fallbacks == []
