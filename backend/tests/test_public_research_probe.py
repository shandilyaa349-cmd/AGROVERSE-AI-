from app.trade_ai.ask.orchestrator import _public_company_identity
from app.trade_ai.ask.sourcing_sources import product_evidence


def test_recipient_list_is_not_buyer_evidence():
    assert product_evidence(
        "We supply basmati rice to importers, wholesalers and distributors", "basmati rice", "buyer"
    ) is None
    assert product_evidence("We supply wheat to wholesalers and importers", "wheat", "buyer") is None
    assert product_evidence("We purchase wheat from growers", "wheat", "buyer")
    assert product_evidence("We buy wheat from growers", "wheat", "buyer")
    assert product_evidence("UAE wheat importer", "wheat", "buyer")


def test_generic_page_heading_is_not_company_identity():
    assert not _public_company_identity("Company Profile", "https://www.thejagannathtraders.com/about.html")
    assert _public_company_identity("Siemer Milling Company", "https://www.siemermilling.com/")


def test_probe_does_not_use_source_wrapper_as_global_scope():
    from datetime import UTC, datetime
    from pathlib import Path
    from runpy import run_path
    from types import SimpleNamespace

    probe = run_path(str(Path(__file__).resolve().parents[2] / "scripts/public_research_probe.py"))
    page = SimpleNamespace(
        url="https://example.com/", final_url=None, ok=True, http_status=200,
        retrieved_at=datetime(2026, 12, 22, tzinfo=UTC), metadata={"title": "Example Food Company"},
        content='<untrusted_external_data source="https://global.example/">\n'
                'Example Food Company distributes food.\n</untrusted_external_data>',
    )
    result = probe["inspect_page"](page, "food", "supplier", None, r"\bglobal\w*\b")
    assert result["scope_excerpt"] is None
    assert not result["evidence_complete_heuristic"]
