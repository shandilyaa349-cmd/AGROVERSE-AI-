"""Defense-in-depth boundary for AI agents reading untrusted form, support, lead, or web content.

Prompt wording, delimiters, and regex screening are supplementary signals ONLY — never
enforcement boundaries. Security is enforced in application code via:
  1. Default-deny per-role tool allowlists (no SQL, shell, arbitrary HTTP, or unapproved send).
  2. Strict Pydantic `extra="forbid"` argument validation (rejecting injected org_id/user_id/role).
  3. Server-side SSRF URL checks and explicit email recipient domain allowlists.
  4. Per-run bounded tool-call budgets.
  5. Explicit human-approval requirement for sensitive side effects (exports / outbound actions).
  6. Safe structured audit logging without secrets or raw form payloads.
"""

from __future__ import annotations

import html
import logging
import re
import threading
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .ask_guards import _PROMPT_INJECTION_PATTERNS, PluginSecurityError, SSRFBlockedError, validate_public_url

logger = logging.getLogger("agroverse.security.agent_boundary")

AgentRole = Literal["support_triage", "lead_triage", "ask_research"]
UntrustedSourceType = Literal[
    "contact_form",
    "support_ticket",
    "lead_note",
    "email_body",
    "uploaded_document",
    "fetched_page",
]

ROLE_TOOL_ALLOWLIST: dict[AgentRole, frozenset[str]] = {
    "support_triage": frozenset({"ask_search"}),
    "lead_triage": frozenset({"ask_search", "ask_verify_company", "ask_find_buyers", "ask_find_suppliers"}),
    "ask_research": frozenset({
        "ask_search",
        "ask_fetch",
        "ask_research",
        "ask_find_buyers",
        "ask_find_suppliers",
        "ask_verify_company",
        "ask_get_job",
        "ask_export_dataset",
    }),
}

ROLE_MAX_TOOL_CALLS: dict[AgentRole, int] = {
    "support_triage": 3,
    "lead_triage": 3,
    "ask_research": 8,
}

APPROVAL_REQUIRED_TOOLS: frozenset[str] = frozenset({"ask_export_dataset"})

_FAKE_TAG_RE = re.compile(r"(?i)<\s*(/?\s*(?:system|developer|assistant|tool_call|untrusted_external_data))\s*>")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})$")
_ISO_CC_RE = re.compile(r"^[A-Za-z]{2}$")


@dataclass(frozen=True, slots=True)
class UntrustedContentEnvelope:
    """Structured wrapper keeping untrusted external data distinct from developer instructions."""

    source_type: UntrustedSourceType
    trust_level: str
    content: str
    signal_codes: tuple[str, ...]

    def to_message_block(self) -> dict[str, Any]:
        return {
            "role": "user",
            "trust_level": self.trust_level,
            "source_type": self.source_type,
            "signal_codes": list(self.signal_codes),
            "content": self.content,
        }


def detect_injection_signals(text: str) -> tuple[str, ...]:
    """Return supplementary prompt-injection signal codes (NOT a security boundary)."""
    if not text:
        return ()
    return tuple(code for code, pattern in _PROMPT_INJECTION_PATTERNS if pattern.search(text))


def wrap_untrusted_content(text: str, *, source_type: UntrustedSourceType, max_chars: int = 8000) -> UntrustedContentEnvelope:
    """Wrap hostile external form/lead/support/email text as structured untrusted data."""
    raw = (text or "")[:max_chars]
    signals = detect_injection_signals(raw)
    neutralized = _FAKE_TAG_RE.sub(lambda m: f"[tag:{m.group(1).strip()}]", raw)
    return UntrustedContentEnvelope(
        source_type=source_type,
        trust_level="untrusted_external_data",
        content=neutralized,
        signal_codes=signals,
    )


def sanitize_model_text_for_output(text: str) -> str:
    """HTML-encode untrusted model output before rendering inside any HTML context."""
    return html.escape(text or "", quote=True)


def validate_outbound_email_recipient(recipient: str, *, allowed_domains: Collection[str]) -> str:
    """Fail-closed recipient domain allowlist check for automated/agent outbound email."""
    cleaned = (recipient or "").strip().lower()
    match = _EMAIL_RE.fullmatch(cleaned)
    if not match:
        raise PluginSecurityError("invalid_recipient", "Outbound recipient email address is malformed.")
    domain = match.group(1).lower()
    normalized_allowlist = {d.strip().lower().lstrip("@") for d in allowed_domains if d and d.strip()}
    if not normalized_allowlist or domain not in normalized_allowlist:
        raise PluginSecurityError("recipient_not_allowlisted", "Outbound recipient domain is not approved.")
    return cleaned


class ToolCallBudget:
    """Thread-safe per-run tool-call iteration limiter."""

    def __init__(self, max_calls: int) -> None:
        self.max_calls = max(0, int(max_calls))
        self.used = 0
        self._lock = threading.Lock()

    def consume(self) -> None:
        with self._lock:
            if self.used >= self.max_calls:
                raise PluginSecurityError(
                    "tool_budget_exceeded",
                    f"Agent exceeded maximum permitted tool calls ({self.max_calls}).",
                )
            self.used += 1


# ───────────── Strict Pydantic extra="forbid" Tool Argument Schemas ─────────────


class _StrictToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AskSearchArgs(_StrictToolArgs):
    query: str = Field(min_length=1, max_length=500)
    country: str | None = Field(default=None, max_length=80)
    hs_code: str | None = Field(default=None, pattern=r"^\d{2,10}$")
    limit: int = Field(default=10, ge=1, le=25)


class AskFetchArgs(_StrictToolArgs):
    urls: list[str] = Field(min_length=1, max_length=10)
    format: Literal["markdown", "text", "json"] = "markdown"

    @field_validator("urls")
    @classmethod
    def _validate_urls(cls, urls: list[str]) -> list[str]:
        for raw in urls:
            try:
                validate_public_url(raw, allowed_schemes=("http", "https"))
            except SSRFBlockedError as exc:
                raise ValueError(f"Blocked URL ({exc.code}).") from exc
        return urls


class AskResearchArgs(_StrictToolArgs):
    goal: str = Field(min_length=3, max_length=1000)
    depth: Literal["quick", "standard", "deep"] = "quick"
    country: str | None = Field(default=None, max_length=80)
    commodity: str | None = Field(default=None, max_length=120)


class AskFindBuyersArgs(_StrictToolArgs):
    commodity: str = Field(min_length=1, max_length=120)
    target_country: str = Field(min_length=2, max_length=80)
    hs_code: str | None = Field(default=None, pattern=r"^\d{2,10}$")
    max_records: int = Field(default=10, ge=1, le=25)


class AskFindSuppliersArgs(_StrictToolArgs):
    commodity: str = Field(min_length=1, max_length=120)
    origin_country: str = Field(min_length=2, max_length=80)
    hs_code: str | None = Field(default=None, pattern=r"^\d{2,10}$")
    max_records: int = Field(default=10, ge=1, le=25)


class AskVerifyCompanyArgs(_StrictToolArgs):
    company_name: str = Field(min_length=1, max_length=200)
    country_code: str = Field(min_length=2, max_length=2)
    registration_id: str | None = Field(default=None, max_length=80)
    registry_type: str | None = Field(default=None, max_length=40)

    @field_validator("country_code")
    @classmethod
    def _iso_code(cls, value: str) -> str:
        if not _ISO_CC_RE.fullmatch(value):
            raise ValueError("country_code must be a 2-letter ISO code.")
        return value.upper()


class AskGetJobArgs(_StrictToolArgs):
    job_id: str = Field(min_length=1, max_length=64)

    @field_validator("job_id")
    @classmethod
    def _valid_uuid(cls, value: str) -> str:
        uuid.UUID(value)
        return value


class AskExportDatasetArgs(_StrictToolArgs):
    dataset_id: str = Field(min_length=1, max_length=64)
    format: Literal["csv", "json"] = "csv"

    @field_validator("dataset_id")
    @classmethod
    def _valid_uuid(cls, value: str) -> str:
        uuid.UUID(value)
        return value


TOOL_SCHEMAS: dict[str, type[_StrictToolArgs]] = {
    "ask_search": AskSearchArgs,
    "ask_fetch": AskFetchArgs,
    "ask_research": AskResearchArgs,
    "ask_find_buyers": AskFindBuyersArgs,
    "ask_find_suppliers": AskFindSuppliersArgs,
    "ask_verify_company": AskVerifyCompanyArgs,
    "ask_get_job": AskGetJobArgs,
    "ask_export_dataset": AskExportDatasetArgs,
}


def validate_tool_arguments(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Validate tool arguments with strict extra='forbid' schemas before execution."""
    schema = TOOL_SCHEMAS.get(tool_name)
    if schema is None:
        raise PluginSecurityError("mcp_tool_not_allowed", f"Tool '{tool_name}' is not permitted.")
    if not isinstance(arguments, dict):
        raise PluginSecurityError("invalid_tool_arguments", "Tool arguments must be a JSON object.")
    try:
        return schema.model_validate(arguments).model_dump(exclude_none=True)
    except ValidationError as exc:
        raise PluginSecurityError("invalid_tool_arguments", "Tool arguments failed strict schema validation.") from exc


def authorize_agent_tool_call(
    *,
    tool_name: str,
    arguments: dict[str, Any],
    agent_role: AgentRole,
    org_id: str,
    user_id: str,
    approval_confirmed: bool = False,
    budget: ToolCallBudget | None = None,
    signal_codes: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Central enforcement gate executed BEFORE any tool body runs."""
    def _audit(auth_decision: str, approval_decision: str, outcome: str) -> None:
        # Deliberately omits secrets, raw form text, email bodies, and arbitrary argument values.
        logger.info(
            "Agent tool boundary decision",
            extra={
                "tool_name": tool_name,
                "agent_role": agent_role,
                "org_id": org_id,
                "user_id": user_id,
                "auth_decision": auth_decision,
                "approval_decision": approval_decision,
                "outcome": outcome,
                "signal_codes": list(signal_codes),
            },
        )

    allowed_for_role = ROLE_TOOL_ALLOWLIST.get(agent_role)
    if allowed_for_role is None or tool_name not in allowed_for_role:
        _audit("denied", "not_applicable", "role_not_granted")
        raise PluginSecurityError("tool_role_denied", f"Tool '{tool_name}' is not granted to role '{agent_role}'.")

    if budget is not None:
        try:
            budget.consume()
        except PluginSecurityError:
            _audit("denied", "not_applicable", "tool_budget_exceeded")
            raise

    try:
        validated = validate_tool_arguments(tool_name, arguments)
    except PluginSecurityError as exc:
        _audit("denied", "not_applicable", exc.code)
        raise

    if tool_name in APPROVAL_REQUIRED_TOOLS and not approval_confirmed:
        _audit("allowed", "required_pending", "approval_required")
        raise PluginSecurityError(
            "approval_required",
            f"Tool '{tool_name}' requires explicit human approval before execution.",
        )

    _audit(
        "allowed",
        "confirmed" if tool_name in APPROVAL_REQUIRED_TOOLS else "not_required",
        "executed",
    )
    return validated
