"""Bounded, evidence-based marketplace recommendations. No external provider calls."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from sqlalchemy import or_

from app.core.database import set_rls_context
from app.models import (
    RFQ,
    Company,
    Membership,
    Product,
    SourcingFeedback,
    SourcingPreference,
    SourcingSearch,
    User,
)
from app.services.marketplace_quality import IDENTITY_TYPES, normalize_country, public_trust
from app.services.notifications import notify_user
from app.services.workspace_policy import permits

WEIGHTS = {"commodity": 35, "location": 20, "quantity": 20, "specification": 15, "verification": 10, "price": 10}
MASS = {"kg": Decimal("1"), "mt": Decimal("1000"), "g": Decimal("0.001"), "lb": Decimal("0.45359237")}
CANDIDATE_LIMIT = 500


def public_evidence(state):
    evidence = []
    for claim in state.get("claims", []):
        if claim["type"] not in IDENTITY_TYPES:
            continue
        url = claim.get("source_url")
        try:
            parsed = urlsplit(url or "")
            safe_url = url if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password else None
        except ValueError:
            safe_url = None
        evidence.append({"scope": claim["scope"], "status": claim["status"],
                         "checked_at": claim["checked_at"], "source_url": safe_url})
    return evidence


def country(value):
    try:
        return normalize_country(value) if value else ""
    except (ValueError, AttributeError):
        return ""


def mass(value, unit):
    try:
        return Decimal(str(value)) * MASS[unit.lower()] if value is not None and unit.lower() in MASS else None
    except (InvalidOperation, AttributeError):
        return None


def explain(criteria: dict, facts: dict) -> dict:
    """Unknowns earn no points. Explicit conflicts make a candidate ineligible."""
    weights = {**WEIGHTS, **(criteria.get("weights") or {})}
    factors = []

    def add(key, requested, state, reason):
        if requested:
            factors.append({"factor": key, "state": state, "reason": reason, "weight": weights[key]})

    category, hs, keyword = criteria.get("category"), criteria.get("hs_code"), criteria.get("keyword")
    checks = []
    if category:
        value = facts.get("category")
        checks.append(None if not value else value == category)
    if hs:
        value = facts.get("hs_code")
        checks.append(None if not value else value.startswith(hs))
    if keyword:
        value = facts.get("name", "")
        checks.append(None if not value else all(token in value.casefold() for token in keyword.casefold().split()))
    state = "conflict" if False in checks else "unknown" if None in checks else "match"
    add("commodity", bool(checks), state, "Declared commodity, HS code or title " + state + ".")

    locations = []
    if criteria.get("origin"):
        value = country(facts.get("origin"))
        locations.append(None if not value else value == criteria["origin"])
    if criteria.get("destination"):
        dests = [country(v) for v in facts.get("destinations", [])]
        global_market = any(str(v).upper() in {"GLOBAL", "WLD"} for v in facts.get("destinations", []))
        locations.append(True if global_market else None if not any(dests) else criteria["destination"] in dests)
    state = "conflict" if False in locations else "unknown" if None in locations else "match"
    location_label = "Registered buyer country" if facts.get("buyer_country") else "Declared trade locations"
    add("location", bool(locations), state, location_label + " " + state + ".")

    if criteria.get("quantity"):
        wanted = mass(criteria["quantity"], criteria.get("unit", ""))
        actual = mass(facts.get("moq"), facts.get("unit", ""))
        state = "unknown" if wanted is None or actual is None else "match" if actual <= wanted else "conflict"
        add("quantity", True, state, "Listed MOQ fits the requested quantity." if state == "match"
            else "MOQ exceeds the requested quantity." if state == "conflict" else "Comparable MOQ is unavailable.")
    if criteria.get("specifications"):
        text = " ".join(str(facts.get(k) or "") for k in ("name", "specifications")).casefold().strip()
        wanted = criteria["specifications"].casefold().strip()
        state = "match" if wanted in text else "unknown"
        add("specification", True, state, "Requested text appears in the listing." if state == "match"
            else "Specification needs confirmation.")
    if criteria.get("require_verified") or criteria.get("prefer_verified", True):
        state = "match" if facts.get("verified") else "unknown"
        add("verification", True, state, "Current reviewed identity evidence." if state == "match"
            else "Current reviewed identity evidence is unavailable.")
    if criteria.get("max_price") or criteria.get("currency"):
        currency = criteria.get("currency")
        price = facts.get("price")
        upper = facts.get("price_max")
        # Listing prices are indicative USD. Compare only the same declared unit.
        comparable = price is not None and currency == "USD" and facts.get("unit", "").lower() == criteria.get("unit", "").lower()
        state = "unknown"
        if comparable:
            ceiling = Decimal(str(criteria["max_price"])) if criteria.get("max_price") else None
            if ceiling is None:
                state = "match"
            elif Decimal(str(price)) > ceiling:
                state = "conflict"
            elif upper is not None and Decimal(str(upper)) <= ceiling:
                state = "match"
        add("price", True, state, "Indicative same-unit USD price " + state + "." if comparable
            else "Comparable price or price basis is unavailable.")

    total = sum(f["weight"] for f in factors)
    matched = sum(f["weight"] for f in factors if f["state"] == "match")
    known = sum(f["weight"] for f in factors if f["state"] != "unknown")
    eligible = not any(f["state"] == "conflict" for f in factors if f["factor"] != "verification")
    if criteria.get("require_verified") and not facts.get("verified"):
        eligible = False
    return {"eligible": eligible, "score": round(100 * matched / total) if total else None,
            "coverage": round(100 * known / total) if total else 0, "factors": factors}


@contextmanager
def public_projection(db):
    """Temporarily read only explicitly filtered public marketplace projections."""
    previous = dict(db.info.get("rls_ctx") or {})
    set_rls_context(db, bypass=True)
    try:
        yield
    finally:
        set_rls_context(db, user_id=previous.get("uid"), org_id=previous.get("oid"),
                        role=previous.get("role", "anonymous"), bypass=previous.get("bypass") == "true")


def recommendations(db, org_id, user_id, kind, criteria, *, offset=0, limit=20, only_ids=None):
    pref = db.get(SourcingPreference, (org_id, user_id))
    feedback = {} if pref and not pref.feedback_enabled else {
        str(row.target_id): row.decision for row in db.query(SourcingFeedback).filter_by(
            organization_id=org_id, user_id=user_id, kind=kind).all()}
    rows = []
    with public_projection(db):
        include_demo = criteria.get("include_demo", False)
        if kind in {"products", "suppliers"}:
            q = db.query(Product, Company).join(Company, Product.company_id == Company.id).filter(
                Product.moderation_status == "approved", Company.moderation_status == "approved",
                Product.organization_id != org_id, Company.organization_id != org_id,
                Company.company_type.in_(["supplier", "both"]), Product.availability_status != "out_of_stock")
            if not include_demo:
                q = q.filter(Product.is_demo.is_(False), Company.is_demo.is_(False))
            if criteria.get("category"):
                q = q.filter(Product.category_slug == criteria["category"])
            if criteria.get("hs_code"):
                q = q.filter(Product.hs_code.startswith(criteria["hs_code"]))
            if criteria.get("keyword"):
                q = q.filter(*(Product.title.icontains(token, autoescape=True) for token in criteria["keyword"].split()[:8]))
            pairs = q.order_by(Product.updated_at.desc(), Product.id).limit(CANDIDATE_LIMIT + 1).all()
            truncated = len(pairs) > CANDIDATE_LIMIT
            pairs = pairs[:CANDIDATE_LIMIT]
            trust = public_trust(db, list({c.id for _, c in pairs}))
            for p, c in pairs:
                key = c.id if kind == "suppliers" else p.id
                state = trust.get(c.id, {})
                claims = [x for x in state.get("claims", []) if x["status"] == "verified" and x["type"] in IDENTITY_TYPES]
                verified = state.get("status") == "verified"
                facts = {"name": p.title, "category": p.category_slug, "hs_code": p.hs_code,
                         "origin": p.origin_country, "destinations": p.destination_markets or [],
                         "moq": p.moq, "unit": p.unit, "specifications": " ".join(filter(None, [p.variety_grade, p.description])),
                         "price": p.price_min_usd, "price_max": p.price_max_usd, "verified": verified}
                rows.append({"id": str(key), "product_id": str(p.id), "title": c.display_name if kind == "suppliers" else p.title,
                             "subtitle": p.title if kind == "suppliers" else c.display_name,
                             "href": f"/companies/{key}" if kind == "suppliers" else f"/products/{key}",
                             "updated_at": p.updated_at, "verification_checked_at": max((x["checked_at"] for x in claims), default=None),
                             "evidence": public_evidence(state),
                             "verification": state.get("status", "unverified"), "is_demo": p.is_demo or c.is_demo,
                             "details": {"origin": p.origin_country, "moq": str(p.moq), "unit": p.unit,
                                         "price": str(p.price_min_usd) if p.price_min_usd is not None else None,
                                         "currency": "USD", "specifications": p.variety_grade},
                             "_facts": facts})
        elif kind == "buyers":
            q = db.query(Company).filter(Company.moderation_status == "approved", Company.organization_id != org_id,
                                         Company.company_type.in_(["buyer", "both"]))
            if not include_demo:
                q = q.filter(Company.is_demo.is_(False))
            if criteria.get("category"):
                q = q.filter(Company.primary_categories.contains([criteria["category"]]))
            if criteria.get("keyword"):
                q = q.filter(*(Company.display_name.icontains(token, autoescape=True) for token in criteria["keyword"].split()[:8]))
            companies = q.order_by(Company.updated_at.desc(), Company.id).limit(CANDIDATE_LIMIT + 1).all()
            truncated = len(companies) > CANDIDATE_LIMIT
            companies = companies[:CANDIDATE_LIMIT]
            trust = public_trust(db, [c.id for c in companies])
            for c in companies:
                state = trust.get(c.id, {})
                claims = [x for x in state.get("claims", []) if x["status"] == "verified" and x["type"] in IDENTITY_TYPES]
                rows.append({"id": str(c.id), "title": c.display_name, "subtitle": "Registered buyer profile",
                             "href": f"/companies/{c.id}", "updated_at": c.updated_at,
                             "verification_checked_at": max((x["checked_at"] for x in claims), default=None),
                             "evidence": public_evidence(state),
                             "verification": state.get("status", "unverified"), "is_demo": c.is_demo,
                             "details": {"country": c.country, "categories": c.primary_categories},
                             "_facts": {"name": c.display_name, "category": criteria.get("category") if criteria.get("category") in (c.primary_categories or []) else None,
                                        "destinations": [c.country], "buyer_country": True,
                                        "verified": state.get("status") == "verified"}})
        else:
            q = db.query(RFQ).filter(RFQ.is_public_to_suppliers.is_(True), RFQ.buyer_org_id != org_id,
                                     RFQ.status == "open", or_(RFQ.delivery_date.is_(None), RFQ.delivery_date >= datetime.now(UTC).date()))
            if not include_demo:
                q = q.filter(RFQ.is_demo.is_(False))
            if criteria.get("category"):
                q = q.filter(RFQ.category_slug == criteria["category"])
            if criteria.get("hs_code"):
                q = q.filter(RFQ.hs_code.startswith(criteria["hs_code"]))
            if criteria.get("keyword"):
                q = q.filter(*(RFQ.title.icontains(token, autoescape=True) for token in criteria["keyword"].split()[:8]))
            rfqs = q.order_by(RFQ.created_at.desc(), RFQ.id).limit(CANDIDATE_LIMIT + 1).all()
            truncated = len(rfqs) > CANDIDATE_LIMIT
            rfqs = rfqs[:CANDIDATE_LIMIT]
            companies = db.query(Company).filter(Company.organization_id.in_({r.buyer_org_id for r in rfqs}),
                                                  Company.moderation_status == "approved").all() if rfqs else []
            trust = public_trust(db, [c.id for c in companies])
            by_org = {c.organization_id: trust.get(c.id, {}) for c in companies}
            for r in rfqs:
                state = by_org.get(r.buyer_org_id, {})
                claims = [x for x in state.get("claims", []) if x["status"] == "verified" and x["type"] in IDENTITY_TYPES]
                rows.append({"id": str(r.id), "title": r.title, "subtitle": "Public RFQ",
                             "href": f"/rfqs/{r.id}?public=1", "updated_at": r.updated_at, "verification": state.get("status", "not assessed"),
                             "verification_checked_at": max((x["checked_at"] for x in claims), default=None), "is_demo": r.is_demo,
                             "evidence": public_evidence(state),
                             "details": {"destination": r.destination_country, "quantity": str(r.quantity), "unit": r.unit,
                                         "delivery_date": r.delivery_date},
                             "_facts": {"name": r.title, "category": r.category_slug, "hs_code": r.hs_code,
                                        "origin": r.origin_country_preference, "destinations": [r.destination_country],
                                        "specifications": r.description, "verified": state.get("status") == "verified"}})
    result = {}
    for row in rows:
        if only_ids is not None and row["id"] not in only_ids:
            continue
        decision = feedback.get(row["id"])
        if decision == "hidden":
            continue
        match = explain(criteria, row.pop("_facts"))
        if not match["eligible"]:
            continue
        row["match"] = match
        row["feedback"] = decision
        previous = result.get(row["id"])
        if not previous or (match["score"] or 0) > (previous["match"]["score"] or 0):
            result[row["id"]] = row
    ranked = sorted(result.values(), key=ranking_key, reverse=True)
    return {"items": ranked[offset:offset + limit], "total": len(ranked), "candidate_limit": CANDIDATE_LIMIT,
            "truncated": truncated, "checked_at": datetime.now(UTC)}


def ranking_key(row):
    return (row.get("feedback") == "useful", row.get("feedback") != "not_useful",
            row["match"]["score"] or 0, row["match"]["coverage"], str(row["updated_at"]), row["id"])


def run_due_sourcing_searches(db, limit=10):
    """Run bounded local searches under row locks, notifying each owner only once per new ID."""
    now = datetime.now(UTC)
    set_rls_context(db, role="sourcing_scheduler", bypass=True)
    searches = (db.query(SourcingSearch).filter(SourcingSearch.paused.is_(False), SourcingSearch.next_run_at <= now)
                .order_by(SourcingSearch.next_run_at).with_for_update(skip_locked=True).limit(limit).all())
    count = 0
    for search in searches:
        member = db.query(Membership).join(User, Membership.user_id == User.id).filter(
            Membership.organization_id == search.organization_id, Membership.user_id == search.user_id,
            User.is_active.is_(True), User.deleted_at.is_(None)).first()
        if not member or not permits(member, "marketplace.read"):
            search.paused = True
            search.last_error = "Search paused because workspace access is unavailable."
            continue
        try:
            with db.begin_nested():
                # Scan the same bounded candidate window used by the interactive view.
                result = recommendations(db, search.organization_id, search.user_id, search.kind, search.criteria,
                                         limit=CANDIDATE_LIMIT)
                ids = {row["id"] for row in result["items"]}
                seen = set(search.seen_ids or [])
                new = ids - seen if search.checked_at else set()
                search.seen_ids = sorted(seen | ids)
                search.new_ids = sorted(set(search.new_ids or []) | new)
                search.new_count = len(search.new_ids)
                search.checked_at = now
                search.next_run_at = now + timedelta(days=1)
                search.last_error = None
                if new:
                    notify_user(db, user_id=search.user_id, organization_id=search.organization_id, kind="sourcing",
                                title="New sourcing matches", body=f"{len(new)} new matches for your saved search.",
                                link_url="/sourcing")
                db.flush()
            count += 1
        except Exception:
            search.last_error = "Search check failed. A retry is scheduled."
            search.next_run_at = now + timedelta(minutes=10)
    return count


def run_sourcing_tick(limit=10):
    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        count = run_due_sourcing_searches(db, limit=limit)
        db.commit()
        return count
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
