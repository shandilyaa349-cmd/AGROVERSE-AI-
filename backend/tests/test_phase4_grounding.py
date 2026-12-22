import json

import pytest

from app.trade_ai.ask.native_grounding import (
    EvidenceFact,
    EvidenceQuery,
    EvidenceSource,
    answer_from_evidence,
    derive_from_evidence,
    grounded_prompt,
    unsupported_literals,
)


def record(source_id="S1", value="12", period="2025"):
    quote = f"Barley stock: {value} tonnes in {period}."
    return EvidenceSource(source_id=source_id, text=quote, facts=[
        EvidenceFact(subject="Barley", field="stock", value=value, unit="tonnes", period=period, quote=quote)
    ])


def test_scoped_answer_keeps_citations_and_prompt_data_separate():
    result = answer_from_evidence(EvidenceQuery(subject="barley", field="stock", period="2025"),
                                  [record(), record("S2", "12.0"), record("S3", "19", "2024")])
    assert result.status == "supported"
    assert result.claim.citations == ["S1", "S2"]
    assert "[S3]" not in result.answer
    messages = grounded_prompt(result)
    assert json.loads(messages[1]["content"])["period"] == "2025"
    assert "19" not in messages[1]["content"]


@pytest.mark.parametrize("sources, expected", [
    ([record(), record("S2", "13")], "conflicting"),
    ([record(), record("S2", "12", "2024")], "conflicting"),
    ([record(), record()], "invalid"),
    ([], "unavailable"),
])
def test_abstains_on_conflict_ambiguity_duplicates_and_missing(sources, expected):
    result = answer_from_evidence(EvidenceQuery(subject="Barley", field="stock"), sources)
    assert result.status == expected
    assert result.answer is None
    with pytest.raises(ValueError):
        grounded_prompt(result)


def test_invalid_quote_and_bounds_fail_closed():
    source = record()
    source.text = "Barley stock: 99 tonnes in 2025."
    query = EvidenceQuery(subject="Barley", field="stock")
    assert answer_from_evidence(query, [source]).status == "invalid"
    assert answer_from_evidence(query, [record()] * 65).status == "limit"


@pytest.mark.parametrize("answer,evidence,expected", [
    ("1,200 kg", "200 kg", ["measurement"]),
    ("12%", "12 tonnes", ["measurement"]),
    ("USD 24.50", "USD 24.50.", []),
    ("https://example.org.", "See https://example.org.", []),
    ("40 tonnes", "140 tonnes", ["measurement"]),
])
def test_literal_boundaries(answer, evidence, expected):
    assert unsupported_literals(answer, evidence) == expected


def test_derived_answer_uses_scoped_records_and_preserves_citations():
    sources = []
    for source_id, field, value in [("A", "total", "80"), ("B", "reserved", "7")]:
        quote = f"Lot 9 {field}: {value} kg in June."
        sources.append(EvidenceSource(source_id=source_id, text=quote, facts=[
            EvidenceFact(subject="Lot 9", field=field, value=value, unit="kg", period="June", quote=quote)
        ]))
    total = EvidenceQuery(subject="Lot 9", field="total", unit="kg", period="June")
    part = EvidenceQuery(subject="Lot 9", field="reserved", unit="kg", period="June")
    result = derive_from_evidence("share_percent", total, part, sources)
    assert (result.status, result.value, result.citations) == ("supported", "8.75", ["A", "B"])
    assert derive_from_evidence("remainder", total, part, sources).value == "73"
    assert derive_from_evidence("remainder", total, part.model_copy(update={"period": "July"}),
                                sources).status == "invalid"
