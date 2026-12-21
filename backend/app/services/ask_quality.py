"""Deterministic evidence checks for triage, not factual verification."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

VERSION = "claim-evidence-v1"
_STOP = set("the and for with from that this are was were has have into will may can its a an in to of is on by as or".split())
_WORDS = re.compile(r"[^\W_]+", re.UNICODE)
_LINK = re.compile(r"\[[^\]]+\]\((https?://[^\s)]+)\)")
_BARE_URL = re.compile(r"https?://[^\s)<>]+")
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")
_NEGATION = re.compile(r"\b(?:not|never|no|without|cannot|isn't|doesn't|wasn't)\b", re.I)
_ENTITY = re.compile(r"\b[A-Z][A-Za-z0-9&-]{2,}\b")


def validate_generated_citations(answer: str, source_urls: set[str], document_numbers: set[int]) -> tuple[str, int]:
    """Remove fabricated Markdown links and unknown document references from final answers."""
    removed = 0

    def check_link(match: re.Match[str]) -> str:
        nonlocal removed
        if match.group(1) in source_urls and _url(match.group(1)):
            return match.group(0)
        removed += 1
        return match.group(0).split("](", 1)[0][1:]

    answer = _LINK.sub(check_link, answer)

    def check_url(match: re.Match[str]) -> str:
        nonlocal removed
        url = match.group(0).rstrip(".,;:!?")
        if url in source_urls and _url(url):
            return match.group(0)
        removed += 1
        return "[unrecognized source removed]" + match.group(0)[len(url):]

    answer = _BARE_URL.sub(check_url, answer)

    def check_number(match: re.Match[str]) -> str:
        nonlocal removed
        if int(match.group(1)) in document_numbers:
            return match.group(0)
        removed += 1
        return ""

    return re.sub(r"\[(\d+)\](?!\()", check_number, answer), removed


def _terms(text: str) -> set[str]:
    return {w.lower() for w in _WORDS.findall(text) if len(w) > 2} - _STOP


def _url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        return value if (parsed.scheme in {"http", "https"} and parsed.hostname
                         and parsed.username is None and parsed.password is None) else ""
    except ValueError:
        return ""


def _date(value: object) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    except (TypeError, ValueError):
        return None


def _claim_excerpt(claim: str, excerpt: str) -> str:
    terms = _terms(claim)
    parts = re.split(r"\n|(?<=[.!?])\s+(?=[A-Z])", excerpt)
    return max(parts, key=lambda part: len(terms & _terms(part)), default="")


def _ordered_support(claim: str, excerpt: str) -> bool:
    # Preserve direction and order. A shared bag of words cannot establish
    # who exported to whom.
    fillers = {"a", "an", "the", "is", "are", "was", "were"}
    wanted = [w.casefold() for w in _WORDS.findall(claim) if w.casefold() not in fillers]
    available = iter(w.casefold() for w in _WORDS.findall(excerpt))
    return bool(wanted) and all(any(word == candidate for candidate in available) for word in wanted)


def evaluate_answer(answer: str, sources: list[dict], *, now: datetime | None = None) -> dict:
    """Check explicit citations against supplied excerpts without fetching or calling a model."""
    now = now or datetime.now(timezone.utc)
    by_url = {_url(str(s.get("url") or "")): s for s in sources if _url(str(s.get("url") or ""))}
    by_number = {int(n): s for s in sources for n in s.get("citation_numbers", []) if str(n).isdigit()}
    counts = {"claims": 0, "cited": 0, "supported": 0, "unsupported": 0, "stale": 0, "conflicts": 0}
    flags: list[dict] = []
    for line in answer.splitlines()[:300]:
        line = re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", line).strip()
        if not line or line.startswith(("#", "|", chr(96) * 3)):
            continue
        for claim in re.split(r"(?<=[.!?])\s+(?=[A-Z])", line):
            plain = _LINK.sub("", re.sub(r"\[\d+\]", "", claim))
            if len(_terms(plain)) < 3 or plain.endswith("?"):
                continue
            if re.search(r"\b(?:cannot verify|not enough evidence|no (?:data|evidence|source)|unknown|please provide)\b", plain, re.I):
                continue
            refs = [by_number[int(n)] for n in re.findall(r"\[(\d+)\]", claim) if int(n) in by_number]
            refs += [by_url[u] for u in _LINK.findall(claim) if u in by_url]
            counts["claims"] += 1
            counts["cited"] += int(bool(refs))
            supported = stale = conflict = False
            conflict_reason = ""
            terms = _terms(plain)
            numbers = set(_NUMBER.findall(plain))
            for source in refs:
                if source.get("evidence_level") == "search_snippet":
                    continue
                excerpt = _claim_excerpt(plain, str(source.get("excerpt") or ""))
                overlap = len(terms & _terms(excerpt))
                if overlap < 2 or overlap / max(1, len(terms)) < 0.35:
                    continue
                entities = {word.casefold() for word in _ENTITY.findall(plain)} - {
                    "the", "this", "that", "these", "according", "source", "however",
                }
                if not entities.issubset(_terms(excerpt)):
                    conflict = True
                    conflict_reason = "entity_mismatch"
                    continue
                if numbers and not numbers.issubset(set(_NUMBER.findall(excerpt))):
                    conflict = True
                    conflict_reason = "numeric_mismatch"
                    continue
                if bool(_NEGATION.search(plain)) != bool(_NEGATION.search(excerpt)):
                    conflict = True
                    conflict_reason = "negation_mismatch"
                    continue
                if not _ordered_support(plain, excerpt):
                    continue
                supported = True
                dated = _date(source.get("published_at"))
                retrieved = _date(source.get("retrieved_at"))
                if retrieved and now - retrieved > timedelta(days=365):
                    stale = True
                if dated and now - dated > timedelta(days=365):
                    stale = True
            counts["supported" if supported else "unsupported"] += 1
            counts["stale"] += int(stale)
            counts["conflicts"] += int(conflict)
            if (not supported or stale or conflict) and len(flags) < 30:
                flags.append({"claim_index": counts["claims"], "reason": (
                    conflict_reason if conflict else "stale_evidence" if stale else
                    "unmatched_citation" if refs else "missing_citation"
                )})
    total = counts["claims"]
    return {"version": VERSION, **counts, "citation_coverage": round(counts["cited"] / total, 3) if total else None,
            "support_rate": round(counts["supported"] / total, 3) if total else None, "flags": flags,
            "review_required": bool(not total or counts["unsupported"] or counts["stale"] or counts["conflicts"])}
