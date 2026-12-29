"""复核图和本机沙箱契约。写操作只接收意图、版本和一次性预览引用。"""

from typing import Annotated, Literal

from pydantic import Field, StrictBool, field_validator

from .contracts import Id, Model, Money, Positive

Reviewer = Literal["policy", "materials", "itinerary"]
Tool = Literal["evidence_window", "reconcile_amounts", "coverage", "receipt_scope", "travel_dates"]
Verdict = Literal["clear", "manual", "blocked", "failed"]
DispatchStep = Literal["submit", "withdraw"]
Layout = Literal["serial", "parallel"]
Version = Annotated[int, Field(ge=0)]
Tenant = Literal["demo", "branch"]


class Flow(Model):
    layout: Layout
    nodes: list[Reviewer] = Field(
        min_length=2,
        max_length=3,
        json_schema_extra={
            "uniqueItems": True,
            "allOf": [{"contains": {"const": name}} for name in ("policy", "materials")],
        },
    )

    @field_validator("nodes")
    @classmethod
    def required_once(cls, nodes):
        if len(nodes) != len(set(nodes)) or not {"policy", "materials"}.issubset(nodes):
            raise ValueError("制度与材料必须各出现一次，行程可选")
        return nodes


class SaveFlow(Flow):
    expected_version: Version


class Revision(Flow):
    version: Version
    saved_at: str | None


class FlowHistory(Model):
    tenant: Tenant
    database: Literal["sqlite", "postgresql"]
    cache: Literal["disabled", "ready", "unavailable"]
    versions: list[Revision]


class RunReview(Model):
    workflow_version: Version
    strategy: Literal["single", "team"]


class Check(Model):
    tool: Tool
    level: Literal["ok", "note", "manual", "blocked"]
    detail: str


class ReviewerTrace(Model):
    node: Reviewer
    planner: Literal["direct", "rules", "model", "simulated"]
    transport: Literal["local", "mcp"]
    checks: list[Check]
    elapsed_ms: Version
    model_requests: Version
    input_tokens: Version | None
    output_tokens: Version | None
    error: str | None


class ReviewRecord(RunReview):
    review_id: Id
    ticket_id: Id
    draft_version: Positive
    layout: Layout
    traces: list[ReviewerTrace]
    verdict: Verdict
    elapsed_ms: Version
    created_at: str


class ReviewList(Model):
    items: list[ReviewRecord]


class SandboxPreview(Model):
    review_id: Id
    preview_ref: Id
    amount_cny: Money
    ticket_id: Id
    draft_version: Positive
    workflow_version: Version


class Explicit(Model):
    confirmed: StrictBool = Field(json_schema_extra={"const": True})

    @field_validator("confirmed")
    @classmethod
    def must_confirm(cls, value):
        if not value:
            raise ValueError("需本人确认")
        return value


class SendSandbox(Explicit):
    review_id: Id
    preview_ref: Id


class RecallSandbox(Explicit):
    delivery_id: Id


class RetrySandbox(Model):
    delivery_id: Id


class DeliveryEvent(Model):
    event_id: Id
    action: DispatchStep
    channel: Literal["finance", "inbox"]
    state: Literal["queued", "received", "retry"]
    attempts: Version
    receipt_id: Id | None
    updated_at: str


class AuditEntry(Model):
    sequence: Positive
    action: DispatchStep
    channel: Literal["finance", "inbox"]
    state: Literal["queued", "received", "retry"]
    created_at: str


class Delivery(Model):
    delivery_id: Id
    ticket_id: Id
    review_id: Id
    amount_cny: Money
    status: Literal["sending", "received", "withdrawing", "withdrawn"]
    events: list[DeliveryEvent]
    audit: list[AuditEntry]
    created_at: str


class SandboxState(Model):
    preview: SandboxPreview | None
    delivery: Delivery | None
    reason: str | None


class Notification(Model):
    notification_id: Id
    ticket_id: Id
    action: DispatchStep
    created_at: str
    read_at: str | None


class Inbox(Model):
    items: list[Notification]
    unread: Version
    next_cursor: str | None
