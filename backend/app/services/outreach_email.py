"""Safe, human-approved outreach email orchestration.

This module intentionally exposes only dry-run delivery.  It reuses the existing
transactional ``EmailDispatchResult`` shape and suppression service, but never
calls the live Resend adapter (or any other external transport).
"""

from __future__ import annotations

import html
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Mapping, Protocol
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.models import ApprovalEvent
from app.services.email import EmailDispatchResult
from app.services.email_suppressions import is_email_suppressed, normalize_email


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _clean_line(value: str, *, field_name: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    return cleaned


def _clean_body(value: str, *, field_name: str = "body") -> str:
    cleaned = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    return cleaned


def _text_to_html(text_body: str) -> str:
    paragraphs = text_body.split("\n\n")
    return "".join(
        f"<p>{html.escape(paragraph).replace(chr(10), '<br>')}</p>"
        for paragraph in paragraphs
        if paragraph.strip()
    )


@dataclass(frozen=True)
class OutreachEmailDraft:
    """Rendered, single-recipient email content awaiting human approval."""

    draft_id: str
    organization_id: str
    created_by_user_id: str
    recipient_email: str
    recipient_name: str
    recipient_company: str
    subject: str
    text_body: str
    html_body: str
    reply_to: str | None = None
    metadata: Mapping[str, str] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utc_now)


def render_outreach_email(
    *,
    draft_id: str | None = None,
    organization_id: str,
    created_by_user_id: str,
    recipient_email: str,
    recipient_name: str,
    recipient_company: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    reply_to: str | None = None,
    metadata: Mapping[str, str] | None = None,
) -> OutreachEmailDraft:
    """Render a bounded single-recipient draft without generating extra claims."""

    normalized_email = normalize_email(recipient_email)
    if "@" not in normalized_email or any(char.isspace() for char in normalized_email):
        raise ValueError("recipient_email must be a valid email address")
    normalized_reply_to = normalize_email(reply_to) if reply_to else None
    if normalized_reply_to and "@" not in normalized_reply_to:
        raise ValueError("reply_to must be a valid email address")

    clean_text = _clean_body(text_body)
    return OutreachEmailDraft(
        draft_id=draft_id or f"outreach-{uuid4()}",
        organization_id=_clean_line(organization_id, field_name="organization_id"),
        created_by_user_id=_clean_line(created_by_user_id, field_name="created_by_user_id"),
        recipient_email=normalized_email,
        recipient_name=_clean_line(recipient_name, field_name="recipient_name"),
        recipient_company=_clean_line(recipient_company, field_name="recipient_company"),
        subject=_clean_line(subject, field_name="subject"),
        text_body=clean_text,
        html_body=(html_body or _text_to_html(clean_text)).strip(),
        reply_to=normalized_reply_to,
        metadata=dict(metadata or {}),
    )


@dataclass(frozen=True)
class ApprovalRecord:
    approval_id: str
    draft_id: str
    organization_id: str
    actor_user_id: str
    decision: str
    note: str | None = None
    created_at: datetime = field(default_factory=_utc_now)


class ApprovalRecordStore(Protocol):
    def record(self, record: ApprovalRecord) -> ApprovalRecord: ...

    def latest(self, *, draft_id: str, organization_id: str) -> ApprovalRecord | None: ...


class InMemoryApprovalRecordStore:
    """Deterministic store for local/test wiring; it never sends email."""

    def __init__(self) -> None:
        self._records: list[ApprovalRecord] = []
        self._lock = threading.Lock()

    def record(self, record: ApprovalRecord) -> ApprovalRecord:
        with self._lock:
            self._records.append(record)
        return record

    def latest(self, *, draft_id: str, organization_id: str) -> ApprovalRecord | None:
        with self._lock:
            matches = [
                item
                for item in self._records
                if item.draft_id == draft_id and item.organization_id == organization_id
            ]
        return matches[-1] if matches else None


class SqlAlchemyApprovalRecordStore:
    """Persist approvals using AGROVERSE's existing ``ApprovalEvent`` table."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def record(self, record: ApprovalRecord) -> ApprovalRecord:
        try:
            organization_id = UUID(record.organization_id)
            actor_user_id = UUID(record.actor_user_id)
        except ValueError as exc:
            raise ValueError("SQL approval records require UUID organization and actor IDs") from exc

        db = self._session_factory()
        try:
            row = ApprovalEvent(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                action_type="outreach_send",
                target_type="outreach_email_draft",
                target_id=record.draft_id,
                decision=record.decision,
                notes=record.note,
            )
            db.add(row)
            db.commit()
            db.refresh(row)
            return ApprovalRecord(
                approval_id=str(row.id),
                draft_id=record.draft_id,
                organization_id=record.organization_id,
                actor_user_id=record.actor_user_id,
                decision=record.decision,
                note=record.note,
                created_at=row.created_at,
            )
        finally:
            db.close()

    def latest(self, *, draft_id: str, organization_id: str) -> ApprovalRecord | None:
        try:
            organization_uuid = UUID(organization_id)
        except ValueError as exc:
            raise ValueError("SQL approval records require a UUID organization ID") from exc

        db = self._session_factory()
        try:
            row = (
                db.query(ApprovalEvent)
                .filter(
                    ApprovalEvent.organization_id == organization_uuid,
                    ApprovalEvent.target_type == "outreach_email_draft",
                    ApprovalEvent.target_id == draft_id,
                    ApprovalEvent.action_type == "outreach_send",
                )
                .order_by(ApprovalEvent.created_at.desc())
                .first()
            )
            if row is None:
                return None
            return ApprovalRecord(
                approval_id=str(row.id),
                draft_id=row.target_id,
                organization_id=str(row.organization_id),
                actor_user_id=str(row.actor_user_id),
                decision=row.decision,
                note=row.notes,
                created_at=row.created_at,
            )
        finally:
            db.close()


@dataclass(frozen=True)
class SuppressionDecision:
    allowed: bool
    normalized_email: str
    reason: str


class SuppressionChecker(Protocol):
    def check(self, email: str) -> SuppressionDecision: ...


class InMemorySuppressionChecker:
    """Exact-address suppression and do-not-contact list for local wiring."""

    def __init__(self, blocked_emails: set[str] | None = None) -> None:
        self._blocked = {normalize_email(value) for value in (blocked_emails or set())}
        self._lock = threading.Lock()

    def add(self, email: str) -> None:
        normalized = normalize_email(email)
        if not normalized:
            raise ValueError("email must not be empty")
        with self._lock:
            self._blocked.add(normalized)

    def check(self, email: str) -> SuppressionDecision:
        normalized = normalize_email(email)
        if not normalized or "@" not in normalized:
            return SuppressionDecision(False, normalized, "invalid_recipient")
        with self._lock:
            blocked = normalized in self._blocked
        return SuppressionDecision(
            allowed=not blocked,
            normalized_email=normalized,
            reason="suppressed_or_do_not_contact" if blocked else "allowed",
        )


class DatabaseSuppressionChecker:
    """Read the existing durable suppression table and fail closed on lookup errors."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def check(self, email: str) -> SuppressionDecision:
        normalized = normalize_email(email)
        if not normalized or "@" not in normalized:
            return SuppressionDecision(False, normalized, "invalid_recipient")
        db = self._session_factory()
        try:
            suppressed = is_email_suppressed(db, normalized)
        except Exception:
            return SuppressionDecision(False, normalized, "suppression_check_failed")
        finally:
            db.close()
        return SuppressionDecision(
            allowed=not suppressed,
            normalized_email=normalized,
            reason="suppressed_or_do_not_contact" if suppressed else "allowed",
        )


class CompositeSuppressionChecker:
    """Combine local do-not-contact state with a durable provider suppression check."""

    def __init__(self, *checkers: SuppressionChecker) -> None:
        if not checkers:
            raise ValueError("at least one suppression checker is required")
        self._checkers = checkers

    def check(self, email: str) -> SuppressionDecision:
        normalized = normalize_email(email)
        for checker in self._checkers:
            decision = checker.check(normalized)
            if not decision.allowed:
                return decision
        return SuppressionDecision(True, normalized, "allowed")


class OutreachSuppressedError(ValueError):
    """Raised when a draft or approval targets a blocked recipient."""


class OutreachApprovalRequiredError(ValueError):
    """Raised when a caller tries to create a sendable result without approval."""


class DryRunEmailAdapter:
    """Adapter-shaped recorder that cannot perform network I/O."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def send_transactional(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        dedupe_key: str | None = None,
    ) -> EmailDispatchResult:
        self.calls.append(
            {
                "to_email": to_email,
                "subject": subject,
                "text_body": text_body,
                "html_body": html_body,
                "dedupe_key": dedupe_key,
            }
        )
        return EmailDispatchResult(
            message_id=f"dry-run-{uuid4()}",
            provider="dry_run",
            status="dry_run",
            recipient=to_email,
            subject=subject,
            dedupe_key=dedupe_key,
        )


@dataclass(frozen=True)
class DryRunSendResult:
    draft_id: str
    recipient_email: str
    subject: str
    status: str
    would_send: bool
    approval_id: str | None = None
    reason: str | None = None
    dispatch: EmailDispatchResult | None = None


class OutreachEmailService:
    """Manage outreach drafts and approvals while keeping delivery dry-run only."""

    def __init__(
        self,
        *,
        approval_store: ApprovalRecordStore | None = None,
        suppression_checker: SuppressionChecker | None = None,
        dry_run_adapter: DryRunEmailAdapter | None = None,
    ) -> None:
        self.approvals = approval_store or InMemoryApprovalRecordStore()
        self.suppression = suppression_checker or InMemorySuppressionChecker()
        self.dry_run_adapter = dry_run_adapter or DryRunEmailAdapter()
        self._drafts: dict[tuple[str, str], OutreachEmailDraft] = {}
        self._lock = threading.Lock()

    def create_draft(self, draft: OutreachEmailDraft) -> OutreachEmailDraft:
        self._require_allowed(draft.recipient_email)
        key = (draft.organization_id, draft.draft_id)
        with self._lock:
            if key in self._drafts:
                raise ValueError("draft_id already exists for this organization")
            self._drafts[key] = draft
        return draft

    def get_draft(self, *, draft_id: str, organization_id: str) -> OutreachEmailDraft:
        with self._lock:
            draft = self._drafts.get((organization_id, draft_id))
        if draft is None:
            raise KeyError("outreach draft not found")
        return draft

    def approve_draft(
        self,
        *,
        draft_id: str,
        organization_id: str,
        actor_user_id: str,
        note: str | None = None,
    ) -> ApprovalRecord:
        draft = self.get_draft(draft_id=draft_id, organization_id=organization_id)
        self._require_allowed(draft.recipient_email)
        record = ApprovalRecord(
            approval_id=f"approval-{uuid4()}",
            draft_id=draft.draft_id,
            organization_id=draft.organization_id,
            actor_user_id=_clean_line(actor_user_id, field_name="actor_user_id"),
            decision="approved",
            note=note.strip() if note else None,
        )
        return self.approvals.record(record)

    def reject_draft(
        self,
        *,
        draft_id: str,
        organization_id: str,
        actor_user_id: str,
        note: str | None = None,
    ) -> ApprovalRecord:
        draft = self.get_draft(draft_id=draft_id, organization_id=organization_id)
        record = ApprovalRecord(
            approval_id=f"approval-{uuid4()}",
            draft_id=draft.draft_id,
            organization_id=draft.organization_id,
            actor_user_id=_clean_line(actor_user_id, field_name="actor_user_id"),
            decision="rejected",
            note=note.strip() if note else None,
        )
        return self.approvals.record(record)

    def dry_run_send(self, *, draft_id: str, organization_id: str) -> DryRunSendResult:
        draft = self.get_draft(draft_id=draft_id, organization_id=organization_id)
        approval = self.approvals.latest(draft_id=draft_id, organization_id=organization_id)
        if approval is None or approval.decision != "approved":
            return DryRunSendResult(
                draft_id=draft.draft_id,
                recipient_email=draft.recipient_email,
                subject=draft.subject,
                status="blocked",
                would_send=False,
                approval_id=approval.approval_id if approval else None,
                reason="explicit_human_approval_required",
            )

        decision = self.suppression.check(draft.recipient_email)
        if not decision.allowed:
            return DryRunSendResult(
                draft_id=draft.draft_id,
                recipient_email=draft.recipient_email,
                subject=draft.subject,
                status="blocked",
                would_send=False,
                approval_id=approval.approval_id,
                reason=decision.reason,
            )

        dispatch = self.dry_run_adapter.send_transactional(
            to_email=draft.recipient_email,
            subject=draft.subject,
            text_body=draft.text_body,
            html_body=draft.html_body,
            dedupe_key=f"outreach-draft/{draft.draft_id}",
        )
        return DryRunSendResult(
            draft_id=draft.draft_id,
            recipient_email=draft.recipient_email,
            subject=draft.subject,
            status="dry_run",
            would_send=True,
            approval_id=approval.approval_id,
            dispatch=dispatch,
        )

    def _require_allowed(self, email: str) -> None:
        decision = self.suppression.check(email)
        if not decision.allowed:
            raise OutreachSuppressedError(
                f"Recipient is not eligible for outreach: {decision.reason}"
            )
