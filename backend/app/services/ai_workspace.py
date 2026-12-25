"""Bounded, sequential workspace workflows over the existing durable ASK queue.

Definitions are declarative. No arbitrary code, tools or external writes can run here.
"""
import hashlib
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, or_, text

from app.core.database import get_admin_session, set_rls_context
from app.models import RFQ, Company, Membership, Product, Quote, ResearchJob, User
from app.models.ai_workspace import WorkspaceDefinition, WorkspaceRun, WorkspaceSchedule
from app.services.agent_approvals import propose
from app.services.audit import record_audit_log
from app.services.billing import reserve_research
from app.services.workspace_policy import permits, role_for

logger = logging.getLogger("agroverse.ai_workspace")

Step = Literal["commodity", "trade", "buyers", "suppliers", "compare", "compare_available", "quotations", "document", "shipment", "rfq_draft", "report", "review"]
TOOLS = {"commodity": "research", "trade": "research", "buyers": "research", "suppliers": "research",
         "compare": "marketplace", "compare_available": "marketplace", "quotations": "quotes", "document": "documents", "shipment": "shipments", "rfq_draft": "draft",
         "report": "report", "review": "review"}
TOOL_PERMISSIONS = {"research": "research.run", "marketplace": "marketplace.read", "documents": "documents.read",
                    "shipments": "order.read", "quotes": "quote.read", "draft": "rfq.write", "report": "research.read", "review": "approvals.request"}
PROMPTS = {
    "commodity": "Research the commodity requirements and identify missing information.",
    "trade": "Summarize available sourced trade statistics and requirements, with dates and units.",
    "buyers": "Find relevant potential buyers. Distinguish active demand from category fit.",
    "suppliers": "Find relevant suppliers and distinguish declared capacity from verified evidence.",
    "compare": "Compare the selected marketplace listings using recorded fields and identify gaps.",
    "document": "Answer using the selected private documents. Cite supporting passages and identify gaps.",
    "shipment": "Summarize the selected recorded shipment milestones and missing information.",
}


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(default="", max_length=500)
    instructions: str = Field(default="", max_length=1200)
    inputs: list[str] = Field(default_factory=lambda: ["commodity", "origin", "destination"], max_length=12)
    defaults: dict[str, str] = Field(default_factory=dict)
    steps: list[Step] = Field(min_length=1, max_length=8)
    allowed_tools: list[str] = Field(min_length=1, max_length=8)
    max_seconds: int = Field(default=60, ge=5, le=120)
    profile: Literal["auto", "local_only", "fast", "deep", "document", "custom"] = "local_only"
    model: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def validate_tools(self):
        if len(set(self.inputs)) != len(self.inputs) or any(not s.replace("_", "").isalnum() or len(s) > 32 for s in self.inputs):
            raise ValueError("Input names must be unique identifiers of at most 32 characters.")
        if any(k not in self.inputs or k.endswith("_id") or k.endswith("_ids") or len(v) > 1000
               for k, v in self.defaults.items()):
            raise ValueError("Default values must refer to non-record inputs and be at most 1000 characters.")
        if any(t not in TOOL_PERMISSIONS for t in self.allowed_tools) or any(TOOLS[s] not in self.allowed_tools for s in self.steps):
            raise ValueError("Every step requires an allowed tool.")
        if "review" in self.steps and "rfq_draft" not in self.steps[:self.steps.index("review")]:
            raise ValueError("Review must follow an RFQ draft.")
        required = {"document": "document_ids", "compare": "listing_ids", "shipment": "shipment_id", "quotations": "rfq_id"}
        if any(step in self.steps and field not in self.inputs for step, field in required.items()):
            raise ValueError("Record-based steps require their corresponding record ID inputs.")
        if "compare_available" in self.steps and "commodity" not in self.inputs:
            raise ValueError("Available supplier comparison requires a commodity input.")
        if self.model:
            from app.services.ai_routing import split_model
            split_model(self.model)
        return self


def builtin(name, kind, steps, description, inputs=None, defaults=None):
    return {"ref": "builtin:" + name, "kind": kind, "name": name.replace("_", " ").title(), "status": "saved",
            "visibility": "organization", "version": 1, "builtin": True,
            "config": Config(description=description, instructions=description if kind == "template" else "",
                             steps=steps, allowed_tools=list(dict.fromkeys(TOOLS[s] for s in steps)),
                             inputs=inputs or ["commodity", "origin", "destination"], defaults=defaults or {}).model_dump()}


BUILTINS = [
    builtin("buyer_discovery", "agent", ["buyers", "report"], "Find evidence-backed potential buyers."),
    builtin("supplier_discovery", "agent", ["suppliers", "report"], "Discover relevant suppliers and evidence."),
    builtin("commodity_research", "agent", ["commodity", "report"], "Research a commodity."),
    builtin("trade_intelligence", "agent", ["trade", "report"], "Review available trade evidence."),
    builtin("rfq_drafting", "agent", ["rfq_draft", "review"], "Prepare an RFQ draft for review.",
            ["commodity", "quantity", "destination"]),
    builtin("supplier_comparison", "agent", ["compare", "report"], "Compare selected marketplace listings.", ["listing_ids"]),
    builtin("document_analysis", "agent", ["document", "report"], "Analyze authorized documents.", ["question", "document_ids"]),
    builtin("shipment_summary", "agent", ["shipment", "report"], "Summarize recorded shipment milestones.", ["shipment_id"]),
    builtin("india_uae_basmati", "workflow", ["commodity", "trade", "buyers", "suppliers", "compare_available", "report", "rfq_draft", "review"],
            "India–UAE sourcing research with a draft review.", ["commodity", "origin", "destination", "quantity"],
            {"commodity": "Basmati rice", "origin": "IN", "destination": "AE"}),
    builtin("turmeric_comparison", "template", ["suppliers", "report"], "Find suppliers for comparison.",
            ["commodity", "destination"], {"commodity": "Turmeric"}),
    builtin("basmati_buyers", "template", ["buyers", "report"], "Find buyers for a commodity.",
            ["commodity", "origin", "destination"], {"commodity": "Basmati rice", "origin": "IN", "destination": "AE"}),
    builtin("trade_report", "template", ["trade", "report"], "Summarize sourced trade information."),
    builtin("bulk_rfq", "template", ["rfq_draft", "review"], "Draft a bulk RFQ for review.", ["commodity", "quantity", "destination"]),
    builtin("quotation_comparison", "template", ["quotations", "report"], "Explain differences between recorded quotations.", ["rfq_id"]),
    builtin("shipment_delays", "template", ["shipment", "report"], "Summarize recorded shipment delays.", ["shipment_id"]),
]


def utcnow():
    return datetime.now(timezone.utc)


def definition(db, org, user, ref):
    if ref.startswith("builtin:"):
        item = next((b for b in BUILTINS if b["ref"] == ref), None)
        if not item:
            raise HTTPException(404, "Workspace definition not found.")
        return item
    try:
        ident = uuid.UUID(ref)
    except ValueError as exc:
        raise HTTPException(404, "Workspace definition not found.") from exc
    row = db.query(WorkspaceDefinition).filter(WorkspaceDefinition.id == ident,
        WorkspaceDefinition.organization_id == org,
        or_(WorkspaceDefinition.user_id == user, WorkspaceDefinition.visibility == "organization")).first()
    if not row:
        raise HTTPException(404, "Workspace definition not found.")
    return {"ref": str(row.id), "kind": row.kind, "name": row.name, "status": row.status,
            "visibility": row.visibility, "version": row.version, "config": row.config, "builtin": False}


def check_config_permissions(member, config):
    for tool in config.allowed_tools:
        if not permits(member, TOOL_PERMISSIONS[tool]):
            raise HTTPException(403, "Your workspace role cannot use a required tool.")


def active_member(db, org, user):
    return (db.query(Membership).join(User, User.id == Membership.user_id)
            .filter(Membership.organization_id == org, Membership.user_id == user,
                    User.is_active.is_(True), User.deleted_at.is_(None)).first())


def authorize_job(db, job):
    """Recheck membership and record access when a queued workspace job is claimed."""
    try:
        run_id = uuid.UUID((job.idempotency_key or "").split(":")[1])
        run = db.query(WorkspaceRun).filter_by(id=run_id, organization_id=job.organization_id,
                                                user_id=job.requested_by_user_id).first()
        member = active_member(db, job.organization_id, job.requested_by_user_id)
        if not run or run.status not in {"queued", "running", "waiting"} or not member or not permits(member, "research.run"):
            return False
        config = Config.model_validate(run.snapshot["definition"]["config"])
        check_config_permissions(member, config)
        check_inputs(db, job.organization_id, job.requested_by_user_id, config, run.snapshot["inputs"])
        return True
    except (HTTPException, ValueError, IndexError, KeyError):
        return False


def check_inputs(db, org, user, config, inputs):
    if not isinstance(inputs, dict) or len(json.dumps(inputs, ensure_ascii=False)) > 6000:
        raise HTTPException(422, "Inputs exceed the allowed size.")
    for key in config.inputs:
        if key not in inputs or inputs[key] in (None, "", []):
            raise HTTPException(422, f"Provide the {key} input.")
    if set(inputs) - set(config.inputs):
        raise HTTPException(422, "Unexpected input fields.")
    if any(not isinstance(v, (str, list)) or (isinstance(v, str) and len(v) > 1000) for v in inputs.values()):
        raise HTTPException(422, "Inputs must be short text or identifier lists.")
    if "document" in config.steps:
        from app.models.ask import AskDocument
        from app.services.workspace_documents import document_visibility
        ids = parse_ids(inputs.get("document_ids"), 5)
        found = db.query(AskDocument.id).filter(AskDocument.organization_id == org, AskDocument.id.in_(ids),
                                               document_visibility(org, user)).count()
        if found != len(ids):
            raise HTTPException(404, "One or more documents are unavailable.")
    if "compare" in config.steps:
        from app.services.ask_listings import selected_listings
        ids = parse_ids(inputs.get("listing_ids"), 4)
        _, citations = selected_listings(db, org, user, [str(i) for i in ids])
        if len(citations) != len(ids):
            raise HTTPException(404, "One or more listings are unavailable.")
    if "shipment" in config.steps:
        from app.services.trade_operations import authorized_ask_summary
        if not authorized_ask_summary(db, org, user, inputs.get("shipment_id")):
            raise HTTPException(404, "Shipment not found.")
    if "quotations" in config.steps:
        try:
            rfq_id = uuid.UUID(str(inputs.get("rfq_id")))
        except ValueError as exc:
            raise HTTPException(422, "Provide a valid RFQ ID.") from exc
        if not db.query(RFQ.id).filter(RFQ.id == rfq_id, RFQ.buyer_org_id == org).first():
            raise HTTPException(404, "RFQ not found.")


def parse_ids(value, cap):
    try:
        if not isinstance(value, list) or not 1 <= len(value) <= cap:
            raise ValueError
        ids = list(dict.fromkeys(uuid.UUID(str(v)) for v in value))
        if len(ids) != len(value):
            raise ValueError
        return ids
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, "Provide a valid, distinct list of record IDs.") from exc


def extra_for_run(config, selection):
    model = selection.get("model") or config.model
    profile = selection.get("profile") or config.profile
    from app.services.ai_routing import RoutingRequest, split_model
    destinations = selection.get("destinations") or []
    try:
        routing = RoutingRequest.model_validate({"profile": profile, "data_class": "private",
            "allow_fallback": selection.get("allow_fallback") is True, "destinations": destinations}).model_dump()
    except ValueError as exc:
        raise HTTPException(422, "Invalid routing destinations.") from exc
    if destinations and any(s in {"document", "shipment", "compare", "quotations"} for s in config.steps):
        raise HTTPException(403, "Record-based workflows cannot use cloud destinations.")
    extra = {"policy_mode": "local_only", "routing": {"profile": profile, "data_class": "private",
             "allow_fallback": routing["allow_fallback"], "destinations": routing["destinations"]}}
    if destinations:
        if selection.get("cloud_consent") is not True:
            raise HTTPException(403, "Explicit cloud processing consent is required for fallback destinations.")
        extra["policy_mode"] = "cloud_authorized"
    if model:
        provider, name = split_model(model)
        if provider != "ollama" and any(s in {"document", "shipment", "compare", "quotations"} for s in config.steps):
            raise HTTPException(403, "Record-based workflows require a local model.")
        extra.update(selected_provider=provider, selected_model=name)
        if provider != "ollama":
            if selection.get("cloud_consent") is not True:
                raise HTTPException(403, "Explicit cloud processing consent is required for this run.")
            budget = selection.get("cloud_budget_usd") or 0
            extra.update(policy_mode="cloud_authorized", cloud_consent=True, cloud_budget_usd=budget)
            extra["routing"]["destinations"] = [d for d in extra["routing"]["destinations"] if d["model"] != model]
            extra["routing"]["destinations"].append({"model": model, "budget_usd": budget})
    return extra


def create_run(db, *, org, user, member, item, inputs, selection, key):
    config = Config.model_validate(item["config"])
    inputs = {**config.defaults, **inputs}
    if item["status"] != "saved":
        raise HTTPException(409, "Only saved definitions can run.")
    check_config_permissions(member, config)
    check_inputs(db, org, user, config, inputs)
    extra = extra_for_run(config, selection)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
               {"key": f"ai-workspace:{org}:{key}"})
    from app.services.ai_providers import ProviderError, validate_request_selection
    try:
        validate_request_selection(db, org, extra)
    except ProviderError as exc:
        raise HTTPException(422, "The selected model is unavailable or disallowed.") from exc
    fingerprint = hashlib.sha256(json.dumps([item["ref"], item["version"], inputs, extra,
                                            selection.get("web_consent") is True], sort_keys=True).encode()).hexdigest()
    existing = db.query(WorkspaceRun).filter_by(organization_id=org, request_key=key).first()
    if existing:
        if existing.user_id != user or existing.snapshot.get("fingerprint") != fingerprint:
            raise HTTPException(409, "Request key was already used for another run.")
        return existing
    run = WorkspaceRun(organization_id=org, user_id=user,
        definition_id=None if item.get("builtin") else uuid.UUID(item["ref"]), request_key=key, name=item["name"],
        status="queued", snapshot={"definition": item, "inputs": inputs, "extra": extra, "fingerprint": fingerprint,
                                   "web_consent": selection.get("web_consent") is True},
        steps=[{"kind": s, "status": "queued"} for s in config.steps])
    db.add(run)
    db.flush()
    record_audit_log(db, action="ai_workspace.run_created", resource_type="ai_workspace_run", resource_id=str(run.id),
                     actor_user_id=user, actor_org_id=org)
    return run


def _report(run, steps):
    return {"name": run.name, "generated_at": utcnow().isoformat(), "inputs": run.snapshot["inputs"],
            "steps": steps, "limitations": ["Research results require review. Missing evidence is recorded per step.",
            "RFQ drafts and review decisions do not publish or send anything."]}


def _stop_remaining_steps(steps, index):
    """Leave completed evidence intact and mark work that will not run."""
    for step in steps[index + 1:]:
        if step.get("status") == "queued":
            step["status"] = "cancelled"


def _cancel_unfinished_steps(run):
    """Reconcile the durable step list after the cancellation endpoint stops a run."""
    run.steps = [dict(step, status="cancelled") if step.get("status") in {"queued", "running", "waiting"}
                 else dict(step) for step in run.steps]


def compare_available(db, inputs):
    """Compare public approved listings using recorded fields only."""
    commodity = str(inputs.get("commodity") or "").strip()
    origin = str(inputs.get("origin") or "").strip()
    if not commodity:
        return {"answer": "A commodity is required to compare public listings.", "sources": []}
    countries = {"IN": "India", "AE": "United Arab Emirates", "GB": "United Kingdom", "US": "United States"}
    query = (db.query(Product.id).join(Company, Product.company_id == Company.id)
             .filter(Product.moderation_status == "approved", Company.moderation_status == "approved",
                     Product.title.icontains(commodity, autoescape=True)))
    if origin:
        query = query.filter(func.lower(Product.origin_country).in_(
            [origin.lower(), countries.get(origin.upper(), origin).lower()]))
    ids = [str(row[0]) for row in query.order_by(Product.updated_at.desc(), Product.id).limit(4)]
    if not ids:
        return {"answer": "No approved public listings match the recorded commodity and origin.",
                "sources": [], "limitations": ["Capacity and availability require supplier confirmation."]}
    # The public query above excludes private records. The caller checks membership before execution.
    return ids


def advance(db, run, member):
    """Advance at most one step under a row lock. ASK owns execution and recovery."""
    config = Config.model_validate(run.snapshot["definition"]["config"])
    check_config_permissions(member, config)
    check_inputs(db, run.organization_id, run.user_id, config, run.snapshot["inputs"])
    steps = [dict(s) for s in run.steps]
    run.status = "running"
    for index, step in enumerate(steps):
        if step["status"] == "completed":
            continue
        kind = step["kind"]
        if kind == "review":
            from app.services.agent_action_policy import approval_is_current

            payload = {"run_id": str(run.id), "step": index, "action": "review_rfq_draft",
                       "draft": next((s.get("output") for s in steps if s["kind"] == "rfq_draft"), {})}
            approval = propose(db, org_id=run.organization_id, user_id=run.user_id, action="workspace_action",
                               target=f"{run.id}:{index}", payload=payload)
            if approval.status == "approved" and not approval_is_current(approval):
                approval = propose(db, org_id=run.organization_id, user_id=run.user_id, action="workspace_action",
                                   target=f"{run.id}:{index}", payload=payload)
            step["approval_id"] = str(approval.id)
            if approval.status == "approved" and approval_is_current(approval):
                step.update(status="completed", output={"review": "approved", "publishes": False})
                run.steps = steps
                return
            if approval.status == "rejected":
                step["status"] = "failed"
                run.status = "failed"
                _stop_remaining_steps(steps, index)
            else:
                step["status"] = "waiting"
                run.status = "waiting"
            run.steps = steps
            return
        if kind == "rfq_draft":
            fields = run.snapshot["inputs"]
            description = "Bulk sourcing requirement for " + str(fields.get("commodity") or "agricultural products") + "."
            if fields.get("quantity"):
                description += " Requested quantity: " + str(fields["quantity"]) + "."
            if fields.get("destination"):
                description += " Destination: " + str(fields["destination"]) + "."
            step.update(status="completed", output={"draft_fields": {**fields, "description": description}, "published": False})
        elif kind == "report":
            step.update(status="completed", output={"included_steps": [s["kind"] for s in steps[:index]]})
        elif kind == "compare_available":
            from app.services.ask_listings import listing_summary, selected_listings
            matches = compare_available(db, run.snapshot["inputs"])
            if isinstance(matches, list):
                context, sources = selected_listings(db, run.organization_id, run.user_id, matches)
                output = {"answer": listing_summary(context) if context else "No accessible listings were found.",
                          "sources": sources, "limitations": ["Listing details are supplier-declared; confirm availability."]}
            else:
                output = matches
            step.update(status="completed", output=output)
        elif kind == "quotations":
            rfq_id = uuid.UUID(str(run.snapshot["inputs"]["rfq_id"]))
            quotes = (db.query(Quote).join(RFQ, Quote.rfq_id == RFQ.id)
                      .filter(RFQ.id == rfq_id, RFQ.buyer_org_id == run.organization_id)
                      .order_by(Quote.created_at.desc()).limit(50).all())
            lines = ["Recorded quotations (currencies and units are preserved)."]
            for q in quotes:
                lines.append(f"- {q.unit_price} {q.currency}/{q.unit}; {q.quantity_offered} {q.unit}; "
                             f"lead time {q.lead_time_days} days; {q.incoterm}; valid until {q.valid_until or 'not recorded'}; "
                             f"status {q.status}; specifications {q.specifications or 'not recorded'}"
                             + (" (demo)" if q.is_demo else ""))
            if not quotes:
                lines.append("No quotations are recorded for this RFQ.")
            step.update(status="completed", output={"answer": "\n".join(lines),
                "sources": [{"title": "Authorized RFQ", "url": f"/rfqs/{rfq_id}", "retrieved_at": utcnow().isoformat()}],
                "limitations": ["Prices in different currencies or units are not directly comparable."]})
        elif step.get("job_id"):
            job = db.query(ResearchJob).filter_by(id=uuid.UUID(step["job_id"]), organization_id=run.organization_id,
                                                  requested_by_user_id=run.user_id).first()
            if job and job.status in {"queued", "running"} and step.get("started_at"):
                if (utcnow() - datetime.fromisoformat(step["started_at"])).total_seconds() > config.max_seconds:
                    job.cancel_requested = True
                    step.update(status="failed", error="The step exceeded its configured time limit.")
                    run.status = "failed"
                    _stop_remaining_steps(steps, index)
                    run.steps = steps
                    return
            if not job or job.status in {"failed", "cancelled", "partial"}:
                step.update(status="failed", error="The research job failed or was cancelled.")
                if job and job.result_summary:
                    step["output"] = {"answer": str(job.result_summary.get("answer_markdown") or "")[:24000],
                                      "limitations": ["Research ended with incomplete results."], "provider": job.provider_used}
                run.status = "failed"
                _stop_remaining_steps(steps, index)
            elif job.status == "completed":
                result = job.result_summary or {}
                sources = [{k: s.get(k) for k in ("title", "url", "retrieved_at", "published_at")}
                           for s in result.get("search_results", [])[:30]]
                for observation in result.get("market_observations", [])[:10]:
                    sources.append({"title": observation.get("source") or "Recorded market observation",
                                    "url": observation.get("source_url"),
                                    "retrieved_at": observation.get("retrieved_at"),
                                    "published_at": observation.get("published_at")})
                step.update(status="completed", output={"answer": str(result.get("answer_markdown") or "")[:24000],
                    "sources": sources,
                    "document_citations": result.get("document_citations", [])[:20],
                    "limitations": result.get("limitations", []), "provider": job.provider_used})
            else:
                step["status"] = job.status
        else:
            inputs = run.snapshot["inputs"]
            extra = dict(run.snapshot["extra"])
            params = {"goal": (PROMPTS[kind] + "\n" + config.instructions + "\nRequirements: " +
                               json.dumps(inputs, ensure_ascii=False))[:2000], "dispatch_mode": "worker_cron",
                      "extra_params": extra, "workspace_instructions": config.instructions}
            prior = [{"step": s["kind"], "output": s.get("output", {})} for s in steps[:index]
                     if s.get("status") == "completed"]
            if prior:
                params["workspace_evidence"] = json.dumps(prior, ensure_ascii=False)[:5000]
            records_only = kind in {"document", "shipment", "compare"}
            private = records_only or not run.snapshot.get("web_consent")
            if not private:
                # Only explicit public trade terms may be used in external search queries.
                public = {k: v for k, v in inputs.items() if k in {"commodity", "origin", "destination", "quantity"}
                          and isinstance(v, str) and re.fullmatch(r"[\w .–-]{1,80}", v)}
                params["goal"] = PROMPTS[kind] + " Requirements: " + json.dumps(public, ensure_ascii=False)
            if records_only:
                # The private record contents never enter a web search query.
                params["goal"] = PROMPTS[kind] + " " + str(inputs.get("question", ""))[:1000]
                params["local_evidence_only"] = True
            if kind == "document":
                params["document_ids"] = [str(i) for i in parse_ids(inputs.get("document_ids"), 5)]
            if kind == "compare":
                extra["listing_ids"] = [str(i) for i in parse_ids(inputs.get("listing_ids"), 4)]
            if kind == "shipment":
                extra["trade_shipment_id"] = str(inputs.get("shipment_id"))
            # Private record analysis is always local, even if another step uses a cloud model.
            if records_only:
                extra = {"policy_mode": "local_only", "routing": {"profile": "document", "data_class": "private",
                          "allow_fallback": False, "destinations": []}, **{k: v for k, v in extra.items()
                          if k in {"listing_ids", "trade_shipment_id"}}}
                params["extra_params"] = extra
            params["local_evidence_only"] = private
            job = ResearchJob(organization_id=run.organization_id, requested_by_user_id=run.user_id,
                job_type="ask_research", mode="auto" if private else "research", depth="standard", status="queued",
                query_params=params, idempotency_key=f"workspace:{run.id}:{index}",
                budget_json={"max_records": 10, "max_fetch_urls": 5, "max_time_seconds": config.max_seconds,
                             "max_llm_tokens": 1024})
            db.add(job)
            db.flush()
            reserve_research(db, run.organization_id, "research:" + str(job.id))
            step.update(status="queued", job_id=str(job.id), started_at=utcnow().isoformat())
        run.steps = steps
        return
    run.status = "completed"
    run.report = _report(run, steps)


def run_workspace_tick(limit=20):
    """Process bounded schedules and runs with row locks across worker instances."""
    count = 0
    with get_admin_session() as db:
        due = (db.query(WorkspaceSchedule).filter(WorkspaceSchedule.status == "active", WorkspaceSchedule.next_at <= utcnow())
               .order_by(WorkspaceSchedule.next_at).with_for_update(skip_locked=True).limit(limit).all())
        for schedule in due:
            member = active_member(db, schedule.organization_id, schedule.user_id)
            try:
                with db.begin_nested():
                    if not member or not permits(member, "research.run"):
                        raise HTTPException(403, "Scheduling permission was removed.")
                    item = definition(db, schedule.organization_id, schedule.user_id, str(schedule.definition_id))
                    inputs = dict(schedule.inputs)
                    version = inputs.pop("_definition_version", None)
                    web_consent = inputs.pop("_web_consent", False) is True
                    if version != item["version"]:
                        raise HTTPException(409, "Definition changed; review and recreate the schedule.")
                    key = f"schedule:{schedule.id}:{int(schedule.next_at.timestamp())}"
                    create_run(db, org=schedule.organization_id, user=schedule.user_id, member=member,
                               item=item, inputs=inputs, selection={"profile": "local_only", "web_consent": web_consent}, key=key)
            except (HTTPException, ValueError) as exc:
                schedule.status, schedule.last_error = "paused", str(getattr(exc, "detail", "Invalid schedule."))[:240]
                continue
            if schedule.interval_minutes:
                schedule.next_at = utcnow() + timedelta(minutes=schedule.interval_minutes)
            else:
                schedule.status = "finished"
            count += 1
        db.commit()
    with get_admin_session() as db:
        # Cancellation is recorded by the API. Reconcile its step states on the next tick.
        cancelled = (db.query(WorkspaceRun).filter(WorkspaceRun.status == "cancelled",
                     or_(*(WorkspaceRun.steps.contains([{"status": status}])
                           for status in ("queued", "running", "waiting"))))
                     .order_by(WorkspaceRun.created_at).with_for_update(skip_locked=True).limit(limit).all())
        for run in cancelled:
            _cancel_unfinished_steps(run)
        db.commit()
    with get_admin_session() as db:
        runs = (db.query(WorkspaceRun).filter(WorkspaceRun.status.in_(["queued", "running", "waiting"]),
                or_(WorkspaceRun.next_poll_at.is_(None), WorkspaceRun.next_poll_at <= utcnow()))
                .order_by(WorkspaceRun.next_poll_at.asc().nullsfirst(), WorkspaceRun.created_at)
                .with_for_update(skip_locked=True).limit(limit).all())
        for run in runs:
            member = active_member(db, run.organization_id, run.user_id)
            try:
                with db.begin_nested():
                    if not member or not permits(member, "research.run"):
                        raise HTTPException(403, "Research permission was removed.")
                    set_rls_context(db, user_id=run.user_id, org_id=run.organization_id, role=role_for(member), bypass=False)
                    advance(db, run, member)
            except Exception as exc:
                if not isinstance(exc, (HTTPException, ValueError)):
                    logger.error("Workspace task failed", extra={"run_id": str(run.id), "error_type": type(exc).__name__})
                run.status = "failed"
                steps = [dict(s) for s in run.steps]
                for index, step in enumerate(steps):
                    if step["status"] != "completed":
                        step.update(status="failed", error=str(getattr(exc, "detail", "Invalid workflow configuration."))[:240])
                        _stop_remaining_steps(steps, index)
                        break
                run.steps = steps
            run.next_poll_at = utcnow() + timedelta(seconds=5)
            # Restore scheduler scope before processing the next tenant.
            set_rls_context(db, role="workspace_scheduler", bypass=True)
            count += 1
        db.commit()
    return count
