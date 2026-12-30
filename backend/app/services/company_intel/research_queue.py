"""Tenant-isolated background company research queue with optional local Ollama synthesis."""

from __future__ import annotations

import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import get_settings

from .entity_matching import deduplicate_and_match
from .registry import get_intel_provider_registry
from .scoring import score_lead


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class ResearchJob:
    job_id: str
    org_id: str
    user_id: str
    query: str
    country: str | None
    commodities: list[str]
    status: str = "queued"  # queued | running | completed | failed
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    lead_scores: list[dict[str, Any]] = field(default_factory=list)
    provider_results: list[dict[str, Any]] = field(default_factory=list)
    ai_summary: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ResearchJobQueue:
    """In-memory tenant-scoped background queue for autonomous company research jobs."""

    def __init__(self, max_jobs: int = 200) -> None:
        self._jobs: dict[str, ResearchJob] = {}
        self._lock = threading.Lock()
        self._max_jobs = max_jobs

    def enqueue(
        self,
        *,
        org_id: str,
        user_id: str,
        query: str,
        country: str | None = None,
        commodities: list[str] | None = None,
        provider_ids: list[str] | None = None,
        use_ollama_summary: bool = True,
        run_sync: bool = False,
    ) -> ResearchJob:
        job = ResearchJob(
            job_id=str(uuid.uuid4()),
            org_id=org_id,
            user_id=user_id,
            query=query.strip(),
            country=country.strip().upper() if country else None,
            commodities=list(commodities or []),
        )
        with self._lock:
            self._jobs[job.job_id] = job
            while len(self._jobs) > self._max_jobs:
                oldest = next(iter(self._jobs))
                del self._jobs[oldest]

        if run_sync:
            self._execute(job.job_id, provider_ids=provider_ids, use_ollama_summary=use_ollama_summary)
        else:
            t = threading.Thread(
                target=self._execute,
                kwargs={
                    "job_id": job.job_id,
                    "provider_ids": provider_ids,
                    "use_ollama_summary": use_ollama_summary,
                },
                daemon=True,
                name=f"company-research-{job.job_id[:8]}",
            )
            t.start()
        return self.get_for_org(job.job_id, org_id) or job

    def get_for_org(self, job_id: str, org_id: str) -> ResearchJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.org_id != org_id:
                return None
            return job

    def list_for_org(self, org_id: str, limit: int = 25) -> list[ResearchJob]:
        with self._lock:
            items = [j for j in self._jobs.values() if j.org_id == org_id]
        items.sort(key=lambda j: j.created_at, reverse=True)
        return items[: max(1, min(limit, 100))]

    def _synthesize_with_ollama(self, query: str, candidates: list[dict[str, Any]]) -> dict[str, Any]:
        settings = get_settings()
        base_url = str(getattr(settings, "OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
        model = str(getattr(settings, "OLLAMA_MODEL", "llama3.2:3b")).strip()
        if not candidates:
            return {
                "status": "unavailable",
                "provider": "ollama",
                "model": model,
                "summary": "No grounded external candidates found to summarize.",
            }
        # Only pass verified/public evidence facts to prevent hallucination.
        evidence_lines = [
            f"- {c['name']} ({c.get('country') or 'unknown'}) [state={c['verification_state']}, confidence={c['confidence_score']}]"
            for c in candidates[:8]
        ]
        prompt = (
            "Summarize ONLY the retrieved agricultural company registry facts below in 2-3 concise sentences. "
            "Do NOT invent emails, phone numbers, trade volumes, or claims not listed.\n"
            f"Query: {query}\n"
            + "\n".join(evidence_lines)
        )
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(
                    f"{base_url}/api/generate",
                    json={"model": model, "prompt": prompt, "stream": False},
                )
            if resp.status_code != 200:
                return {
                    "status": "unavailable",
                    "provider": "ollama",
                    "model": model,
                    "summary": f"Local Ollama returned HTTP {resp.status_code}.",
                }
            text = str(resp.json().get("response") or "").strip()
            return {
                "status": "estimated" if text else "unavailable",
                "provider": "ollama",
                "model": model,
                "summary": text or "Empty Ollama response.",
            }
        except Exception as exc:
            return {
                "status": "unavailable",
                "provider": "ollama",
                "model": model,
                "summary": f"Local Ollama not reachable ({type(exc).__name__}); raw evidence attached above.",
            }

    def _execute(
        self,
        job_id: str,
        *,
        provider_ids: list[str] | None = None,
        use_ollama_summary: bool = True,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job.status = "running"
            job.updated_at = _now_iso()
            query = job.query
            country = job.country
            commodities = list(job.commodities)

        try:
            registry = get_intel_provider_registry()
            raw_results = registry.search_with_fallback(
                query,
                country=country,
                limit=10,
                provider_ids=provider_ids,
            )
            all_candidates = [c for r in raw_results for c in r.candidates]
            merged, _ = deduplicate_and_match(all_candidates)
            scores = [
                score_lead(
                    c,
                    target_commodities=commodities,
                    target_countries=[country] if country else None,
                )
                for c in merged
            ]
            merged_dicts = [c.to_dict() for c in merged]
            summary = (
                self._synthesize_with_ollama(query, merged_dicts)
                if use_ollama_summary
                else {"status": "unavailable", "provider": "disabled", "summary": "AI summary disabled for this job."}
            )
            with self._lock:
                job.status = "completed"
                job.updated_at = _now_iso()
                job.candidates = merged_dicts
                job.lead_scores = scores
                job.provider_results = [
                    {
                        "provider_id": r.provider_id,
                        "status": r.status,
                        "count": len(r.candidates),
                        "message": r.message,
                        "from_cache": r.from_cache,
                    }
                    for r in raw_results
                ]
                job.ai_summary = summary
        except Exception as exc:
            with self._lock:
                job.status = "failed"
                job.updated_at = _now_iso()
                job.error = f"{type(exc).__name__}: {exc}"


_default_queue = ResearchJobQueue()


def get_research_queue() -> ResearchJobQueue:
    return _default_queue
