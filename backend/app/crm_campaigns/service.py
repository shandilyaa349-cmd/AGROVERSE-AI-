"""Persistence and fail-closed approval rules for the CRM/campaign slice."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, TypeVar
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.state_machine import TransitionViolation, apply_state_transition
from app.models import (
    ApprovalEvent,
    Company,
    OutreachActivity,
    OutreachCampaign,
    OutreachEvidence,
    OutreachMessageDraft,
    OutreachProspect,
    ResearchJob,
)
from app.services.email_suppressions import normalize_email

from .schemas import (
    ActivityCreate,
    ActivityUpdate,
    CampaignCreate,
    CampaignUpdate,
    DraftCreate,
    DraftUpdate,
    ProspectCreate,
    ProspectUpdate,
)

ModelT = TypeVar("ModelT")


class OutreachNotFoundError(LookupError):
    """Resource absent or owned by another organization."""


class OutreachConflictError(ValueError):
    """Invalid relationship or state transition."""


class ApprovalRequiredError(OutreachConflictError):
    """Explicit human approval is missing or incomplete."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _dump(payload: Any, *, exclude_unset: bool = False) -> dict[str, Any]:
    values = payload.model_dump(exclude_unset=exclude_unset)
    for key in ("website", "verification_url"):
        if key in values and values[key] is not None:
            values[key] = str(values[key])
    for key in ("contact_email", "recipient_email"):
        if key in values and values[key] is not None:
            values[key] = normalize_email(str(values[key]))
    return values


class OutreachCRMService:
    """All reads and writes require the authenticated organization id."""

    @staticmethod
    def _owned(db: Session, model: type[ModelT], item_id: UUID, org_id: UUID, label: str) -> ModelT:
        row = db.query(model).filter(model.id == item_id, model.organization_id == org_id).first()
        if row is None:
            raise OutreachNotFoundError(f"{label} not found")
        return row

    @staticmethod
    def _commit(db: Session, row: ModelT | None = None) -> ModelT | None:
        try:
            if row is not None:
                db.add(row)
            db.commit()
            if row is not None:
                db.refresh(row)
            return row
        except IntegrityError as exc:
            db.rollback()
            raise OutreachConflictError("The outreach record conflicts with existing data.") from exc

    def prospect(self, db: Session, org_id: UUID, item_id: UUID) -> OutreachProspect:
        return self._owned(db, OutreachProspect, item_id, org_id, "Prospect")

    def campaign(self, db: Session, org_id: UUID, item_id: UUID) -> OutreachCampaign:
        return self._owned(db, OutreachCampaign, item_id, org_id, "Campaign")

    def create_prospect(self, db: Session, org_id: UUID, user_id: UUID, payload: ProspectCreate) -> OutreachProspect:
        values = _dump(payload)
        if values.get("source_company_id") and db.query(Company.id).filter(
            Company.id == values["source_company_id"],
            Company.organization_id == org_id,
        ).first() is None:
            raise OutreachConflictError("Source company not found for this organization.")
        if values.get("source_job_id") and db.query(ResearchJob.id).filter(
            ResearchJob.id == values["source_job_id"],
            ResearchJob.organization_id == org_id,
        ).first() is None:
            raise OutreachConflictError("Source research job not found for this organization.")
        values["normalized_email"] = values.get("contact_email")
        if values.get("contact_status") == "verified" and not values.get("verification_source"):
            raise OutreachConflictError("Verified contacts require a verification source.")
        row = OutreachProspect(organization_id=org_id, created_by_user_id=user_id, **values)
        row.stage = "ready" if row.contact_email else "new"
        self._commit(db, row)
        return row

    def list_prospects(self, db: Session, org_id: UUID, *, q: str | None, stage: str | None, limit: int) -> list[OutreachProspect]:
        query = db.query(OutreachProspect).filter(OutreachProspect.organization_id == org_id)
        if stage:
            query = query.filter(OutreachProspect.stage == stage)
        if q:
            term = f"%{q.strip()}%"
            query = query.filter(
                OutreachProspect.company_name.ilike(term)
                | OutreachProspect.contact_name.ilike(term)
                | OutreachProspect.normalized_email.ilike(term)
            )
        return query.order_by(OutreachProspect.created_at.desc()).limit(limit).all()

    def update_prospect(self, db: Session, org_id: UUID, item_id: UUID, payload: ProspectUpdate) -> OutreachProspect:
        row = self.prospect(db, org_id, item_id)
        values = _dump(payload, exclude_unset=True)
        if "contact_email" in values:
            values["normalized_email"] = values["contact_email"]
            if values["contact_email"] != row.normalized_email:
                values.update(contact_status="unknown", opt_in_verified=False, opt_in_basis=None,
                              verification_source=None, verification_url=None)
        for key, value in values.items():
            setattr(row, key, value)
        self._commit(db, row)
        return row

    def delete_prospect(self, db: Session, org_id: UUID, item_id: UUID) -> None:
        db.delete(self.prospect(db, org_id, item_id))
        self._commit(db)

    def create_campaign(self, db: Session, org_id: UUID, user_id: UUID, payload: CampaignCreate) -> OutreachCampaign:
        row = OutreachCampaign(organization_id=org_id, created_by_user_id=user_id, **_dump(payload))
        self._commit(db, row)
        return row

    def list_campaigns(self, db: Session, org_id: UUID, limit: int) -> list[OutreachCampaign]:
        return db.query(OutreachCampaign).filter(OutreachCampaign.organization_id == org_id).order_by(
            OutreachCampaign.created_at.desc()).limit(limit).all()

    def update_campaign(self, db: Session, org_id: UUID, item_id: UUID, payload: CampaignUpdate, *, actor_role: str = "buyer") -> OutreachCampaign:
        row = self.campaign(db, org_id, item_id)
        values = _dump(payload, exclude_unset=True)
        if "status" in values:
            try:
                apply_state_transition(
                    db,
                    row,
                    "status",
                    values.pop("status"),
                    workflow="outreach_campaign",
                    actor_role=actor_role,
                    resource_type="outreach_campaign",
                    resource_id=row.id,
                    actor_org_id=org_id,
                    metadata={"trigger": "campaign_update"},
                )
            except TransitionViolation as exc:
                raise OutreachConflictError(str(exc)) from exc
        for key, value in values.items():
            setattr(row, key, value)
        self._commit(db, row)
        return row

    def delete_campaign(self, db: Session, org_id: UUID, item_id: UUID) -> None:
        db.delete(self.campaign(db, org_id, item_id))
        self._commit(db)

    def get_campaign(self, db: Session, org_id: UUID, item_id: UUID) -> OutreachCampaign:
        return self.campaign(db, org_id, item_id)

    def create_activity(self, db: Session, org_id: UUID, user_id: UUID, payload: ActivityCreate) -> OutreachActivity:
        if payload.prospect_id:
            self.prospect(db, org_id, payload.prospect_id)
        row = OutreachActivity(organization_id=org_id, actor_user_id=user_id, prospect_id=payload.prospect_id,
                               event_type=payload.event_type, payload=payload.payload)
        self._commit(db, row)
        return row

    def list_activities(self, db: Session, org_id: UUID, prospect_id: UUID | None, limit: int) -> list[OutreachActivity]:
        query = db.query(OutreachActivity).filter(OutreachActivity.organization_id == org_id)
        if prospect_id:
            query = query.filter(OutreachActivity.prospect_id == prospect_id)
        return query.order_by(OutreachActivity.created_at.desc()).limit(limit).all()

    def get_activity(self, db: Session, org_id: UUID, item_id: UUID) -> OutreachActivity:
        return self._owned(db, OutreachActivity, item_id, org_id, "Activity")

    def update_activity(self, db: Session, org_id: UUID, item_id: UUID, payload: ActivityUpdate) -> OutreachActivity:
        row = self.get_activity(db, org_id, item_id)
        values = payload.model_dump(exclude_unset=True)
        if values.get("prospect_id"):
            self.prospect(db, org_id, values["prospect_id"])
        for key, value in values.items():
            setattr(row, key, value)
        self._commit(db, row)
        return row

    def delete_activity(self, db: Session, org_id: UUID, item_id: UUID) -> None:
        db.delete(self.get_activity(db, org_id, item_id))
        self._commit(db)

    def create_draft(self, db: Session, org_id: UUID, user_id: UUID, payload: DraftCreate) -> OutreachMessageDraft:
        prospect = self.prospect(db, org_id, payload.prospect_id)
        if payload.campaign_id:
            self.campaign(db, org_id, payload.campaign_id)
        if payload.source_job_id and db.query(ResearchJob.id).filter(
            ResearchJob.id == payload.source_job_id,
            ResearchJob.organization_id == org_id,
        ).first() is None:
            raise OutreachConflictError("Source research job not found for this organization.")
        if not prospect.contact_email:
            raise OutreachConflictError("Prospect has no contact email; draft cannot be addressed.")
        email = normalize_email(str(payload.recipient_email or prospect.contact_email))
        if email != normalize_email(str(prospect.contact_email)):
            raise OutreachConflictError("Draft recipient must match the prospect contact email.")
        evidence_ids = [str(item) for item in payload.evidence_ids]
        if evidence_ids:
            found = {str(item.id) for item in db.query(OutreachEvidence).filter(
                OutreachEvidence.organization_id == org_id,
                OutreachEvidence.prospect_id == payload.prospect_id,
                OutreachEvidence.id.in_(payload.evidence_ids),
            ).all()}
            if len(found) != len(set(evidence_ids)):
                raise OutreachConflictError("Every evidence id must belong to this prospect and organization.")
        dedupe = payload.dedupe_key or hashlib.sha256(f"{org_id}:{uuid4()}".encode()).hexdigest()
        row = OutreachMessageDraft(organization_id=org_id, created_by_user_id=user_id,
            prospect_id=payload.prospect_id, campaign_id=payload.campaign_id,
            source_job_id=payload.source_job_id, recipient_name=payload.recipient_name or prospect.contact_name,
            recipient_email=email, subject=payload.subject, body=payload.body, evidence_ids=evidence_ids,
            status="draft", dedupe_key=dedupe)
        self._commit(db, row)
        return row

    def list_drafts(self, db: Session, org_id: UUID, campaign_id: UUID | None, limit: int) -> list[OutreachMessageDraft]:
        query = db.query(OutreachMessageDraft).filter(OutreachMessageDraft.organization_id == org_id)
        if campaign_id:
            query = query.filter(OutreachMessageDraft.campaign_id == campaign_id)
        return query.order_by(OutreachMessageDraft.created_at.desc()).limit(limit).all()

    def get_draft(self, db: Session, org_id: UUID, item_id: UUID) -> OutreachMessageDraft:
        return self._owned(db, OutreachMessageDraft, item_id, org_id, "Message draft")

    def update_draft(self, db: Session, org_id: UUID, item_id: UUID, payload: DraftUpdate, *, actor_role: str = "buyer") -> OutreachMessageDraft:
        row = self.get_draft(db, org_id, item_id)
        if row.status in {"approved", "sent"}:
            raise OutreachConflictError("Approved or sent drafts cannot be edited.")
        for key, value in payload.model_dump(exclude_unset=True).items():
            setattr(row, key, value)
        try:
            apply_state_transition(
                db,
                row,
                "status",
                "draft",
                workflow="outreach_draft",
                actor_role=actor_role,
                resource_type="outreach_message_draft",
                resource_id=row.id,
                actor_org_id=org_id,
                metadata={"trigger": "draft_edited"},
            )
        except TransitionViolation as exc:
            raise OutreachConflictError(str(exc)) from exc
        row.approved_by_user_id = None
        row.approved_at = None
        self._commit(db, row)
        return row

    def delete_draft(self, db: Session, org_id: UUID, item_id: UUID) -> None:
        db.delete(self.get_draft(db, org_id, item_id))
        self._commit(db)

    def approve_draft(self, db: Session, org_id: UUID, item_id: UUID, user_id: UUID, *, confirmed: bool, note: str | None, actor_role: str = "buyer") -> OutreachMessageDraft:
        row = self.get_draft(db, org_id, item_id)
        if not confirmed:
            self._record(db, org_id, user_id, item_id, "rejected", note)
            row.status = "rejected"
            self._commit(db, row)
            raise ApprovalRequiredError("Explicit human approval is required before any send.")
        prospect = self.prospect(db, org_id, row.prospect_id)
        if not prospect.opt_in_verified or prospect.contact_status != "verified":
            raise OutreachConflictError("Verified contact status and opt-in are required before approval.")
        try:
            apply_state_transition(
                db,
                row,
                "status",
                "approved",
                workflow="outreach_draft",
                actor_role=actor_role,
                resource_type="outreach_message_draft",
                resource_id=row.id,
                actor_user_id=user_id,
                actor_org_id=org_id,
                metadata={"trigger": "human_approval"},
            )
        except TransitionViolation as exc:
            raise OutreachConflictError(str(exc)) from exc
        row.approved_by_user_id = user_id
        row.approved_at = _now()
        self._record(db, org_id, user_id, item_id, "approved", note)
        self._commit(db, row)
        return row

    def reject_draft(self, db: Session, org_id: UUID, item_id: UUID, user_id: UUID, note: str, *, actor_role: str = "buyer") -> OutreachMessageDraft:
        row = self.get_draft(db, org_id, item_id)
        if row.status == "sent":
            raise OutreachConflictError("Sent drafts cannot be rejected.")
        try:
            apply_state_transition(
                db,
                row,
                "status",
                "rejected",
                workflow="outreach_draft",
                actor_role=actor_role,
                resource_type="outreach_message_draft",
                resource_id=row.id,
                actor_user_id=user_id,
                actor_org_id=org_id,
                metadata={"trigger": "human_rejection"},
            )
        except TransitionViolation as exc:
            raise OutreachConflictError(str(exc)) from exc
        row.error_message = note
        self._record(db, org_id, user_id, item_id, "rejected", note)
        self._commit(db, row)
        return row

    def dry_run_send(self, db: Session, org_id: UUID, item_id: UUID) -> dict[str, Any]:
        row = self.get_draft(db, org_id, item_id)
        if row.status != "approved" or not row.approved_by_user_id or not row.approved_at:
            raise ApprovalRequiredError("Manual human approval is required before any message can be sent.")
        prospect = self.prospect(db, org_id, row.prospect_id)
        if not prospect.opt_in_verified or prospect.contact_status != "verified":
            raise OutreachConflictError("Recipient is not verified and opted in; delivery is blocked.")
        approval = db.query(ApprovalEvent).filter(
            ApprovalEvent.organization_id == org_id,
            ApprovalEvent.actor_user_id == row.approved_by_user_id,
            ApprovalEvent.action_type == "outreach_send",
            ApprovalEvent.target_type == "outreach_message_draft",
            ApprovalEvent.target_id == str(row.id),
            ApprovalEvent.decision == "approved",
        ).order_by(ApprovalEvent.created_at.desc()).first()
        if approval is None:
            raise ApprovalRequiredError("Persisted approval record is missing; delivery is blocked.")
        return {"draft_id": row.id, "status": "dry_run", "would_send": True,
                "recipient_email": row.recipient_email, "subject": row.subject,
                "approval_id": approval.id, "message": "Dry run only; no external email was sent."}

    @staticmethod
    def _record(db: Session, org_id: UUID, user_id: UUID, draft_id: UUID, decision: str, note: str | None) -> None:
        db.add(ApprovalEvent(organization_id=org_id, actor_user_id=user_id, action_type="outreach_send",
                             target_type="outreach_message_draft", target_id=str(draft_id), decision=decision, notes=note))
