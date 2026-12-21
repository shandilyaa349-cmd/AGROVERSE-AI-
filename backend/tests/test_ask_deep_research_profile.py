"""Tests for the Deep Researcher ASK agent profile and orchestrator integration."""

from __future__ import annotations

import pytest

from app.trade_ai.ask import (
    AGENT_PROFILES,
    BUILTIN_INTEGRATION_CATALOG,
    CONTRACT_TRACKER_PROFILE,
    ASKBudgeConfig,
    ASKDepth,
    ASKMode,
    ASKOrchestrator,
    ASKRunRequest,
    FetchResponse,
    FetchUrlResult,
    SearchResponse,
    SearchResultItem,
    classify_source_authority,
    get_agent_profile,
    parse_model_spec,
    prioritize_urls_by_authority,
)
from app.trade_ai.schemas import AvailabilityStatus, MatchCandidate, VerificationTier


def test_deep_research_profile_and_model_parsing() -> None:
    profile = get_agent_profile("deep-research")
    assert profile is not None
    assert profile is AGENT_PROFILES["deep-research"]
    assert get_agent_profile("Deep researcher") == profile
    assert profile.name == "Deep researcher"
    assert profile.metadata["template"] == "deep-research"
    assert profile.model.id == "claude-opus-5-5"
    assert profile.model.provider == "anthropic"
    assert profile.model.fallback_providers == ["nvidia-nim"]
    assert profile.model.effort == "low"
    assert profile.tools[0].toolset_type == "agent_toolset_20260401"
    assert profile.tools[0].permission_policy == "auto"

    parsed = parse_model_spec("claude-opus-5-5 and nvidia", effort="low")
    assert parsed.id == "claude-opus-5-5"
    assert parsed.fallback_providers == ["nvidia-nim"]

    assert any(
        entry.slug == "nvidia-nim" and entry.is_local_default is False
        for entry in BUILTIN_INTEGRATION_CATALOG
    )


def test_authority_classification_prioritizes_primary_over_aggregators() -> None:
    urls = [
        "https://medium.com/some-trade-blog/turmeric-exports",
        "https://en.wikipedia.org/wiki/Turmeric",
        "https://spiceexports.example.com/turmeric",
        "https://apeda.gov.in/apedawebsite/SubHead_Products/Spices.htm",
        "https://doi.org/10.1000/xyz123",
    ]
    assert classify_source_authority(urls[0])[0] == "secondary_aggregator_or_blog"
    assert classify_source_authority(urls[3])[0] == "primary_official"
    assert classify_source_authority(urls[4])[0] == "peer_reviewed_or_standard"

    ordered = prioritize_urls_by_authority(urls)
    assert ordered == [
        "https://apeda.gov.in/apedawebsite/SubHead_Products/Spices.htm",
        "https://doi.org/10.1000/xyz123",
        "https://spiceexports.example.com/turmeric",
        "https://medium.com/some-trade-blog/turmeric-exports",
        "https://en.wikipedia.org/wiki/Turmeric",
    ]


def test_orchestrator_deep_research_decomposition_fetch_and_citation_audit(
    monkeypatch: pytest.MonkeyPatch,
    mocked_public_web: None,
) -> None:
    monkeypatch.delenv("AGROVERSE_DISABLE_OLLAMA", raising=False)

    search_calls: list[str] = []
    fetched_batches: list[list[str]] = []
    synth_calls: list[dict] = []

    class FakeSearchProvider:
        def search(self, req):
            search_calls.append(req.query)
            return SearchResponse(
                query=req.query,
                provider_used="mock_search",
                results=[
                    SearchResultItem(
                        title="Random Blog Post",
                        url="https://medium.com/agri-blog/turmeric-uae",
                        snippet="Blog summary",
                        source_provider="mock_search",
                        domain="medium.com",
                    ),
                    SearchResultItem(
                        title="APEDA Spices Official Portal",
                        url="https://apeda.gov.in/apedawebsite/SubHead_Products/Spices.htm",
                        snippet="Official Indian spices export guidance",
                        source_provider="mock_search",
                        domain="apeda.gov.in",
                    ),
                    SearchResultItem(
                        title="Gulf Agro Foods LLC",
                        url="https://gulfagro.example.com/about",
                        snippet="Importing Indian turmeric HS 091030",
                        source_provider="mock_search",
                        domain="gulfagro.example.com",
                    ),
                ],
            )

    class FakeFetchProvider:
        def fetch_batch(self, req):
            fetched_batches.append(list(req.urls))
            return FetchResponse(
                results=[
                    FetchUrlResult(
                        url=u,
                        final_url=u,
                        http_status=200,
                        ok=True,
                        content=(
                            "Gulf Agro Foods LLC is currently sourcing turmeric HS 091030. "
                            "Contact procurement@gulfagro.example.com"
                            if "gulfagro" in u
                            else "Official APEDA HS 091030 spice export specifications."
                        ),
                        metadata={"title": "Official Source"},
                    )
                    for u in req.urls
                ]
            )

    class FakeOllama:
        def resolve_model(self, preferred_model: str | None = None) -> str:
            return preferred_model or "llama3.2:3b"

        def synthesize_answer(self, **kwargs):
            synth_calls.append(kwargs)
            return "Synthesized deep research report with inline citations.", "llama3.2:3b", 48

    orch = ASKOrchestrator(
        search_provider=FakeSearchProvider(),
        fetch_provider=FakeFetchProvider(),
        marketplace_candidate_provider=lambda: [],
    )
    orch.ollama = FakeOllama()

    result = orch.run(
        ASKRunRequest(
            goal="Research turmeric trade in UAE",
            mode=ASKMode.RESEARCH,
            depth=ASKDepth.STANDARD,
            agent_template="deep-research",
            ollama_model="llama3.2:3b",
            policy_mode="auto_local_first", web_consent=True,
            budget=ASKBudgeConfig(max_fetch_urls=2, max_records=5),
        )
    )

    assert result.agent_template == "deep-research"
    assert 3 <= len(result.sub_questions) <= 5
    assert len(search_calls) >= 3
    # Fetch budget cap=2 should pick APEDA official + company primary over medium.com blog
    assert fetched_batches == [
        [
            "https://apeda.gov.in/apedawebsite/SubHead_Products/Spices.htm",
            "https://gulfagro.example.com/about",
        ]
    ]
    assert len(synth_calls) == 1
    assert synth_calls[0]["reasoning_effort"] == "low"
    assert "Decompose it into 3-5 concrete sub-questions" in synth_calls[0]["system_prompt"]
    assert result.citation_audit is not None
    assert result.citation_audit["primary_count"] == 1
    assert result.citation_audit["secondary_only_count"] == 1
    assert "### Confidence & Gaps" in result.answer_markdown
    assert "### Deep Research Structure & Citation Audit" in result.answer_markdown
    assert "https://medium.com/agri-blog/turmeric-uae" in result.answer_markdown


def test_support_agent_profile_disables_web_tools_and_escalates(
    monkeypatch: pytest.MonkeyPatch,
    mocked_public_web: None,
) -> None:
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    profile = get_agent_profile("support-agent")
    assert profile is not None
    assert profile.name == "Support agent"
    assert profile.model.id == "claude-opus-5-5"
    assert profile.model.effort == "low"
    assert set(profile.disabled_tools) == {"web_search", "web_fetch"}
    assert any(t.toolset_type == "mcp_toolset:notion" for t in profile.tools)
    assert any(t.toolset_type == "mcp_toolset:slack" for t in profile.tools)

    class FailIfCalledSearchProvider:
        def search(self, req):
            raise AssertionError("web_search should be disabled for support-agent")

    class FailIfCalledFetchProvider:
        def fetch_batch(self, req):
            raise AssertionError("web_fetch should be disabled for support-agent")

    orch = ASKOrchestrator(
        search_provider=FailIfCalledSearchProvider(),
        fetch_provider=FailIfCalledFetchProvider(),
        marketplace_candidate_provider=lambda: [],
    )

    result = orch.run(
        ASKRunRequest(
            goal="How do I update my organization's APEDA verification document?",
            mode=ASKMode.RESEARCH,
            depth=ASKDepth.STANDARD,
            agent_template="support-agent",
            urls=["https://example.com/should-not-fetch"],
        )
    )

    assert result.agent_template == "support-agent"
    assert result.search_results == []
    assert result.fetch_results == []
    assert any("Web search disabled by agent profile ('support-agent')" in item for item in result.limitations)
    assert any("Web fetch disabled by agent profile ('support-agent')" in item for item in result.limitations)
    assert "### Support Escalation Notice" in result.answer_markdown


def test_contract_tracker_profile_disables_web_tools_and_flags_missing_context(
    monkeypatch: pytest.MonkeyPatch,
    mocked_public_web: None,
) -> None:
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    profile = get_agent_profile("contract-clause-extraction")
    assert profile is not None
    assert profile is CONTRACT_TRACKER_PROFILE
    assert profile is AGENT_PROFILES["contract-clause-extraction"]
    assert get_agent_profile("contract-tracker") is profile
    assert get_agent_profile("Contract tracker") is profile
    assert get_agent_profile("contract_clause_extraction") is profile
    assert profile.name == "Contract tracker"
    assert profile.model.id == "claude-opus-5-5"
    assert profile.model.provider == "anthropic"
    assert profile.model.effort == "low"
    assert set(profile.disabled_tools) == {"web_search", "web_fetch"}
    assert any(t.toolset_type == "mcp_toolset:box" for t in profile.tools)
    assert any(t.toolset_type == "mcp_toolset:asana" for t in profile.tools)
    assert profile.metadata["template"] == "contract-clause-extraction"
    assert profile.metadata["mcp_servers"] == [
        {"name": "box", "type": "url", "url": "https://mcp.box.com"},
        {"name": "asana", "type": "url", "url": "https://mcp.asana.com/v2/mcp"},
    ]
    assert "quote the original clause text" in profile.system_prompt
    assert "flag it rather than assume" in profile.system_prompt

    class FailIfCalledSearchProvider:
        def search(self, req):
            raise AssertionError("web_search should be disabled for contract-clause-extraction")

    class FailIfCalledFetchProvider:
        def fetch_batch(self, req):
            raise AssertionError("web_fetch should be disabled for contract-clause-extraction")

    orch = ASKOrchestrator(
        search_provider=FailIfCalledSearchProvider(),
        fetch_provider=FailIfCalledFetchProvider(),
        marketplace_candidate_provider=lambda: [],
    )

    result = orch.run(
        ASKRunRequest(
            goal="Extract clauses and deadlines from Box file 123456789",
            mode=ASKMode.RESEARCH,
            depth=ASKDepth.STANDARD,
            agent_template="contract-tracker",
            urls=["https://example.com/should-not-fetch"],
        )
    )

    assert result.agent_template == "contract-clause-extraction"
    assert result.search_results == []
    assert result.fetch_results == []
    assert any("Web search disabled by agent profile ('contract-clause-extraction')" in item for item in result.limitations)
    assert any("Web fetch disabled by agent profile ('contract-clause-extraction')" in item for item in result.limitations)
    assert "### Contract Extraction Notice" in result.answer_markdown


def test_contract_tracker_with_document_context_runs_grounded_synthesis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AGROVERSE_DISABLE_OLLAMA", raising=False)
    synth_calls: list[dict] = []

    class FailIfCalledSearchProvider:
        def search(self, req):
            raise AssertionError("web_search should be disabled for contract-clause-extraction")

    class FailIfCalledFetchProvider:
        def fetch_batch(self, req):
            raise AssertionError("web_fetch should be disabled for contract-clause-extraction")

    class FakeOllama:
        def resolve_model(self, preferred_model: str | None = None) -> str:
            return preferred_model or "llama3.2:3b"

        def synthesize_answer(self, **kwargs):
            synth_calls.append(kwargs)
            return "Extracted verbatim clauses and Asana task plan.", "llama3.2:3b", 42

    orch = ASKOrchestrator(
        search_provider=FailIfCalledSearchProvider(),
        fetch_provider=FailIfCalledFetchProvider(),
        marketplace_candidate_provider=lambda: [],
    )
    orch.ollama = FakeOllama()

    contract_excerpt = (
        "Section 4.1 Renewal: This Agreement shall automatically renew for one (1) year "
        "unless either Party gives written notice at least 60 days prior to expiration."
    )
    result = orch.run(
        ASKRunRequest(
            goal="Extract obligations from supplier contract for basmati rice",
            mode=ASKMode.AUTO,
            depth=ASKDepth.STANDARD,
            agent_template="contract-clause-extraction",
            document_context=contract_excerpt,
            ollama_model="llama3.2:3b",
        )
    )

    assert result.agent_template == "contract-clause-extraction"
    assert len(synth_calls) == 1
    assert "[CONTRACT DATE]" in synth_calls[0]["system_prompt"]
    assert contract_excerpt in synth_calls[0]["evidence_context"]
    assert "complete deterministic lead table" not in synth_calls[0]["evidence_context"]
    assert "Extracted verbatim clauses and Asana task plan." in result.answer_markdown
    assert "### Contract Extraction Notice" not in result.answer_markdown
    assert "### Contract Tracker Summary" in result.answer_markdown
    assert "### Complete lead table" not in result.answer_markdown

    # When Ollama is disabled but document_context is present, preserve evidence without fallback notice.
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    orch_no_llm = ASKOrchestrator(
        search_provider=FailIfCalledSearchProvider(),
        fetch_provider=FailIfCalledFetchProvider(),
        marketplace_candidate_provider=lambda: [],
    )
    res_no_llm = orch_no_llm.run(
        ASKRunRequest(
            goal="Extract clauses from Box file 123456789",
            mode=ASKMode.AUTO,
            agent_template="contract-clause-extraction",
            document_context=contract_excerpt,
        )
    )
    assert "### Retrieved document evidence" in res_no_llm.answer_markdown
    assert contract_excerpt in res_no_llm.answer_markdown
    assert "### Contract Extraction Notice" not in res_no_llm.answer_markdown


def test_contract_tracker_allows_non_agri_contracts_avoids_lead_leakage_and_blocks_empty_synthesis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AGROVERSE_DISABLE_OLLAMA", raising=False)

    class FailIfCalledSearchProvider:
        def search(self, req):
            raise AssertionError("web_search should be disabled for contract-clause-extraction")

    class FailIfCalledFetchProvider:
        def fetch_batch(self, req):
            raise AssertionError("web_fetch should be disabled for contract-clause-extraction")

    synth_calls: list[dict] = []

    class FakeOllama:
        def resolve_model(self, preferred_model: str | None = None) -> str:
            return preferred_model or "llama3.2:3b"

        def chat_with_tools(self, **kwargs):
            raise AssertionError("chat_with_tools(ask_search) must not run when web_search is disabled")

        def synthesize_answer(self, **kwargs):
            synth_calls.append(kwargs)
            return "Verbatim clause extracted cleanly.", "llama3.2:3b", 30

    marketplace_candidates = [
        MatchCandidate(
            candidate_id="p1",
            org_id="org-sup-1",
            company_name="Karnal Rice Mills",
            role="supplier",
            product_name="1121 Basmati Rice",
            category="rice",
            hs_code="100630",
            origin_country="IN",
            destination_countries=["AE"],
            moq=20.0,
            unit="MT",
            availability=AvailabilityStatus.IN_STOCK,
            verification_tier=VerificationTier.VERIFIED_REGISTRY,
        )
    ]

    orch = ASKOrchestrator(
        search_provider=FailIfCalledSearchProvider(),
        fetch_provider=FailIfCalledFetchProvider(),
        marketplace_candidate_provider=lambda: marketplace_candidates,
    )
    orch.ollama = FakeOllama()

    # 1. Missing document_context must NOT call chat_with_tools or synthesize_answer even in AGENT/DEEP mode.
    empty_res = orch.run(
        ASKRunRequest(
            goal="Extract clauses from Box file 123456 for plastic packaging supplier contract and draft email notice",
            mode=ASKMode.AGENT,
            depth=ASKDepth.DEEP,
            agent_template="contract-clause-extraction",
            document_context="   ",
            ollama_model="llama3.2:3b",
        )
    )
    assert empty_res.status == "completed"
    assert empty_res.agent_template == "contract-clause-extraction"
    assert synth_calls == []
    assert empty_res.discovered_companies == []
    assert empty_res.outreach_draft_preview is None
    assert "HS=123456" not in empty_res.plan_steps[0]
    assert "### Contract Extraction Notice" in empty_res.answer_markdown

    # 2. Non-agricultural contract terms (e.g. plastic, steel, laptop) succeed with document_context
    #    and do not leak marketplace leads or outreach drafts.
    non_agri_excerpt = (
        "Section 2.3 Delivery SLA: Vendor shall deliver 5,000 food-grade plastic liners and "
        "stainless steel hoppers within 14 calendar days of PO receipt."
    )
    doc_res = orch.run(
        ASKRunRequest(
            goal="Track obligations in Box file 987654 for plastic packaging and steel supplier contract email",
            mode=ASKMode.AUTO,
            depth=ASKDepth.DEEP,
            agent_template="contract-clause-extraction",
            document_context=non_agri_excerpt,
            ollama_model="llama3.2:3b",
        )
    )
    assert doc_res.status == "completed"
    assert doc_res.agent_template == "contract-clause-extraction"
    assert doc_res.discovered_companies == []
    assert doc_res.outreach_draft_preview is None
    assert len(synth_calls) == 1
    assert non_agri_excerpt in synth_calls[0]["evidence_context"]
    assert "### Contract Extraction Notice" not in doc_res.answer_markdown

    # 3. Standard ASK requests (without contract-clause-extraction) still reject non-agri blocklist terms.
    rejected = orch.run(
        ASKRunRequest(
            goal="Find plastic packaging suppliers",
            mode=ASKMode.AUTO,
        )
    )
    assert rejected.status == "failed"
    assert rejected.agent_template is None

    # 4. Cancelled run preserves agent_template.
    cancelled = orch.run(
        ASKRunRequest(
            goal="Extract clauses from Box file 123456",
            mode=ASKMode.AUTO,
            agent_template="contract-tracker",
        ),
        cancel_check=lambda: True,
    )
    assert cancelled.status == "cancelled"
    assert cancelled.agent_template == "contract-clause-extraction"


def test_anthropic_and_nvidia_nim_client_fallback_and_gating(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx as real_httpx

    from app.core.config import get_settings
    from app.trade_ai.ask import OllamaChatClient

    monkeypatch.setattr(get_settings(), "ASK_ALLOW_PAID_PROVIDERS", True)
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "nvapi-test-key")

    calls: list[tuple[str, dict]] = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, {"headers": headers, "json": json}))
        if "anthropic" in url:
            req = real_httpx.Request("POST", url)
            return real_httpx.Response(503, request=req, json={"error": "overloaded"})
        req = real_httpx.Request("POST", url)
        return real_httpx.Response(
            200,
            request=req,
            json={
                "choices": [{"message": {"content": "Grounded answer from NVIDIA NIM fallback."}}],
                "usage": {"total_tokens": 55},
            },
        )

    monkeypatch.setattr("app.trade_ai.ask.ollama_client.httpx.post", fake_post)

    # 1. Policy gate keeps cloud off when ASK_OPTIONAL_INTEGRATIONS_ENABLED=false or policy_mode=local_only
    monkeypatch.setenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "false")
    client = OllamaChatClient()
    assert client.has_cloud_provider(policy_mode="cloud_authorized", preferred_providers=["anthropic", "nvidia-nim"]) is False

    # 2. Enabled + cloud_authorized tries Anthropic first, then falls back cleanly to NVIDIA NIM
    monkeypatch.setenv("ASK_OPTIONAL_INTEGRATIONS_ENABLED", "true")
    assert client.has_cloud_provider(policy_mode="cloud_authorized", preferred_providers=["anthropic", "nvidia-nim"]) is True
    text, provider, tokens = client.synthesize_answer(
        goal="Summarize export obligation",
        evidence_context="Section 1: Supplier shall deliver 10 MT.",
        model="claude-opus-5-5",
        reasoning_effort="high",
        policy_mode="cloud_authorized",
        preferred_providers=["anthropic", "nvidia-nim"],
    )
    assert text == "Grounded answer from NVIDIA NIM fallback."
    assert provider.startswith("nvidia_nim:")
    assert tokens == 55
    assert "api.anthropic.com/v1/messages" in calls[0][0]
    assert calls[0][1]["headers"]["x-api-key"] == "sk-ant-test-key"
    assert "integrate.api.nvidia.com/v1/chat/completions" in calls[1][0]


def test_orchestrator_mcp_support_escalation_and_contract_tracker_structured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGROVERSE_DISABLE_OLLAMA", "1")
    mcp_calls: list[dict] = []

    class NoWebSearch:
        def search(self, req):
            raise AssertionError("web_search disabled")

    class NoWebFetch:
        def fetch_batch(self, req):
            raise AssertionError("web_fetch disabled")

    def fake_mcp_runner(step: dict) -> dict:
        mcp_calls.append(step)
        if step["server"] == "box":
            return {
                "ok": True,
                "executed": True,
                "status": "completed",
                "tool_name": "box_read_file",
                "fenced_text": (
                    "Supply Agreement between GreenFields Exports and Nile Foods LLC.\n"
                    "Effective Date: 2026-01-01. Total value USD 250,000.\n"
                    "Section 2.1 Payment: Buyer shall remit payment within 15 calendar days of invoice.\n"
                    "Section 4.1 Renewal: Agreement expires on 2027-01-05 unless written notice is given 60 days prior."
                ),
            }
        if step["server"] == "asana":
            return {"ok": True, "executed": False, "status": "pending_confirmation"}
        if step["server"] == "notion":
            return {"ok": False, "executed": False, "status": "not_configured", "message": "No Notion hits."}
        if step["server"] == "slack":
            return {"ok": True, "executed": False, "status": "pending_confirmation"}
        return {"ok": False, "executed": False}

    orch = ASKOrchestrator(
        search_provider=NoWebSearch(),
        fetch_provider=NoWebFetch(),
        marketplace_candidate_provider=lambda: [],
        mcp_runner=fake_mcp_runner,
    )

    contract_res = orch.run(
        ASKRunRequest(
            goal="Extract dates and obligations from Box file 99887766",
            mode=ASKMode.AUTO,
            agent_template="contract-clause-extraction",
        ),
        document_citations=[
            {
                "title": "supply_contract.docx",
                "source_type": "uploaded_document",
                "document_id": "doc-1",
                "page_number": 2,
                "location": "Section 4.1 Renewal",
                "chunk_index": 1,
                "excerpt": "Agreement expires on 2027-01-05 unless written notice is given 60 days prior.",
            }
        ],
    )
    assert contract_res.contract_tracker is not None
    ct = contract_res.contract_tracker
    assert ct["metadata"]["contract_value"] == "USD 250,000"
    assert any(item["title"].startswith("[CONTRACT DATE]") for item in ct["timeline_dates"])
    assert any("Payment" in ob["categories"] for ob in ct["obligations"])
    assert ct["asana_draft"]["status"] == "pending_confirmation"

    support_res = orch.run(
        ASKRunRequest(
            goal="What is the SLA penalty refund window?",
            mode=ASKMode.AUTO,
            agent_template="support-agent",
        )
    )
    assert support_res.support_escalation is not None
    assert support_res.support_escalation["escalated"] is True
    assert support_res.support_escalation["confidence_score"] < 0.80
    assert support_res.support_escalation["slack_status"] == "pending_confirmation"
    assert any(c["server"] == "notion" for c in mcp_calls)
    assert any(c["server"] == "slack" for c in mcp_calls)
