"""Zero-dependency step-level checkpoint helper for ASK research jobs.

Stores keyed, bounded step outputs inside `ResearchJob.result_summary["checkpoints"]`
using the existing PostgreSQL transaction (no LangGraph or extra tables required).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

MAX_CHECKPOINTS_PER_JOB = 32
MAX_CHECKPOINT_BYTES = 128_000


def save_step_checkpoint(
    result_summary: dict[str, Any] | None,
    step_name: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Return a new `result_summary` dict with the named step checkpoint recorded."""
    cleaned_step = (step_name or "").strip()
    if not cleaned_step or len(cleaned_step) > 80:
        raise ValueError("Checkpoint step_name must be 1..80 characters.")
    if not isinstance(payload, dict):
        raise ValueError("Checkpoint payload must be a JSON-serializable dict.")
    serialized = json.dumps(payload, default=str)
    if len(serialized.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Checkpoint payload exceeds 128 KB limit.")

    summary = dict(result_summary or {})
    checkpoints = dict(summary.get("checkpoints") or {})
    if cleaned_step not in checkpoints and len(checkpoints) >= MAX_CHECKPOINTS_PER_JOB:
        raise ValueError(f"Job exceeded maximum of {MAX_CHECKPOINTS_PER_JOB} checkpoints.")
    checkpoints[cleaned_step] = {
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "data": json.loads(serialized),
    }
    summary["checkpoints"] = checkpoints
    return summary


def load_step_checkpoint(
    result_summary: dict[str, Any] | None,
    step_name: str,
) -> dict[str, Any] | None:
    """Return the saved dict payload for `step_name`, or `None` if absent."""
    if not isinstance(result_summary, dict):
        return None
    checkpoints = result_summary.get("checkpoints")
    if not isinstance(checkpoints, dict):
        return None
    entry = checkpoints.get(step_name)
    if not isinstance(entry, dict):
        return None
    data = entry.get("data")
    return dict(data) if isinstance(data, dict) else None


def merge_preserving_checkpoints(
    existing_summary: dict[str, Any] | None,
    final_summary: dict[str, Any],
) -> dict[str, Any]:
    """Merge finalized job summary fields without wiping mid-run `checkpoints`."""
    merged = dict(final_summary)
    if isinstance(existing_summary, dict) and isinstance(existing_summary.get("checkpoints"), dict):
        if "checkpoints" not in merged:
            merged["checkpoints"] = existing_summary["checkpoints"]
    return merged
