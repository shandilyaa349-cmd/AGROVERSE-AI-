"""Persisted ASK lifecycle adapter for TinyFish async Research."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.state_machine import apply_state_transition
from app.models import AgentEvent, AskConversation, AskMessage, ResearchJob, ResearchTask
from app.trade_ai.ask.tinyfish_client import TinyFishClient, TinyFishProviderError

_TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"}
_POLL_INTERVAL_SECONDS = 8


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _event(db: Session, job: ResearchJob, event_type: str, payload: dict[str, Any]) -> None:
    latest = (
        db.query(AgentEvent)
        .filter(AgentEvent.job_id == job.id)
        .order_by(AgentEvent.seq.desc())
        .first()
    )
    db.add(
        AgentEvent(
            job_id=job.id,
            organization_id=job.organization_id,
            seq=latest.seq + 1 if latest else 1,
            event_type=event_type,
            payload_json=payload,
        )
    )


def _task(db: Session, job: ResearchJob) -> ResearchTask | None:
    return (
        db.query(ResearchTask)
        .filter(
            ResearchTask.job_id == job.id,
            ResearchTask.tool_name == "tinyfish_research",
        )
        .order_by(ResearchTask.started_at.desc())
        .first()
    )


def _transition_job(db: Session, job: ResearchJob, target: str, *, trigger: str) -> None:
    apply_state_transition(
        db,
        job,
        "status",
        target,
        workflow="ask_job",
        actor_role="worker",
        resource_type="research_job",
        resource_id=job.id,
        actor_user_id=getattr(job, "requested_by_user_id", None),
        actor_org_id=job.organization_id,
        metadata={"trigger": trigger, "provider": "tinyfish_research"},
    )


def start_tinyfish_research_job(
    db: Session,
    *,
    job: ResearchJob,
    user_id: uuid.UUID,
    role: str,
) -> bool:
    """Start a configured primary TinyFish research run; return False for local ASK fallback."""
    if (job.mode or "").lower() != "research":
        return False
    params = dict(job.query_params or {})
    extra = params.get("extra_params") or {}
    if extra.get("selected_provider") or extra.get("public_leads_only") is True:
        return False
    policy = extra.get("policy_mode", "local_only")
    settings = get_settings()
    # Remote deep research sends the full goal and may be billable. Search
    # consent alone never authorizes this separate external operation.
    if (policy == "local_only" or not settings.ASK_ALLOW_PAID_PROVIDERS
            or getattr(settings, "STAGING_OFFLINE_PROVIDERS", False)
            or extra.get("web_consent") is not True
            or extra.get("tinyfish_research_consent") is not True
            or extra.get("tinyfish_research_mode") not in {"deep", "max"}):
        return False
    client = TinyFishClient()
    # TinyFish fallback mode preserves the existing local ASK orchestration.
    # Async Research is selected only when operators explicitly choose primary.
    if not client.configured or client.mode != "primary":
        return False

    existing = params.get("tinyfish_research")
    if isinstance(existing, dict) and existing.get("state") in {"starting", "running"}:
        return True

    requested_mode = str(
        (params.get("extra_params") or {}).get("tinyfish_research_mode")
        or params.get("tinyfish_research_mode")
        or "deep"
    ).lower()
    if requested_mode not in {"deep", "max"}:
        requested_mode = "deep"

    now = _now()
    _transition_job(db, job, "running", trigger="tinyfish_start")
    job.provider_used = "tinyfish_research"
    job.started_at = job.started_at or now
    params["tinyfish_research"] = {
        "state": "starting",
        "mode": requested_mode,
        "started_at": now.isoformat(),
    }
    job.query_params = params
    task = ResearchTask(
        job_id=job.id,
        organization_id=job.organization_id,
        role_name="researcher",
        tool_name="tinyfish_research",
        status="running",
        input_json={"goal": str(params.get("goal") or "")[:4000], "mode": requested_mode},
        started_at=now,
    )
    db.add(task)
    _event(db, job, "tool_start", {"tool": "tinyfish_research", "status": "starting"})
    # Persist the guard before the non-idempotent provider POST. If the POST
    # times out ambiguously, the app must not silently create a second billable run.
    db.commit()

    try:
        response = client.start_research_async(
            query=str(params.get("goal") or "Agricultural trade research")[:10000],
            mode=requested_mode,
        )
        run_id = response.get("research_run_id")
        if not isinstance(run_id, str) or not run_id.strip():
            raise TinyFishProviderError(
                "TinyFish accepted no usable research_run_id; automatic start retry is disabled."
            )
    except Exception as exc:
        # A timeout can mean the remote run was accepted. Keep the job failed and
        # record the ambiguity without retrying the non-idempotent start request.
        now = _now()
        detail = str(exc)[:300]
        params["tinyfish_research"] = {
            **params.get("tinyfish_research", {}),
            "state": "start_error",
            "start_error": detail,
            "retry_requires_operator": True,
        }
        job.query_params = params
        _transition_job(db, job, "failed", trigger="tinyfish_start_error")
        job.error_message = "TinyFish Research could not confirm a run ID; automatic retry was prevented."
        job.completed_at = now
        task.status = "failed"
        task.error_message = job.error_message
        task.completed_at = now
        _event(db, job, "failed", {"tool": "tinyfish_research", "message": job.error_message})
        db.commit()
    else:
        params["tinyfish_research"] = {
            **params["tinyfish_research"],
            "state": "running",
            "research_run_id": run_id.strip(),
            "last_status": "QUEUED",
            "last_polled_at": None,
            "poll_errors": 0,
        }
        job.query_params = params
        task.input_json = {**task.input_json, "research_run_id": run_id.strip()}
        _event(db, job, "plan", {
            "provider": "tinyfish_research", "status": "QUEUED",
            "plan": ["Submit the research request", "Retrieve the research report and source links"],
        })
        db.commit()
    return True


def poll_tinyfish_research_job(db: Session, *, job: ResearchJob) -> bool:
    """Poll and persist one due provider update. Returns whether this is a TinyFish job."""
    params = dict(job.query_params or {})
    state = params.get("tinyfish_research")
    if not isinstance(state, dict) or not state.get("research_run_id"):
        return job.provider_used == "tinyfish_research"
    if job.status not in {"queued", "running"}:
        return True

    now = _now()
    last_polled = state.get("last_polled_at")
    if last_polled:
        try:
            elapsed = (now - datetime.fromisoformat(str(last_polled))).total_seconds()
            if elapsed < _POLL_INTERVAL_SECONDS:
                return True
        except (TypeError, ValueError):
            pass

    client = TinyFishClient()
    if not client.configured:
        # Keep the persisted run recoverable if a key is temporarily removed.
        state["poll_error"] = "TinyFish is not configured on the server."
        state["last_polled_at"] = now.isoformat()
        params["tinyfish_research"] = state
        job.query_params = params
        db.commit()
        return True

    try:
        data = client.get_research_run(str(state["research_run_id"]))
    except TinyFishProviderError as exc:
        state["last_polled_at"] = now.isoformat()
        state["poll_errors"] = int(state.get("poll_errors") or 0) + 1
        state["poll_error"] = str(exc)[:300]
        params["tinyfish_research"] = state
        job.query_params = params
        if exc.status_code in {403, 404} or state["poll_errors"] >= 8:
            _transition_job(db, job, "failed", trigger="tinyfish_poll_error")
            job.error_message = "TinyFish Research status could not be retrieved. Check provider access and run history."
            job.completed_at = now
            task = _task(db, job)
            if task:
                task.status = "failed"
                task.error_message = job.error_message
                task.completed_at = now
            _event(db, job, "failed", {"tool": "tinyfish_research", "message": job.error_message})
        db.commit()
        return True

    status_value = str(data.get("status") or "RUNNING").upper()
    old_status = str(state.get("last_status") or "").upper()
    state["last_status"] = status_value
    state["last_polled_at"] = now.isoformat()
    state["poll_errors"] = 0
    state.pop("poll_error", None)
    params["tinyfish_research"] = state
    job.query_params = params
    job.provider_used = "tinyfish_research"
    _transition_job(db, job, "running", trigger="tinyfish_poll")

    deep_result = data.get("deep_result") if isinstance(data.get("deep_result"), dict) else {}
    quick_result = data.get("quick_result") if isinstance(data.get("quick_result"), dict) else {}
    report = deep_result.get("result") or quick_result.get("answer") or ""
    raw_citations = deep_result.get("citations") or quick_result.get("citations") or []
    citations = []
    seen_urls: set[str] = set()
    for raw_url in raw_citations[:100] if isinstance(raw_citations, list) else []:
        if not isinstance(raw_url, str):
            continue
        url = raw_url.strip()
        try:
            parsed = urlparse(url)
            valid = (parsed.scheme in {"http", "https"} and parsed.hostname
                     and parsed.username is None and parsed.password is None)
        except ValueError:
            continue
        if valid and len(url) <= 2000 and url not in seen_urls:
            seen_urls.add(url)
            citations.append({
                "title": parsed.netloc[:250],
                "url": url,
                "source_type": "tinyfish_research",
                "retrieved_at": now.isoformat(),
            })

    current_summary = dict(job.result_summary or {})
    current_summary.update({
        "mode_requested": "research",
        "mode_executed": "tinyfish_research",
        "answer_markdown": str(report)[:200000],
        "search_results": [],
        "fetch_results": [],
        "citations": citations,
        "tinyfish_research": {
            "research_run_id": state["research_run_id"],
            "status": status_value,
            "termination_reason": deep_result.get("termination_reason"),
            "freshness_report": deep_result.get("freshness_report"),
            "error": data.get("error"),
        },
    })
    job.result_summary = current_summary

    if status_value in _TERMINAL:
        job.completed_at = now
        task = _task(db, job)
        if status_value == "COMPLETED" and report:
            termination = str(deep_result.get("termination_reason") or "")
            _transition_job(
                db,
                job,
                "partial" if termination == "synthesis_failed" else "completed",
                trigger="tinyfish_completed",
            )
            if task:
                task.status = "completed"
                task.output_json = {"status": status_value, "citation_count": len(citations)}
        elif status_value == "CANCELLED":
            _transition_job(db, job, "cancelled", trigger="tinyfish_cancelled")
            if task:
                task.status = "cancelled"
        else:
            _transition_job(db, job, "failed", trigger="tinyfish_failed")
            provider_error = data.get("error")
            job.error_message = (
                str(provider_error.get("message") or provider_error.get("code") or "TinyFish research failed.")[:300]
                if isinstance(provider_error, dict)
                else "TinyFish research finished without a report."
            )
            if task:
                task.status = "failed"
                task.error_message = job.error_message
        if task:
            task.completed_at = now
        state["state"] = job.status
        params["tinyfish_research"] = state
        job.query_params = params
        if job.conversation_id and report:
            db.add(AskMessage(
                conversation_id=job.conversation_id,
                organization_id=job.organization_id,
                role="assistant",
                content=str(report)[:200000],
                citations_json=citations,
                job_id=job.id,
            ))
            conversation = db.get(AskConversation, job.conversation_id)
            if conversation:
                conversation.updated_at = now
        event_type = "completed" if job.status in {"completed", "partial"} else job.status
        _event(db, job, event_type, {
            "tool": "tinyfish_research",
            "status": status_value,
            "citation_count": len(citations),
            "termination_reason": deep_result.get("termination_reason"),
        })
    elif status_value != old_status:
        # A plan starts a new attempt in the ASK UI. Status changes belong to
        # the existing attempt so its plan and earlier progress remain visible.
        _event(db, job, "tool_result", {
            "tool": "tinyfish_research", "status": status_value,
            "summary": f"Research status: {status_value}",
        })

    db.commit()
    return True
