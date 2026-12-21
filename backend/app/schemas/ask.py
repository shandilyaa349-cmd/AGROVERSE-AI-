"""Pydantic v2 schemas for /api/ask/* and /api/v1/integrations/*."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreate(BaseModel):
    title: str = Field(default="New ASK Research Session", min_length=1, max_length=220)
    default_mode: str = Field(
        default="auto",
        pattern="^(auto|agent|search|fetch|browser|monitor|research|datasets)$",
    )
    default_depth: str = Field(default="standard", pattern="^(quick|standard|deep)$")
    language_hint: Optional[str] = Field(default=None, max_length=30)


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    default_mode: str
    default_depth: str
    language_hint: Optional[str] = None
    context_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=220, pattern=r"\S")


class AskMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    mode: str = Field(
        default="auto",
        pattern="^(auto|agent|search|fetch|browser|monitor|research|datasets)$",
    )
    depth: str = Field(default="standard", pattern="^(quick|standard|deep)$")
    filters: dict[str, Any] = Field(default_factory=dict)
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    max_records: Optional[int] = Field(default=10, ge=1, le=50)
    budget: dict[str, Any] = Field(default_factory=dict)
    output_schema: Optional[Any] = None
    vault_secret_refs: list[str] = Field(default_factory=list)
    browser_profile_id: Optional[uuid.UUID] = None
    agent_template: Optional[str] = Field(default=None, max_length=64)
    reasoning_effort: Optional[str] = Field(default=None, pattern="^(low|medium|high)$")
    extra_params: dict[str, Any] = Field(default_factory=dict)


class AskMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    attachments_json: list[dict[str, Any]] = Field(default_factory=list)
    citations_json: list[dict[str, Any]] = Field(default_factory=list)
    job_id: Optional[uuid.UUID] = None
    provider_used: Optional[str] = None
    created_at: datetime


class AskDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    original_filename: str
    language_hint: str | None = None
    localized_titles: dict[str, str] | None = None
    content_type: str
    size_bytes: int
    status: str
    semantic_indexed: bool = False
    can_manage: bool = False
    created_at: datetime


class AskJobCreate(BaseModel):
    conversation_id: Optional[uuid.UUID] = None
    mode: str = Field(
        default="auto",
        pattern="^(auto|agent|search|fetch|browser|monitor|research|datasets)$",
    )
    goal: str = Field(min_length=2, max_length=2000)
    depth: str = Field(default="standard", pattern="^(quick|standard|deep)$")
    agent_template: Optional[str] = Field(default=None, max_length=64)
    reasoning_effort: Optional[str] = Field(default=None, pattern="^(low|medium|high)$")
    input_params: dict[str, Any] = Field(default_factory=dict)
    budget: dict[str, Any] = Field(default_factory=dict)


class AskJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: Optional[uuid.UUID] = None
    job_type: str
    mode: Optional[str] = "auto"
    depth: Optional[str] = "standard"
    status: str
    provider_used: Optional[str] = None
    cancel_requested: bool = False
    budget_json: Optional[dict[str, Any]] = None
    usage_summary_json: Optional[dict[str, Any]] = None
    result_summary: Optional[dict[str, Any]] = None
    error_message: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class BrowserSessionCreate(BaseModel):
    start_url: str = Field(min_length=7, max_length=500)
    timeout_minutes: int = Field(default=15)
    profile_id: Optional[uuid.UUID] = None


class BrowserActionRequest(BaseModel):
    action: str = Field(pattern="^(navigate|click|scroll|extract)$")
    url: Optional[str] = Field(default=None, max_length=500)
    selector: Optional[str] = Field(default=None, max_length=300)


class BrowserProfileCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    domain_scope: str = Field(min_length=2, max_length=200)
    consent_confirmed: bool = True


class BrowserProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    domain_scope: str
    consent_confirmed: bool
    status: str
    expires_at: Optional[datetime] = None
    created_at: datetime


class MonitorRuleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    target_type: str = Field(default="url", pattern="^(url|topic|rfq_watch)$")
    target_value: str = Field(min_length=2, max_length=500)
    condition_prompt: str = Field(min_length=2, max_length=1000)
    cadence_minutes: int = Field(default=60, ge=5, le=10080)
    notify_in_app: bool = True


class MonitorRulePatch(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(active|paused|expired|deleted)$")
    cadence_minutes: Optional[int] = Field(default=None, ge=5, le=10080)
    notify_in_app: Optional[bool] = None


class MonitorRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    target_type: str
    target_value: str
    condition_prompt: str
    cadence_minutes: int
    status: str
    notify_in_app: bool
    last_snapshot_hash: Optional[str] = None
    last_run_at: Optional[datetime] = None
    next_run_at: Optional[datetime] = None
    created_at: datetime


class MonitorRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: Optional[uuid.UUID] = None
    rule_id: uuid.UUID
    status: str
    diff_summary: Optional[str] = None
    snapshot_excerpt: Optional[str] = None
    notification_created: bool
    ran_at: datetime


class DatasetCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=2, max_length=200)
    prompt: str = Field(min_length=2, max_length=2000)
    fields_schema: list[dict[str, Any]] = Field(default_factory=list, alias="schema_json")
    filters_json: dict[str, Any] = Field(default_factory=dict)
    target_count: int = Field(default=10, ge=1, le=50)
    conversation_id: Optional[uuid.UUID] = None


class DatasetRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    row_data_json: dict[str, Any]
    cell_provenance_json: dict[str, Any]
    dedupe_key: str
    approval_status: str
    created_at: datetime


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True, serialize_by_alias=True)

    id: uuid.UUID
    name: str
    prompt: str
    fields_schema: list[dict[str, Any]] = Field(alias="schema_json")
    filters_json: dict[str, Any]
    target_count: int
    status: str
    created_at: datetime
    updated_at: datetime
    rows: list[DatasetRowOut] = Field(default_factory=list)


class VaultSecretCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    domain_scope: Optional[str] = Field(default=None, max_length=200)
    secret_value: str = Field(min_length=1, max_length=4000)
    secret_type: str = Field(default="api_key", max_length=40)


class IntegrationConfigureBody(BaseModel):
    config_json: dict[str, Any] = Field(default_factory=dict)
    credential_ref_name: Optional[str] = Field(default=None, max_length=120)
    secret_value: Optional[str] = Field(default=None, max_length=4000)
    credential_secret_type: Optional[Literal[
        "api_key", "oauth_access_token", "oauth_refresh_token", "oauth_client_id", "oauth_client_secret"
    ]] = None
    credential_domain_scope: Optional[str] = Field(default=None, max_length=200)
    consent_scopes_json: list[str] = Field(default_factory=list)


class SupportEscalationStatusPatch(BaseModel):
    review_status: Literal["pending_review", "handed_off", "resolved"]
