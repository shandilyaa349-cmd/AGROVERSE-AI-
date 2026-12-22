"""Conservative grounding checks for qualified and clipped source excerpts."""

import pytest

from app.trade_ai.ask.native_grounding import (
    EvidenceFact,
    EvidenceQuery,
    EvidenceSource,
    GroundedClaim,
    answer_from_evidence,
    validate_grounding,
)


@pytest.mark.parametrize("text", [
    "Rice quantity is not 40 tonnes in 2025.",
    "It is not true that Rice quantity: 40 tonnes in 2025.",
    "Rice quantity: 40 tonnes in 2025 is unconfirmed.",
    "Estimated Rice quantity: 40 tonnes in 2025.",
    "Rice quantity: up to 40 tonnes in 2025.",
    "Rice quantity: 40 tonnes in 2025?",
])
def test_qualified_source_cannot_be_promoted_to_an_exact_fact(text):
    quote = "Rice quantity: 40 tonnes in 2025"
    if "not 40" in text or "up to" in text:
        quote = text
    source = EvidenceSource(source_id="S1", text=text, facts=[EvidenceFact(
        subject="Rice", field="quantity", value="40", unit="tonnes", period="2025", quote=quote,
    )])
    result = answer_from_evidence(EvidenceQuery(subject="Rice", field="quantity"), [source])
    assert result.status == "invalid"
    assert result.answer is None


def test_unrelated_next_sentence_does_not_invalidate_observation():
    quote = "Rice quantity: 40 tonnes in 2025."
    source = EvidenceSource(source_id="S1", text=quote + " Price is unknown.", facts=[EvidenceFact(
        subject="Rice", field="quantity", value="40", unit="tonnes", period="2025", quote=quote,
    )])
    assert answer_from_evidence(EvidenceQuery(subject="Rice", field="quantity"), [source]).status == "supported"


def test_direct_validation_rejects_oversized_input():
    source = EvidenceSource(source_id="S1", text="x" * 16001)
    claim = GroundedClaim(subject="Rice", field="quantity", value="40", citations=["S1"])
    result = validate_grounding([source], [claim])
    assert not result.valid
    assert result.source_errors
