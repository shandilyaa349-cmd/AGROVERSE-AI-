"""Deterministic company entity matching, deduplication, and freshness validation."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from .base import CompanyCandidate, EvidenceRef, VerificationState

_LEGAL_SUFFIXES = frozenset(
    {
        "inc",
        "incorporated",
        "llc",
        "llp",
        "ltd",
        "limited",
        "pvt",
        "private",
        "corp",
        "corporation",
        "co",
        "company",
        "plc",
        "gmbh",
        "ag",
        "sa",
        "bv",
        "nv",
        "srl",
        "spa",
        "pty",
        "group",
        "holdings",
    }
)

_ID_FIELDS = ("lei", "cik", "iec", "gstin", "apeda_rcmc", "registration_number")


def normalize_company_name(name: str) -> str:
    tokens = [t for t in re.findall(r"[a-z0-9]+", (name or "").casefold()) if t]
    stripped = [t for t in tokens if t not in _LEGAL_SUFFIXES]
    return " ".join(stripped or tokens)


def token_jaccard_similarity(a: str, b: str) -> float:
    sa = set(normalize_company_name(a).split())
    sb = set(normalize_company_name(b).split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _shared_identifier(a: CompanyCandidate, b: CompanyCandidate) -> str | None:
    for field in _ID_FIELDS:
        va = (getattr(a, field, None) or "").strip().upper()
        vb = (getattr(b, field, None) or "").strip().upper()
        if va and vb and va == vb:
            return f"{field}:{va}"
    for key, va in a.identifiers.items():
        vb = b.identifiers.get(key)
        if va and vb and va.strip().upper() == vb.strip().upper():
            return f"{key}:{va.strip().upper()}"
    return None


def _is_fresh(evidence: EvidenceRef, max_age_days: int = 30) -> bool:
    try:
        dt = datetime.fromisoformat(evidence.retrieved_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return (datetime.now(UTC) - dt).days <= max_age_days
    except ValueError:
        return False


def _merge_candidates(base: CompanyCandidate, incoming: CompanyCandidate) -> CompanyCandidate:
    state_rank: dict[VerificationState, int] = {
        "verified": 3,
        "estimated": 2,
        "unverified": 1,
        "unavailable": 0,
    }
    if state_rank.get(incoming.verification_state, 0) > state_rank.get(base.verification_state, 0):
        base.verification_state = incoming.verification_state
    for field in ("country", "jurisdiction", "registration_number", "lei", "cik", "iec", "gstin", "apeda_rcmc", "website", "address", "entity_status", "role_hint"):
        if not getattr(base, field, None) and getattr(incoming, field, None):
            setattr(base, field, getattr(incoming, field))
    if incoming.source_type == "internal":
        base.source_type = "internal"
    for k, v in incoming.identifiers.items():
        if k not in base.identifiers and v:
            base.identifiers[k] = v
    seen_emails = {e.lower() for e in base.public_emails}
    for e in incoming.public_emails:
        if e.lower() not in seen_emails:
            base.public_emails.append(e)
            seen_emails.add(e.lower())
    seen_phones = set(base.public_phones)
    for p in incoming.public_phones:
        if p not in seen_phones:
            base.public_phones.append(p)
            seen_phones.add(p)
    seen_comm = {c.lower() for c in base.commodities}
    for c in incoming.commodities:
        if c.lower() not in seen_comm:
            base.commodities.append(c)
            seen_comm.add(c.lower())
    seen_ev = {(ev.source_id, ev.url) for ev in base.evidence}
    for ev in incoming.evidence:
        if (ev.source_id, ev.url) not in seen_ev:
            base.evidence.append(ev)
            seen_ev.add((ev.source_id, ev.url))
    return base


def compute_confidence(candidate: CompanyCandidate, max_age_days: int = 30) -> float:
    score = 0.0
    if candidate.verification_state == "verified":
        score += 45.0
    elif candidate.verification_state == "estimated":
        score += 25.0
    elif candidate.verification_state == "unverified":
        score += 10.0

    id_count = len(candidate.identifiers) + sum(
        1 for f in ("lei", "cik", "iec", "gstin", "apeda_rcmc", "registration_number") if getattr(candidate, f, None)
    )
    score += min(25.0, id_count * 8.0)

    distinct_sources = {ev.source_id for ev in candidate.evidence if ev.url}
    score += min(20.0, len(distinct_sources) * 10.0)

    if any(_is_fresh(ev, max_age_days=max_age_days) for ev in candidate.evidence):
        score += 10.0
    return round(min(100.0, score), 2)


def deduplicate_and_match(
    candidates: list[CompanyCandidate],
    *,
    similarity_threshold: float = 0.85,
    max_age_days: int = 30,
) -> tuple[list[CompanyCandidate], list[dict[str, Any]]]:
    """Merge duplicate company records by exact identifier or normalized name + country."""
    clusters: list[CompanyCandidate] = []
    match_log: list[dict[str, Any]] = []

    for cand in candidates:
        if not cand.name.strip():
            continue
        matched_idx: int | None = None
        match_reason = ""
        for idx, existing in enumerate(clusters):
            shared_id = _shared_identifier(existing, cand)
            if shared_id:
                matched_idx = idx
                match_reason = f"exact_identifier:{shared_id}"
                break
            same_country = (
                not existing.country
                or not cand.country
                or existing.country.upper() == cand.country.upper()
            )
            if same_country:
                sim = token_jaccard_similarity(existing.name, cand.name)
                if sim >= similarity_threshold:
                    matched_idx = idx
                    match_reason = f"name_similarity:{sim:.2f}"
                    break
        if matched_idx is not None:
            _merge_candidates(clusters[matched_idx], cand)
            match_log.append(
                {
                    "merged_name": cand.name,
                    "into_name": clusters[matched_idx].name,
                    "reason": match_reason,
                }
            )
        else:
            clusters.append(cand)

    for cluster in clusters:
        cluster.confidence_score = compute_confidence(cluster, max_age_days=max_age_days)

    clusters.sort(key=lambda c: c.confidence_score, reverse=True)
    return clusters, match_log
