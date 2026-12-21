"""Private AI workspace API. All execution is bounded and uses the ASK queue."""
import json
import uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, text

from app.api.v1.ai_providers import context
from app.models import (
    AgentApprovalRequest,
    AgentEvent,
    ResearchJob,
    WorkspaceDefinition,
    WorkspaceFavorite,
    WorkspaceRun,
    WorkspaceSchedule,
)
from app.models.ask import AskConversation
from app.services.ai_workspace import (
    BUILTINS,
    Config,
    check_config_permissions,
    check_inputs,
    create_run,
    definition,
    extra_for_run,
    utcnow,
)
from app.services.audit import record_audit_log
from app.services.workspace_policy import require

router = APIRouter(prefix="/ai-workspace", tags=["AI workspace"])


class DefinitionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["agent", "workflow", "template"]
    name: str = Field(min_length=2, max_length=160)
    status: Literal["draft", "saved", "disabled"] = "draft"
    visibility: Literal["private", "organization"] = "private"
    config: Config
    version: int | None = Field(default=None, ge=1)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(default="", max_length=200)
    profile: Literal["auto", "local_only", "fast", "deep", "document", "custom"] = "local_only"
    cloud_consent: bool = False
    cloud_budget_usd: float = Field(default=0, ge=0, le=1000)
    web_consent: bool = False
    allow_fallback: bool = False
    destinations: list[dict] = Field(default_factory=list, max_length=4)


class RunBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str = Field(max_length=100)
    inputs: dict = Field(default_factory=dict)
    selection: Selection = Field(default_factory=Selection)


class ScheduleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition_id: uuid.UUID
    inputs: dict = Field(default_factory=dict)
    next_at: datetime
    interval_minutes: int | None = Field(default=None, ge=60, le=525600)
    web_consent: bool = False


class ScheduleState(BaseModel):
    status: Literal["active", "paused"]


class SaveReport(BaseModel):
    share_with_organization: bool | None = None


def audit(db, auth, action, target):
    record_audit_log(db, action="ai_workspace." + action, resource_type="ai_workspace", resource_id=str(target),
                     actor_user_id=auth.user_id, actor_org_id=auth.org_id)


def own_run(db, auth, ident, lock=False):
    query = db.query(WorkspaceRun).filter_by(id=ident, organization_id=auth.org_id, user_id=auth.user_id)
    row = (query.with_for_update() if lock else query).first()
    if not row:
        raise HTTPException(404, "Workspace task not found.")
    return row


def readable_run(db, auth, ident):
    row = (db.query(WorkspaceRun).filter(WorkspaceRun.id == ident, WorkspaceRun.organization_id == auth.org_id,
        or_(WorkspaceRun.user_id == auth.user_id, (WorkspaceRun.visibility == "organization") &
            (WorkspaceRun.status == "completed"))).first())
    if not row:
        raise HTTPException(404, "Workspace task not found.")
    return row


def event_map(db, auth, runs):
    ids = [uuid.UUID(s["job_id"]) for r in runs for s in r.steps if s.get("job_id")]
    if not ids:
        return {}
    rows = (db.query(AgentEvent).join(ResearchJob, AgentEvent.job_id == ResearchJob.id)
            .filter(AgentEvent.organization_id == auth.org_id, ResearchJob.requested_by_user_id == auth.user_id,
                    AgentEvent.job_id.in_(ids)).order_by(AgentEvent.created_at.desc()).limit(300).all())
    result = {}
    for event in rows:
        bucket = result.setdefault(str(event.job_id), [])
        if len(bucket) < 5:
            bucket.append({"type": event.event_type, "at": event.created_at})
    return result


def run_out(row, events=None, user_id=None):
    steps = [{**s, "events": (events or {}).get(s.get("job_id"), [])} for s in row.steps]
    return {"id": row.id, "name": row.name, "status": row.status, "steps": steps,
            "report": {k: row.report.get(k) for k in ("generated_at", "saved_at")} if row.report else None,
            "created_at": row.created_at, "updated_at": row.updated_at, "ref": row.snapshot["definition"]["ref"],
            "visibility": row.visibility, "is_owner": user_id is None or row.user_id == user_id,
            "inputs": row.snapshot["inputs"], "saved": bool((row.report or {}).get("saved_at"))}


def def_out(row):
    return {"ref": str(row.id), "kind": row.kind, "name": row.name, "status": row.status,
            "visibility": row.visibility, "config": row.config, "version": row.version, "builtin": False}


def schedule_out(row):
    return {"id": row.id, "definition_id": row.definition_id, "inputs": {k: v for k, v in row.inputs.items() if not k.startswith("_")},
            "status": row.status, "next_at": row.next_at, "interval_minutes": row.interval_minutes,
            "last_error": row.last_error}


@router.get("/overview")
def overview(ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.read")
    conversations = (db.query(AskConversation).filter_by(organization_id=auth.org_id, user_id=auth.user_id)
                     .order_by(AskConversation.updated_at.desc()).limit(8).all())
    runs = (db.query(WorkspaceRun).filter_by(organization_id=auth.org_id, user_id=auth.user_id)
            .order_by(WorkspaceRun.created_at.desc()).limit(100).all())
    shared = (db.query(WorkspaceRun).filter(WorkspaceRun.organization_id == auth.org_id,
              WorkspaceRun.user_id != auth.user_id, WorkspaceRun.visibility == "organization",
              WorkspaceRun.status == "completed").order_by(WorkspaceRun.created_at.desc()).limit(50).all())
    jobs = (db.query(ResearchJob).filter_by(organization_id=auth.org_id, requested_by_user_id=auth.user_id)
            .order_by(ResearchJob.created_at.desc()).limit(8).all())
    events = event_map(db, auth, runs)
    return {"conversations": [{"id": c.id, "title": c.title, "updated_at": c.updated_at} for c in conversations],
            "runs": [run_out(r, events, auth.user_id) for r in runs],
            "shared_reports": [run_out(r, user_id=auth.user_id) for r in shared],
            "recent_jobs": [{"id": j.id, "status": j.status,
            "provider": j.provider_used, "created_at": j.created_at} for j in jobs]}


@router.get("/definitions")
def definitions(q: str = Query(default="", max_length=100), kind: Literal["agent", "workflow", "template"] | None = None,
                ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.read")
    rows = db.query(WorkspaceDefinition).filter(WorkspaceDefinition.organization_id == auth.org_id,
        or_(WorkspaceDefinition.user_id == auth.user_id, WorkspaceDefinition.visibility == "organization"))
    if kind:
        rows = rows.filter(WorkspaceDefinition.kind == kind)
    if q:
        rows = rows.filter(WorkspaceDefinition.name.contains(q, autoescape=True))
    items = [def_out(r) for r in rows.order_by(WorkspaceDefinition.updated_at.desc()).limit(200)]
    items += [b for b in BUILTINS if (not kind or b["kind"] == kind) and q.lower() in b["name"].lower()]
    favorites = {r.ref for r in db.query(WorkspaceFavorite).filter_by(organization_id=auth.org_id, user_id=auth.user_id)}
    return [{**item, "favorite": item["ref"] in favorites} for item in items]


@router.post("/definitions", status_code=201)
def create_definition(body: DefinitionBody, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    check_config_permissions(auth.membership, body.config)
    if body.visibility == "organization":
        require(auth.membership, "shares.write")
    row = WorkspaceDefinition(organization_id=auth.org_id, user_id=auth.user_id, kind=body.kind, name=body.name,
                              status=body.status, visibility=body.visibility, config=body.config.model_dump())
    db.add(row)
    db.flush()
    audit(db, auth, "definition_created", row.id)
    db.commit()
    return def_out(row)


@router.put("/definitions/{ident}")
def update_definition(ident: uuid.UUID, body: DefinitionBody, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    row = db.query(WorkspaceDefinition).filter_by(id=ident, organization_id=auth.org_id, user_id=auth.user_id).with_for_update().first()
    if not row:
        raise HTTPException(404, "Only the owner can edit this definition.")
    if body.version != row.version or body.kind != row.kind:
        raise HTTPException(409, "Definition changed. Reload before saving.")
    check_config_permissions(auth.membership, body.config)
    if body.visibility == "organization":
        require(auth.membership, "shares.write")
    row.revisions = [*row.revisions, {"version": row.version, "name": row.name, "config": row.config,
                     "status": row.status, "at": utcnow().isoformat()}][-20:]
    row.version += 1
    row.name, row.status, row.visibility, row.config = body.name, body.status, body.visibility, body.config.model_dump()
    audit(db, auth, "definition_updated", row.id)
    db.commit()
    return def_out(row)


@router.get("/definitions/{ident}/history")
def history(ident: uuid.UUID, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.read")
    row = db.query(WorkspaceDefinition).filter_by(id=ident, organization_id=auth.org_id, user_id=auth.user_id).first()
    if not row:
        raise HTTPException(404, "Definition history not found.")
    return {"version": row.version, "revisions": row.revisions}


@router.put("/favorites/{ref}")
def favorite(ref: str, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.read")
    definition(db, auth.org_id, auth.user_id, ref)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"favorite:{auth.org_id}:{auth.user_id}:{ref}"})
    row = db.query(WorkspaceFavorite).filter_by(organization_id=auth.org_id, user_id=auth.user_id, ref=ref).first()
    if row:
        db.delete(row)
    else:
        db.add(WorkspaceFavorite(organization_id=auth.org_id, user_id=auth.user_id, ref=ref))
    db.commit()
    return {"favorite": row is None}


@router.post("/runs", status_code=201)
def start_run(body: RunBody, idempotency_key: str = Header(alias="Idempotency-Key"), ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    if not 8 <= len(idempotency_key) <= 100:
        raise HTTPException(422, "A valid idempotency key is required.")
    item = definition(db, auth.org_id, auth.user_id, body.ref)
    run = create_run(db, org=auth.org_id, user=auth.user_id, member=auth.membership, item=item,
                     inputs=body.inputs, selection=body.selection.model_dump(), key=idempotency_key)
    db.commit()
    return run_out(run)


@router.get("/runs/{ident}")
def get_run(ident: uuid.UUID, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.read")
    row = readable_run(db, auth, ident)
    return run_out(row, event_map(db, auth, [row]), auth.user_id)


@router.post("/runs/{ident}/cancel")
def cancel_run(ident: uuid.UUID, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    row = own_run(db, auth, ident, lock=True)
    if row.status not in {"queued", "running", "waiting"}:
        raise HTTPException(409, "This task is already finished.")
    for step in row.steps:
        if step.get("job_id"):
            job = db.query(ResearchJob).filter_by(id=uuid.UUID(step["job_id"]), organization_id=auth.org_id,
                                                  requested_by_user_id=auth.user_id).with_for_update().first()
            if job and job.status in {"queued", "running"}:
                job.cancel_requested = True
        if step.get("approval_id"):
            approval = (db.query(AgentApprovalRequest).filter_by(id=uuid.UUID(step["approval_id"]),
                        organization_id=auth.org_id).with_for_update().first())
            if approval and approval.status == "pending":
                approval.status = "superseded"
    row.status = "cancelled"
    audit(db, auth, "run_cancelled", row.id)
    db.commit()
    return run_out(row)


@router.post("/runs/{ident}/retry", status_code=201)
def retry_run(ident: uuid.UUID, body: Selection, idempotency_key: str = Header(alias="Idempotency-Key"), ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    row = own_run(db, auth, ident)
    if row.status not in {"failed", "cancelled"} or not 8 <= len(idempotency_key) <= 100:
        raise HTTPException(409, "Only failed or cancelled tasks can be retried with a new request key.")
    item = definition(db, auth.org_id, auth.user_id, row.snapshot["definition"]["ref"])
    if item["version"] != row.snapshot["definition"]["version"]:
        raise HTTPException(409, "Definition changed. Start a new task with the current version.")
    run = create_run(db, org=auth.org_id, user=auth.user_id, member=auth.membership, item=item,
                     inputs=row.snapshot["inputs"], selection=body.model_dump(), key=idempotency_key)
    db.commit()
    return run_out(run)


@router.post("/runs/{ident}/save-report")
def save_report(ident: uuid.UUID, payload: SaveReport = Body(default=SaveReport()), ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.read")
    row = own_run(db, auth, ident, lock=True)
    if row.status != "completed" or not row.report:
        raise HTTPException(409, "Complete the task before saving its report.")
    if payload.share_with_organization is True:
        require(auth.membership, "shares.write")
        if any(s["kind"] in {"document", "shipment", "compare", "quotations"} for s in row.steps):
            raise HTTPException(403, "Record-based reports remain private. Share source records through their own controls.")
        row.visibility = "organization"
    elif payload.share_with_organization is False:
        row.visibility = "private"
    row.report = {**row.report, "saved_at": utcnow().isoformat()}
    audit(db, auth, "report_saved", row.id)
    db.commit()
    return run_out(row)


@router.get("/runs/{ident}/report")
def download_report(ident: uuid.UUID, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.read")
    row = readable_run(db, auth, ident)
    if not row.report:
        raise HTTPException(409, "Report is not ready.")
    lines = ["# " + row.name, "", "Generated: " + str(row.report["generated_at"]), ""]
    for step in row.report["steps"]:
        lines += ["## " + step["kind"].replace("_", " ").title(), ""]
        out = step.get("output", {})
        lines += [out.get("answer", ""), ""]
        for source in out.get("sources", []):
            lines.append(f"- {source.get('title') or 'Source'} — {source.get('url') or ''} (retrieved {source.get('retrieved_at') or 'unknown'})")
        for source in out.get("document_citations", []):
            lines.append("- Document evidence: " + json.dumps(source, ensure_ascii=False))
        if "draft_fields" in out:
            lines.append("Draft only: " + json.dumps(out["draft_fields"], ensure_ascii=False))
        lines.extend(str(x) for x in out.get("limitations", []))
    lines += ["", "## Limitations", *row.report["limitations"]]
    return Response("\n".join(lines), media_type="text/markdown", headers={"Content-Disposition": f'attachment; filename="research-{row.id}.md"', "Cache-Control": "no-store"})


@router.post("/schedules", status_code=201)
def create_schedule(body: ScheduleBody, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    if body.next_at.tzinfo is None or body.next_at < utcnow() - timedelta(minutes=1):
        raise HTTPException(422, "Choose a future time with a time zone.")
    item = definition(db, auth.org_id, auth.user_id, str(body.definition_id))
    config = Config.model_validate(item["config"])
    if item["status"] != "saved" or (config.model and not config.model.startswith("ollama|")):
        raise HTTPException(422, "Schedules require a saved local-only definition.")
    check_config_permissions(auth.membership, config)
    check_inputs(db, auth.org_id, auth.user_id, config, body.inputs)
    extra_for_run(config, {"profile": "local_only"})
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
               {"key": f"workspace-schedule:{auth.org_id}:{auth.user_id}:{body.definition_id}"})
    duplicates = db.query(WorkspaceSchedule).filter_by(organization_id=auth.org_id, user_id=auth.user_id,
        definition_id=body.definition_id, status="active").all()
    if any(r.inputs == {**body.inputs, "_definition_version": item["version"], "_web_consent": body.web_consent}
           and r.interval_minutes == body.interval_minutes for r in duplicates):
        raise HTTPException(409, "An equivalent active schedule already exists.")
    row = WorkspaceSchedule(organization_id=auth.org_id, user_id=auth.user_id, definition_id=body.definition_id,
        inputs={**body.inputs, "_definition_version": item["version"], "_web_consent": body.web_consent},
        next_at=body.next_at, interval_minutes=body.interval_minutes, status="active")
    db.add(row)
    db.flush()
    audit(db, auth, "schedule_created", row.id)
    db.commit()
    return schedule_out(row)


@router.get("/schedules")
def schedules(ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.read")
    return [schedule_out(r) for r in db.query(WorkspaceSchedule).filter_by(organization_id=auth.org_id, user_id=auth.user_id)
            .order_by(WorkspaceSchedule.next_at).limit(100)]


@router.patch("/schedules/{ident}")
def change_schedule(ident: uuid.UUID, body: ScheduleState, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    row = db.query(WorkspaceSchedule).filter_by(id=ident, organization_id=auth.org_id, user_id=auth.user_id).with_for_update().first()
    if not row or row.status == "finished":
        raise HTTPException(404, "Active schedule not found.")
    row.status = body.status
    if body.status == "active" and row.next_at < utcnow():
        row.next_at = utcnow()
    audit(db, auth, "schedule_" + body.status, row.id)
    db.commit()
    return schedule_out(row)


@router.delete("/schedules/{ident}", status_code=204)
def delete_schedule(ident: uuid.UUID, ctx=Depends(context)):
    auth, db = ctx
    require(auth.membership, "research.run")
    row = db.query(WorkspaceSchedule).filter_by(id=ident, organization_id=auth.org_id, user_id=auth.user_id).with_for_update().first()
    if not row:
        raise HTTPException(404, "Schedule not found.")
    audit(db, auth, "schedule_deleted", row.id)
    db.delete(row)
    db.commit()
