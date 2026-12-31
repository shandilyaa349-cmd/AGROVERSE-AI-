"""Tests for zero-dependency ASK step-level research checkpoints."""

from __future__ import annotations

import pytest

from app.trade_ai.ask.research_checkpoints import (
    MAX_CHECKPOINTS_PER_JOB,
    load_step_checkpoint,
    merge_preserving_checkpoints,
    save_step_checkpoint,
)


def test_save_load_and_merge_preserve_checkpoints() -> None:
    summary = save_step_checkpoint(None, "plan", {"sub_questions": ["q1", "q2"]})
    summary = save_step_checkpoint(summary, "search", {"urls": ["https://apeda.gov.in/"]})
    assert load_step_checkpoint(summary, "plan") == {"sub_questions": ["q1", "q2"]}
    assert load_step_checkpoint(summary, "search") == {"urls": ["https://apeda.gov.in/"]}
    assert load_step_checkpoint(summary, "missing") is None

    finalized = merge_preserving_checkpoints(summary, {"answer_markdown": "Final report"})
    assert finalized["answer_markdown"] == "Final report"
    assert load_step_checkpoint(finalized, "plan") == {"sub_questions": ["q1", "q2"]}
    assert load_step_checkpoint(finalized, "search") == {"urls": ["https://apeda.gov.in/"]}


def test_checkpoint_bounds_and_validation() -> None:
    with pytest.raises(ValueError, match="step_name"):
        save_step_checkpoint(None, "", {"ok": True})
    with pytest.raises(ValueError, match="128 KB"):
        save_step_checkpoint(None, "big", {"blob": "x" * 140_000})

    summary: dict = {}
    for i in range(MAX_CHECKPOINTS_PER_JOB):
        summary = save_step_checkpoint(summary, f"step_{i}", {"i": i})
    with pytest.raises(ValueError, match="maximum"):
        save_step_checkpoint(summary, "overflow", {"i": 999})
