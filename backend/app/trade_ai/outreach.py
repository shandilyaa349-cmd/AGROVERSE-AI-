"""User-controlled outreach draft generation with strict manual approval gate.

Safety & compliance invariants:
1. Bulk/mass unsolicited outreach is strictly prohibited (BulkOutreachProhibitedError).
2. Recipients must have opt_in_verified=True and not appear on the opt-out list.
3. Creating or editing a draft NEVER sends an external email or message.
4. Sending requires an explicit separate manual approval step (approved_by_user_id +
   approval_confirmed=True + status == APPROVED) before calling the transport adapter.
"""

from __future__ import annotations

import threading
from typing import Protocol
from uuid import uuid4

from .ai_adapter import AIAdapterManager
from .schemas import (
    OutreachApprovalRequest,
    OutreachChannel,
    OutreachDraftCreate,
    OutreachDraftEdit,
    OutreachDraftRecord,
    OutreachDraftStatus,
    OutreachSendResult,
    utc_now,
)
from .taxonomy import validate_agricultural_item


class BulkOutreachProhibitedError(ValueError):
    """Raised when bulk or multi-recipient outreach is attempted."""


class OptOutViolationError(ValueError):
    """Raised when recipient lacks opt-in verification or has opted out."""


class ApprovalRequiredError(RuntimeError):
    """Raised when send is attempted without explicit manual approval."""


class OutreachPermissionError(PermissionError):
    """Raised on cross-tenant/unauthorized draft access."""


class OutreachTransport(Protocol):
    """Protocol implemented by @backend transactional email or messaging transport."""

    def send_one(
        self,
        *,
        channel: OutreachChannel,
        recipient_contact: str,
        recipient_company: str,
        subject: str,
        body: str,
        draft_id: str,
        org_id: str,
    ) -> str:
        """Deliver a single manually approved outreach message and return a receipt ID."""
        ...


class LocalOutboxTransport:
    """Safe local in-memory outbox for isolated testing (never sends real external mail)."""

    def __init__(self) -> None:
        self.sent_messages: list[dict[str, str]] = []

    def send_one(
        self,
        *,
        channel: OutreachChannel,
        recipient_contact: str,
        recipient_company: str,
        subject: str,
        body: str,
        draft_id: str,
        org_id: str,
    ) -> str:
        receipt_id = f"local-outbox-{uuid4()}"
        self.sent_messages.append(
            {
                "receipt_id": receipt_id,
                "draft_id": draft_id,
                "org_id": org_id,
                "channel": channel.value,
                "recipient_contact": recipient_contact,
                "recipient_company": recipient_company,
                "subject": subject,
                "body": body,
            }
        )
        return receipt_id


class OutreachDraftStore(Protocol):
    """Persistence interface so @backend can supply SQLAlchemy storage."""

    def save(self, draft: OutreachDraftRecord) -> OutreachDraftRecord: ...

    def get(self, draft_id: str) -> OutreachDraftRecord | None: ...

    def list_for_org(self, org_id: str) -> list[OutreachDraftRecord]: ...

    def add_opt_out(self, contact_value: str) -> None: ...

    def is_opted_out(self, contact_value: str) -> bool: ...


class InMemoryOutreachDraftStore:
    """Thread-safe in-memory outreach draft store used for isolated unit tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._drafts: dict[str, OutreachDraftRecord] = {}
        self._opt_out_contacts: set[str] = set()

    def save(self, draft: OutreachDraftRecord) -> OutreachDraftRecord:
        with self._lock:
            self._drafts[draft.draft_id] = draft.model_copy(deep=True)
            return draft.model_copy(deep=True)

    def get(self, draft_id: str) -> OutreachDraftRecord | None:
        with self._lock:
            found = self._drafts.get(draft_id)
            return found.model_copy(deep=True) if found else None

    def list_for_org(self, org_id: str) -> list[OutreachDraftRecord]:
        with self._lock:
            items = [d.model_copy(deep=True) for d in self._drafts.values() if d.org_id == org_id]
        items.sort(key=lambda d: d.created_at, reverse=True)
        return items

    def add_opt_out(self, contact_value: str) -> None:
        normalized = contact_value.strip().lower()
        if normalized:
            with self._lock:
                self._opt_out_contacts.add(normalized)

    def is_opted_out(self, contact_value: str) -> bool:
        with self._lock:
            return contact_value.strip().lower() in self._opt_out_contacts


class OutreachDraftService:
    """Manages outreach draft lifecycle with mandatory manual approval before send."""

    def __init__(
        self,
        *,
        ai_manager: AIAdapterManager | None = None,
        transport: OutreachTransport | None = None,
        store: OutreachDraftStore | None = None,
    ) -> None:
        self.ai_manager = ai_manager or AIAdapterManager()
        self.transport: OutreachTransport = transport or LocalOutboxTransport()
        self.store: OutreachDraftStore = store or InMemoryOutreachDraftStore()

    def register_opt_out(self, contact_value: str) -> None:
        """Record an opt-out contact so future drafts and sends are blocked."""
        self.store.add_opt_out(contact_value)

    def is_opted_out(self, contact_value: str) -> bool:
        return self.store.is_opted_out(contact_value)

    def _validate_recipient_eligibility(self, *, contact: str, opt_in_verified: bool, is_bulk: bool) -> None:
        if is_bulk or "," in contact or ";" in contact:
            raise BulkOutreachProhibitedError(
                "Bulk or multi-recipient outreach is prohibited; drafts must target one verified recipient."
            )
        if not opt_in_verified:
            raise OptOutViolationError(
                "Recipient opt_in_verified must be True before generating an outreach draft."
            )
        if self.is_opted_out(contact):
            raise OptOutViolationError(
                "Recipient has opted out and cannot receive outreach drafts or messages."
            )

    def create_draft(
        self,
        *,
        org_id: str,
        user_id: str,
        payload: OutreachDraftCreate,
    ) -> OutreachDraftRecord:
        """Generate a single-recipient outreach draft in PENDING_APPROVAL state."""
        validate_agricultural_item(hs_code=payload.hs_code, product_name=payload.product_name)
        self._validate_recipient_eligibility(
            contact=payload.recipient_contact,
            opt_in_verified=payload.opt_in_verified,
            is_bulk=payload.is_bulk,
        )

        subject = f"AGROVERSE AI Trade Inquiry: {payload.product_name} (HS {payload.hs_code})"
        deterministic_body = (
            f"Dear {payload.recipient_company} Trade Team,\n\n"
            f"We are reaching out via AGROVERSE AI regarding bulk agricultural trade for "
            f"{payload.product_name} (HS Code: {payload.hs_code}).\n"
            + (f"Target Volume: {payload.quantity_summary}\n" if payload.quantity_summary else "")
            + (f"Destination: {payload.destination_country}\n" if payload.destination_country else "")
            + (f"RFQ Reference: {payload.rfq_id}\n" if payload.rfq_id else "")
            + (f"\nAdditional Specifications:\n{payload.custom_notes}\n" if payload.custom_notes else "")
            + "\nPlease let us know your current availability, specifications, and quotation terms.\n\n"
            "Note: This message was drafted with user review and sent only upon explicit approval."
        )

        provider_used = "deterministic"
        body = deterministic_body
        if payload.use_ai:
            prompt = (
                f"Write a concise, professional B2B agricultural inquiry body (no placeholders) to "
                f"{payload.recipient_company} about {payload.product_name} (HS {payload.hs_code}), "
                f"quantity={payload.quantity_summary or 'bulk'}, destination={payload.destination_country or 'export'}. "
                f"Notes: {payload.custom_notes or 'none'}."
            )
            generated, provider_used = self.ai_manager.generate_safe(
                prompt,
                system_prompt="Draft polite, concise B2B agricultural trade inquiries. Never invent certifications or pricing.",
                max_tokens=300,
                use_ai=True,
                organization_id=org_id,
                request_type="outreach_draft",
            )
            if provider_used != "deterministic":
                body = generated

        draft = OutreachDraftRecord(
            org_id=org_id,
            created_by_user_id=user_id,
            recipient_org_id=payload.recipient_org_id,
            recipient_company=payload.recipient_company,
            recipient_contact=payload.recipient_contact,
            channel=payload.channel,
            consent_basis=payload.consent_basis,
            opt_in_verified=payload.opt_in_verified,
            product_name=payload.product_name,
            hs_code=payload.hs_code,
            rfq_id=payload.rfq_id,
            subject=subject,
            body=body,
            status=OutreachDraftStatus.PENDING_APPROVAL,
            ai_provider_used=provider_used,
            manual_approval_required=True,
            approval_confirmed=False,
        )
        return self.store.save(draft)

    def _get_owned_draft(self, draft_id: str, org_id: str) -> OutreachDraftRecord:
        draft = self.store.get(draft_id)
        if draft is None:
            raise KeyError(f"Outreach draft '{draft_id}' not found")
        if draft.org_id != org_id:
            raise OutreachPermissionError("Cross-organization access to outreach draft denied")
        return draft

    def get_draft(self, draft_id: str, *, org_id: str) -> OutreachDraftRecord:
        return self._get_owned_draft(draft_id, org_id).model_copy(deep=True)

    def list_drafts(self, *, org_id: str) -> list[OutreachDraftRecord]:
        return self.store.list_for_org(org_id)

    def edit_draft(
        self,
        draft_id: str,
        *,
        org_id: str,
        edit: OutreachDraftEdit,
    ) -> OutreachDraftRecord:
        draft = self._get_owned_draft(draft_id, org_id)
        if draft.status == OutreachDraftStatus.SENT:
            raise ValueError("Cannot edit an already sent outreach draft")
        if edit.subject is not None:
            draft.subject = edit.subject
        if edit.body is not None:
            draft.body = edit.body
        # Editing invalidates any prior approval so user must re-approve final text.
        draft.status = OutreachDraftStatus.PENDING_APPROVAL
        draft.approval_confirmed = False
        draft.approved_by_user_id = None
        draft.approved_at = None
        draft.updated_at = utc_now()
        return self.store.save(draft)

    def approve_draft(
        self,
        draft_id: str,
        *,
        org_id: str,
        approver_user_id: str,
        request: OutreachApprovalRequest,
    ) -> OutreachDraftRecord:
        draft = self._get_owned_draft(draft_id, org_id)
        if draft.status == OutreachDraftStatus.SENT:
            raise ValueError("Draft has already been sent")
        if draft.status in (OutreachDraftStatus.CANCELLED, OutreachDraftStatus.REJECTED):
            raise ValueError(f"Cannot approve draft in status '{draft.status.value}'")
        if not request.approval_confirmed:
            raise ApprovalRequiredError("Explicit approval_confirmed=True is required to approve draft")
        if self.is_opted_out(draft.recipient_contact):
            raise OptOutViolationError("Recipient opted out; cannot approve send")

        draft.status = OutreachDraftStatus.APPROVED
        draft.approval_confirmed = True
        draft.approved_by_user_id = approver_user_id
        draft.approved_at = utc_now()
        draft.approval_note = request.approval_note
        draft.updated_at = utc_now()
        return self.store.save(draft)

    def reject_draft(
        self,
        draft_id: str,
        *,
        org_id: str,
        user_id: str,
        reason: str = "Rejected by reviewer",
    ) -> OutreachDraftRecord:
        draft = self._get_owned_draft(draft_id, org_id)
        if draft.status == OutreachDraftStatus.SENT:
            raise ValueError("Cannot reject an already sent draft")
        draft.status = OutreachDraftStatus.REJECTED
        draft.approval_confirmed = False
        draft.approved_by_user_id = None
        draft.approved_at = None
        draft.rejected_by_user_id = user_id
        draft.rejection_reason = reason
        draft.updated_at = utc_now()
        return self.store.save(draft)

    def send_approved_draft(
        self,
        draft_id: str,
        *,
        org_id: str,
        sender_user_id: str,
    ) -> OutreachSendResult:
        """Send an outreach draft ONLY if explicitly approved and recipient remains eligible."""
        draft = self._get_owned_draft(draft_id, org_id)
        if draft.status != OutreachDraftStatus.APPROVED:
            raise ApprovalRequiredError(
                f"Manual approval required before send; current status is '{draft.status.value}'."
            )
        if not draft.approval_confirmed or not draft.approved_by_user_id or draft.approved_at is None:
            raise ApprovalRequiredError("Missing explicit approval record on outreach draft.")
        if self.is_opted_out(draft.recipient_contact):
            raise OptOutViolationError("Recipient opted out prior to send; delivery aborted.")

        if hasattr(self.transport, "send_one"):
            receipt_id = self.transport.send_one(
                channel=draft.channel,
                recipient_contact=draft.recipient_contact,
                recipient_company=draft.recipient_company,
                subject=draft.subject,
                body=draft.body,
                draft_id=draft.draft_id,
                org_id=org_id,
            )
        elif hasattr(self.transport, "send_single"):
            receipt_id = self.transport.send_single(
                recipient_email=draft.recipient_contact,
                subject=draft.subject,
                body=draft.body,
                metadata={
                    "draft_id": draft.draft_id,
                    "org_id": org_id,
                    "channel": draft.channel.value,
                    "recipient_company": draft.recipient_company,
                },
            )
        else:
            raise RuntimeError("Configured outreach transport lacks send_one or send_single")
        now = utc_now()
        draft.status = OutreachDraftStatus.SENT
        draft.sent_at = now
        draft.transport_receipt_id = receipt_id
        draft.updated_at = now
        self.store.save(draft)

        return OutreachSendResult(
            draft_id=draft.draft_id,
            status=draft.status,
            sent_at=now,
            transport_receipt_id=receipt_id,
            channel=draft.channel,
            recipient_company=draft.recipient_company,
        )
