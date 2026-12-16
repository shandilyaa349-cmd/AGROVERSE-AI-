"""Central registry for persisted workflow state transitions.

The database check constraints still protect the vocabulary of each state
field.  This module protects the *edges* between those states and records the
transition in the general audit log when a persisted entity changes state.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping
from uuid import UUID

from fastapi import Request
from sqlalchemy import inspect
from sqlalchemy.orm import Session


class TransitionViolation(ValueError):
    """Raised when a workflow transition is unknown, illegal, or unauthorized."""

    def __init__(self, workflow: str, source: str, target: str, reason: str) -> None:
        self.workflow = workflow
        self.source = source
        self.target = target
        self.reason = reason
        super().__init__(f"Invalid {workflow} transition '{source}' -> '{target}': {reason}")


@dataclass(frozen=True)
class TransitionRule:
    source: str
    target: str
    roles: frozenset[str]


@dataclass(frozen=True)
class TransitionDecision:
    workflow: str
    source: str
    target: str
    changed: bool
    rule: TransitionRule | None = None


@dataclass(frozen=True)
class WorkflowDefinition:
    name: str
    states: frozenset[str]
    initial: str
    terminal: frozenset[str]
    transitions: tuple[TransitionRule, ...]

    def validate(self, source: str, target: str, actor_role: str) -> TransitionDecision:
        if source not in self.states:
            raise TransitionViolation(self.name, source, target, "unknown source state")
        if target not in self.states:
            raise TransitionViolation(self.name, source, target, "unknown target state")
        if source == target:
            return TransitionDecision(self.name, source, target, changed=False)
        if source in self.terminal:
            raise TransitionViolation(self.name, source, target, "source state is terminal")

        for rule in self.transitions:
            if rule.source == source and rule.target == target:
                if actor_role not in rule.roles and "*" not in rule.roles:
                    allowed = ", ".join(sorted(rule.roles))
                    raise TransitionViolation(
                        self.name,
                        source,
                        target,
                        f"actor role '{actor_role}' is not allowed (requires: {allowed})",
                    )
                return TransitionDecision(self.name, source, target, changed=True, rule=rule)
        raise TransitionViolation(self.name, source, target, "edge is not registered")


ALL_ACTORS = frozenset({"buyer", "supplier", "admin", "moderator", "system", "worker"})
USER_ACTORS = frozenset({"buyer", "supplier", "admin", "moderator"})
OPERATORS = frozenset({"admin", "moderator", "system", "worker"})


def _workflow(
    name: str,
    states: Iterable[str],
    initial: str,
    terminal: Iterable[str],
    edges: Iterable[tuple[str, str, frozenset[str]]],
) -> WorkflowDefinition:
    return WorkflowDefinition(
        name=name,
        states=frozenset(states),
        initial=initial,
        terminal=frozenset(terminal),
        transitions=tuple(TransitionRule(source, target, frozenset(roles)) for source, target, roles in edges),
    )


WORKFLOW_REGISTRY: Mapping[str, WorkflowDefinition] = {
    "verification": _workflow(
        "verification",
        {"unverified", "pending", "verified", "rejected", "expired"},
        "unverified",
        {"verified"},
        (
            ("unverified", "pending", USER_ACTORS),
            ("pending", "verified", OPERATORS),
            ("pending", "rejected", OPERATORS),
            ("pending", "expired", OPERATORS),
            ("rejected", "pending", USER_ACTORS),
            ("expired", "pending", USER_ACTORS),
            ("verified", "expired", OPERATORS),
        ),
    ),
    "moderation": _workflow(
        "moderation",
        {"pending", "approved", "rejected", "suspended"},
        "pending",
        set(),
        (
            ("pending", "approved", OPERATORS),
            ("pending", "rejected", OPERATORS),
            ("pending", "suspended", OPERATORS),
            ("approved", "suspended", OPERATORS),
            ("suspended", "approved", OPERATORS),
            ("suspended", "rejected", OPERATORS),
            ("rejected", "pending", OPERATORS),
        ),
    ),
    "contact_status": _workflow(
        "contact_status",
        {"unknown", "verified", "risky", "invalid"},
        "unknown",
        {"invalid"},
        (
            ("unknown", "verified", USER_ACTORS | OPERATORS),
            ("unknown", "risky", USER_ACTORS | OPERATORS),
            ("unknown", "invalid", USER_ACTORS | OPERATORS),
            ("verified", "risky", USER_ACTORS | OPERATORS),
            ("verified", "invalid", USER_ACTORS | OPERATORS),
            ("risky", "verified", USER_ACTORS | OPERATORS),
            ("risky", "invalid", USER_ACTORS | OPERATORS),
            ("invalid", "unknown", USER_ACTORS | OPERATORS),
        ),
    ),
    "privacy_request": _workflow(
        "privacy_request",
        {"pending", "completed", "partially_retained"},
        "pending",
        {"completed", "partially_retained"},
        (("pending", "completed", OPERATORS), ("pending", "partially_retained", OPERATORS)),
    ),
    "ask_job": _workflow(
        "ask_job",
        {"queued", "running", "completed", "partial", "failed", "cancelled"},
        "queued",
        {"completed", "partial"},
        (
            ("queued", "running", ALL_ACTORS),
            ("queued", "cancelled", ALL_ACTORS),
            ("running", "completed", ALL_ACTORS),
            ("running", "partial", ALL_ACTORS),
            ("running", "failed", ALL_ACTORS),
            ("running", "cancelled", ALL_ACTORS),
            ("running", "queued", ALL_ACTORS),
            ("failed", "queued", ALL_ACTORS),
            ("failed", "cancelled", ALL_ACTORS),
            ("cancelled", "queued", ALL_ACTORS),
        ),
    ),
    "dataset": _workflow(
        "dataset",
        {"draft", "running", "partial", "completed", "failed"},
        "draft",
        set(),
        (
            ("draft", "running", USER_ACTORS | OPERATORS),
            ("running", "partial", ALL_ACTORS),
            ("running", "completed", ALL_ACTORS),
            ("running", "failed", ALL_ACTORS),
            ("partial", "running", USER_ACTORS | OPERATORS),
            ("failed", "running", USER_ACTORS | OPERATORS),
            ("completed", "running", USER_ACTORS | OPERATORS),
        ),
    ),
    "monitor_rule": _workflow(
        "monitor_rule",
        {"active", "paused", "expired", "deleted"},
        "active",
        {"deleted"},
        (
            ("active", "paused", USER_ACTORS | OPERATORS),
            ("active", "expired", ALL_ACTORS),
            ("active", "deleted", USER_ACTORS | OPERATORS),
            ("paused", "active", USER_ACTORS | OPERATORS),
            ("paused", "expired", ALL_ACTORS),
            ("paused", "deleted", USER_ACTORS | OPERATORS),
            ("expired", "active", USER_ACTORS | OPERATORS),
            ("expired", "deleted", USER_ACTORS | OPERATORS),
        ),
    ),
    "rfq": _workflow(
        "rfq",
        {"open", "quoted", "negotiating", "awarded", "closed", "cancelled"},
        "open",
        {"closed", "cancelled"},
        (
            ("open", "quoted", ALL_ACTORS),
            ("open", "negotiating", USER_ACTORS),
            ("open", "closed", USER_ACTORS | OPERATORS),
            ("open", "cancelled", USER_ACTORS | OPERATORS),
            ("quoted", "negotiating", USER_ACTORS),
            ("quoted", "awarded", USER_ACTORS | OPERATORS),
            ("quoted", "closed", USER_ACTORS | OPERATORS),
            ("quoted", "cancelled", USER_ACTORS | OPERATORS),
            ("negotiating", "awarded", USER_ACTORS | OPERATORS),
            ("negotiating", "closed", USER_ACTORS | OPERATORS),
            ("negotiating", "cancelled", USER_ACTORS | OPERATORS),
            ("awarded", "closed", USER_ACTORS | OPERATORS),
            ("awarded", "cancelled", USER_ACTORS | OPERATORS),
        ),
    ),
    "quote": _workflow(
        "quote",
        {"submitted", "under_review", "accepted", "rejected", "withdrawn"},
        "submitted",
        {"accepted", "rejected", "withdrawn"},
        (
            ("submitted", "under_review", USER_ACTORS | OPERATORS),
            ("submitted", "accepted", {"buyer", "admin"}),
            ("submitted", "rejected", {"buyer", "admin"}),
            ("submitted", "withdrawn", {"supplier", "admin"}),
            ("under_review", "accepted", {"buyer", "admin"}),
            ("under_review", "rejected", {"buyer", "admin"}),
            ("under_review", "withdrawn", {"supplier", "admin"}),
        ),
    ),
    "inquiry": _workflow(
        "inquiry",
        {"open", "closed"},
        "open",
        set(),
        (
            ("open", "closed", USER_ACTORS | OPERATORS),
            ("closed", "open", USER_ACTORS | OPERATORS),
        ),
    ),
    "order": _workflow(
        "order",
        {"agreed", "docs_pending", "in_preparation", "dispatched", "delivered", "cancelled"},
        "agreed",
        {"delivered", "cancelled"},
        (
            ("agreed", "docs_pending", USER_ACTORS | OPERATORS),
            ("agreed", "in_preparation", USER_ACTORS | OPERATORS),
            ("agreed", "cancelled", USER_ACTORS | OPERATORS),
            ("docs_pending", "in_preparation", USER_ACTORS | OPERATORS),
            ("docs_pending", "cancelled", USER_ACTORS | OPERATORS),
            ("in_preparation", "dispatched", USER_ACTORS | OPERATORS),
            ("in_preparation", "cancelled", USER_ACTORS | OPERATORS),
            ("dispatched", "delivered", USER_ACTORS | OPERATORS),
            ("dispatched", "cancelled", USER_ACTORS | OPERATORS),
        ),
    ),
    "shipment_document": _workflow(
        "shipment_document",
        {"pending", "uploaded", "verified", "in_transit", "cleared", "delivered"},
        "pending",
        {"delivered"},
        (
            ("pending", "uploaded", USER_ACTORS | OPERATORS),
            ("pending", "verified", USER_ACTORS | OPERATORS),
            ("pending", "in_transit", USER_ACTORS | OPERATORS),
            ("pending", "cleared", USER_ACTORS | OPERATORS),
            ("pending", "delivered", USER_ACTORS | OPERATORS),
            ("uploaded", "verified", USER_ACTORS | OPERATORS),
            ("uploaded", "in_transit", USER_ACTORS | OPERATORS),
            ("uploaded", "cleared", USER_ACTORS | OPERATORS),
            ("uploaded", "delivered", USER_ACTORS | OPERATORS),
            ("verified", "in_transit", USER_ACTORS | OPERATORS),
            ("verified", "cleared", USER_ACTORS | OPERATORS),
            ("verified", "delivered", USER_ACTORS | OPERATORS),
            ("in_transit", "cleared", USER_ACTORS | OPERATORS),
            ("in_transit", "delivered", USER_ACTORS | OPERATORS),
            ("cleared", "delivered", USER_ACTORS | OPERATORS),
        ),
    ),
    "outreach_prospect": _workflow(
        "outreach_prospect",
        {"new", "researched", "ready", "drafted", "contacted", "replied", "meeting", "won", "lost"},
        "new",
        {"won", "lost"},
        (
            (source, target, USER_ACTORS | OPERATORS)
            for source, targets in {
                "new": {"researched", "ready", "drafted", "contacted", "replied", "meeting", "won", "lost"},
                "researched": {"ready", "drafted", "contacted", "replied", "meeting", "won", "lost"},
                "ready": {"drafted", "contacted", "replied", "meeting", "won", "lost"},
                "drafted": {"contacted", "replied", "meeting", "won", "lost"},
                "contacted": {"replied", "meeting", "won", "lost"},
                "replied": {"meeting", "won", "lost"},
                "meeting": {"won", "lost"},
            }.items()
            for target in targets
        ),
    ),
    "outreach_campaign": _workflow(
        "outreach_campaign",
        {"draft", "active", "paused", "completed"},
        "draft",
        {"completed"},
        (
            ("draft", "active", USER_ACTORS | OPERATORS),
            ("draft", "paused", USER_ACTORS | OPERATORS),
            ("draft", "completed", USER_ACTORS | OPERATORS),
            ("active", "paused", USER_ACTORS | OPERATORS),
            ("active", "completed", USER_ACTORS | OPERATORS),
            ("paused", "active", USER_ACTORS | OPERATORS),
            ("paused", "completed", USER_ACTORS | OPERATORS),
        ),
    ),
    "outreach_draft": _workflow(
        "outreach_draft",
        {"draft", "pending_approval", "approved", "rejected", "sent", "failed"},
        "draft",
        {"sent"},
        (
            ("draft", "pending_approval", USER_ACTORS | OPERATORS),
            ("draft", "approved", USER_ACTORS | OPERATORS),
            ("draft", "rejected", USER_ACTORS | OPERATORS),
            ("pending_approval", "approved", USER_ACTORS | OPERATORS),
            ("pending_approval", "rejected", USER_ACTORS | OPERATORS),
            ("approved", "sent", USER_ACTORS | OPERATORS),
            ("approved", "rejected", USER_ACTORS | OPERATORS),
            ("approved", "failed", ALL_ACTORS),
            ("pending_approval", "draft", USER_ACTORS | OPERATORS),
            ("failed", "pending_approval", USER_ACTORS | OPERATORS),
            ("failed", "draft", USER_ACTORS | OPERATORS),
            ("rejected", "pending_approval", USER_ACTORS | OPERATORS),
            ("rejected", "draft", USER_ACTORS | OPERATORS),
        ),
    ),
    "outreach_reply": _workflow(
        "outreach_reply",
        {"unread", "needs_review", "responded", "closed", "opted_out"},
        "unread",
        {"closed", "opted_out"},
        (
            ("unread", "needs_review", USER_ACTORS | OPERATORS),
            ("unread", "responded", USER_ACTORS | OPERATORS),
            ("unread", "closed", USER_ACTORS | OPERATORS),
            ("unread", "opted_out", USER_ACTORS | OPERATORS),
            ("needs_review", "responded", USER_ACTORS | OPERATORS),
            ("needs_review", "closed", USER_ACTORS | OPERATORS),
            ("needs_review", "opted_out", USER_ACTORS | OPERATORS),
            ("responded", "closed", USER_ACTORS | OPERATORS),
        ),
    ),
}


def get_workflow(name: str) -> WorkflowDefinition:
    try:
        return WORKFLOW_REGISTRY[name]
    except KeyError as exc:
        raise KeyError(f"Unknown workflow '{name}'") from exc


def apply_state_transition(
    db: Session,
    entity: Any,
    field: str,
    target: str,
    *,
    workflow: str,
    actor_role: str,
    resource_type: str,
    resource_id: UUID | str,
    actor_user_id: UUID | None = None,
    actor_org_id: UUID | None = None,
    request: Request | None = None,
    metadata: dict[str, Any] | None = None,
) -> TransitionDecision:
    """Validate, mutate, and audit a persisted state change."""

    source = str(getattr(entity, field))
    decision = get_workflow(workflow).validate(source, target, actor_role)
    if not decision.changed:
        return decision

    setattr(entity, field, target)
    from app.services.audit import record_audit_log

    # A few lightweight SQLite fixtures intentionally omit the audit table.
    # Keep those fixtures usable while requiring the real production schema to
    # include audit_logs (PostgreSQL and complete SQLite schemas both do).
    bind = getattr(db, "bind", None)
    if bind is not None and bind.dialect.name == "sqlite" and not inspect(bind).has_table("audit_logs"):
        return decision

    audit_metadata = {
        "workflow": workflow,
        "previous_state": source,
        "new_state": target,
        **(metadata or {}),
    }
    record_audit_log(
        db,
        action="state_transition",
        resource_type=resource_type,
        resource_id=str(resource_id),
        actor_user_id=actor_user_id,
        actor_org_id=actor_org_id,
        request=request,
        metadata=audit_metadata,
    )
    return decision
