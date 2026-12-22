import pytest

from app.trade_ai.ask.native_grounding import (
    EvidenceFact,
    EvidenceSource,
    GroundedClaim,
    lookup_hs,
    validate_grounding,
)
from app.trade_ai.taxonomy import KEYWORD_HS_MAP


def source(id="S1", value="40", period="2025", unit="tonnes"):
    quote = f"Rice quantity: {value} {unit} in {period}."
    return EvidenceSource(source_id=id, text=quote, facts=[EvidenceFact(
        subject="Rice", field="quantity", value=value, unit=unit, period=period, quote=quote,
    )])


def claim(**updates):
    return GroundedClaim(**({"subject": "Rice", "field": "quantity", "value": "40",
                            "unit": "tonnes", "period": "2025", "citations": ["S1"]} | updates))


def test_support_requires_matching_value_scope_and_citation():
    assert validate_grounding([source()], [claim(value="40.0")]).valid
    for change in ({"value": "400"}, {"unit": "kg"}, {"period": "2024"},
                   {"subject": "Wheat"}, {"field": "price"}, {"citations": []},
                   {"citations": ["S2"]}):
        report = validate_grounding([source()], [claim(**change)])
        assert not report.valid
        assert report.claims[0].status == "unsupported"


def test_each_citation_must_support_the_claim():
    report = validate_grounding([source(), source("S2", "41", period="2024")],
                                [claim(citations=["S1", "S2"])])
    assert report.claims[0].status == "unsupported"


def test_uncited_conflicts_block_claim_but_other_periods_do_not():
    report = validate_grounding([source(), source("S2", "41")], [claim()])
    assert not report.valid
    assert report.claims[0].status == "conflicting"
    assert validate_grounding([source(), source("S2", "41", period="2024")], [claim()]).valid


@pytest.mark.parametrize("text", ["Rice quantity: 400 tonnes in 2025.",
                                 "Rice quantity: 40 kg in 2025.", "Wheat quantity: 40 tonnes in 2025."])
def test_fabricated_quote_is_rejected(text):
    record = source()
    record.text = text
    report = validate_grounding([record], [claim()])
    assert not report.valid and report.source_errors
    assert report.claims[0].status == "unsupported"


def test_fact_must_match_quote_and_units_must_accompany_number():
    record = source()
    record.text = "Rice quantity: 400 tonnes in 2025."
    record.facts[0].quote = record.text
    assert not validate_grounding([record], [claim()]).valid
    record.text = "Rice quantity: -40 tonnes in 2025."
    record.facts[0].quote = record.text
    assert not validate_grounding([record], [claim()]).valid
    record.text = "Rice quantity: 40 kg, price 20 tonnes in 2025."
    record.facts[0].quote = record.text
    assert not validate_grounding([record], [claim()]).valid


def test_text_facts_and_duplicate_source_ids():
    record = EvidenceSource(source_id="S1", text="Rice origin: India.", facts=[
        EvidenceFact(subject="Rice", field="origin", value="India", quote="Rice origin: India."),
    ])
    assertion = GroundedClaim(subject="rice", field="origin", value="india", citations=["S1"])
    assert validate_grounding([record], [assertion]).valid
    assert not validate_grounding([record, record], [assertion]).valid
    assert not validate_grounding([record], []).valid


def test_hs_lookup_only_returns_existing_codes():
    assert lookup_hs("basmati rice").entries[0].hs_code == "100630"
    assert lookup_hs("HS code: 090931").entries[0].keyword == "cumin"
    assert lookup_hs("rice and wheat").status == "ambiguous"
    assert lookup_hs("prices").status == "unknown"
    assert lookup_hs("999999").status == "unknown"
    assert lookup_hs("100631").status == "unknown"
    known = {row[1] for row in KEYWORD_HS_MAP}
    for keyword, code, _, _ in KEYWORD_HS_MAP:
        assert all(entry.hs_code in known for entry in lookup_hs(keyword).entries)
        assert code in {entry.hs_code for entry in lookup_hs(code).entries}


def test_official_rice_snapshot_preserves_edition_and_scope():
    entry = lookup_hs("100620").entries[0]
    assert entry.description == "Husked rice"
    assert entry.source_edition == "UN HS 2017"
    assert entry.source_url.endswith("/2089/100620")
    assert entry.checked_date == "2026-12-22"
    assert lookup_hs("basmati").entries[0].source_url.endswith("/2089/100630")
    assert lookup_hs("turmeric").entries[0].source_url is None
