"""API 与业务共用的有限字段集合。所有写入忽略以外的字段都直接拒绝。"""

from datetime import date
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False, strict=True)


Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,128}$")]
Money = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,11})[.][0-9]{2}$")]
Price = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,7})[.][0-9]{2}$")]
Day = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
Positive = Annotated[int, Field(gt=0)]
Role = Literal["employee", "knowledge_admin"]
Intent = Literal["policy_qa", "expense_review", "trip_application", "ticket_lookup", "out_of_scope"]
Route = Literal["standard", "exception", "blocked"]
RunStatus = Literal[
    "running",
    "completed",
    "needs_info",
    "conflict",
    "no_evidence",
    "manual_review",
    "out_of_scope",
    "failed",
    "cancelled",
    "interrupted",
]
T = TypeVar("T")


class Page(Model, Generic[T]):
    items: list[T]
    next_cursor: str | None


class Error(Model):
    code: str
    message: str
    request_id: Id
    retryable: bool
    fields: list[str] | None = None


class Login(Model):
    profile: Role
    tenant: Literal["demo", "branch"] = "demo"


class LoginResult(Model):
    access_token: str
    tenant: Literal["demo", "branch"] = "demo"
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: Positive
    role: Role


class Health(Model):
    service: Literal["ok", "degraded", "unavailable"]
    database: Literal["ok", "unavailable"]
    index: Literal["ready", "building", "unavailable"]
    configured_mode: Literal["demo", "llm"]
    actual_mode: Literal["demo", "llm"]
    embedding: Literal["disabled", "ready", "unavailable"]
    rerank: Literal["disabled", "ready", "unavailable"]
    model: str | None = None
    retrieval: Literal["bm25", "vector", "hybrid", "rerank"] | None = None
    degraded_reason: str | None = None


class NewSession(Model):
    title: str = Field(default="新对话", min_length=1, max_length=100, pattern=r"\S")


class SessionHeader(Model):
    session_id: Id
    title: str
    revision: int = Field(ge=0)
    updated_at: str


class MessageInput(Model):
    client_request_id: Id
    expected_revision: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    start_new_task: bool = False


class Budget(Model):
    min_cny: Price
    max_cny: Price

    @model_validator(mode="after")
    def check_bounds(self):
        if int(self.min_cny.replace(".", "")) > int(self.max_cny.replace(".", "")):
            raise ValueError("预算下限不能大于上限")
        return self


class Fields(Model):
    origin: str | None = Field(None, min_length=1, max_length=80, pattern=r"\S")
    city: str | None = Field(None, min_length=1, max_length=80, pattern=r"\S")
    start_date: Day | None = None
    end_date: Day | None = None
    purpose: str | None = Field(None, min_length=1, max_length=500, pattern=r"\S")
    travel_days: Positive | None = None
    budget: Budget | None = None
    expense_scope: Literal["hotel", "rail", "hotel_and_rail"] | None = None
    check_in: Day | None = None
    check_out: Day | None = None
    hotel_nights: int | None = Field(None, ge=0, le=366)
    hotel_rate_cny: Price | None = None
    hotel_rates_cny: list[Price] | None = Field(None, min_length=1, max_length=366)
    hotel_total_cny: Price | None = None
    average_confirmed: bool | None = None
    allocation_confirmed: bool | None = None
    rail_dates: list[Day] | None = Field(None, min_length=1, max_length=2)
    train_round_trip_total_cny: Price | None = None
    train_seat: Literal["second", "other"] | None = None
    receipt_status: Literal["unknown", "incomplete", "declared_complete"] | None = None
    declared_materials: list[str] | None = Field(None, max_length=10)

    @field_validator("start_date", "end_date", "check_in", "check_out", "rail_dates")
    @classmethod
    def real_days(cls, value):
        for day in value if isinstance(value, list) else [value]:
            if day is not None:
                date.fromisoformat(day)
        return value


class Change(Model):
    field: str
    before: Any
    after: Any
    source: Literal["message", "form"]
    source_message_id: Id | None = None


class TaskState(Model):
    task_id: Id | None = None
    intent: Intent | None = None
    confirmed_fields: Fields = Field(default_factory=Fields)
    estimated_fields: Fields = Field(default_factory=Fields)
    missing: list[str] = Field(default_factory=list)
    uncertain: list[str] = Field(default_factory=list)
    changes: list[Change] = Field(default_factory=list)
    citation_refs: list[Id] = Field(default_factory=list)
    tool_refs: list[str] = Field(default_factory=list)
    draft_id: Id | None = None
    draft_version: int | None = None
    pending_action: Literal["none", "clarify", "preview", "manual"] = "none"
    last_run_id: Id | None = None

    def snapshot(self) -> dict:
        state = self.model_dump()
        for field in ("confirmed_fields", "estimated_fields"):
            state[field] = getattr(self, field).model_dump(exclude_none=True)
        state["changes"] = [change.model_dump(exclude_unset=True) for change in self.changes]
        return state


class Citation(Model):
    document_row_id: Id
    document_id: Id
    version: Id
    clause_id: Id
    chunk_id: Id
    source_path: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    title: str
    excerpt: str
    effective_from: Day
    effective_to: Day | None
    as_of: Day


class Document(Model):
    document_row_id: Id
    document_id: Id
    version: Id
    title: str
    trust: Literal["policy", "reference"]
    visibility: Literal["employees", "admin"]
    status: Literal["processing", "active", "inactive", "failed"]
    clause_count: int
    index_status: Literal["ready", "building", "failed", "disabled"]
    can_update: bool | None = None
    last_error: str | None = None
    index_version: str | None = None
    index_model: str | None = None
    dimension: Positive | None = None
    effective_from: Day | None = None
    effective_to: Day | None = None


class Chunk(Model):
    chunk_id: Id
    clause_id: Id
    document_row_id: Id
    body: str
    ordinal: Positive
    effective_from: Day
    effective_to: Day | None


class SearchInput(Model):
    query: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    city: str | None = None
    category: Literal["hotel", "rail", "claim", "flow", "faq"] | None = None
    as_of: Day | None = None
    mode: Literal["bm25", "vector", "hybrid", "rerank"] = "bm25"
    limit: int = Field(5, ge=1, le=10)

    @field_validator("city", "category", "as_of")
    @classmethod
    def supplied_filter(cls, value, info):
        if value is None:
            raise ValueError("未指定的过滤条件请省略")
        if info.field_name == "as_of":
            date.fromisoformat(value)
        return value


class SearchHit(Model):
    rank: Positive
    citation: Citation
    scores: dict[str, float]


class SearchResult(Model):
    normalized_query: str
    as_of: Day
    actual_mode: Literal["bm25", "vector", "hybrid", "rerank"] = "bm25"
    outcome: Literal["matched", "no_evidence", "conflict"]
    hits: list[SearchHit]
    degraded_reason: str | None = None


class Night(Model):
    night_index: Positive
    stay_date: Day | None
    as_of: Day
    paid_cny: Price
    cap_cny: Money | None
    within_cny: Money | None
    excess_cny: Money | None
    clause_id: Id | None
    formula: str


class ExpenseSummary(Model):
    known_cny: Money | None
    within_cny: Money | None
    excess_cny: Money | None
    pending_cny: Money | None
    conditional_cny: Money | None
    condition: str | None
    estimated: bool
    unknown_items: list[str]
    nights: list[Night]
    rail_cny: Money | None
    rail_status: Literal["unknown", "not_in_scope", "pending", "estimated_within", "manual", "none"]


class Materials(Model):
    required: list[str]
    declared: list[str]
    missing: list[str]
    unverified: list[str]


class DraftOrigin(Model):
    draft_id: Id
    version: Positive


class Message(Model):
    message_id: Id
    run_id: Id
    role: Literal["user", "assistant"]
    body: str
    created_at: str
    citations: list[Citation]
    summary: ExpenseSummary | None = None
    actual_mode: Literal["demo", "llm"] | None = None
    degraded_reason: str | None = None
    feedback_helpful: bool | None = None
    draft_origin: DraftOrigin | None = None


class SessionDetail(Model):
    session: SessionHeader
    state: TaskState
    messages: list[Message]
    next_cursor: str | None


class VersionInput(Model):
    version: Positive


class DraftEdit(VersionInput):
    patch: Fields | None = None
    recalculate: StrictBool | None = None

    @model_validator(mode="after")
    def exactly_one_operation(self):
        if len(self.model_fields_set) != 2 or not (
            self.recalculate is True or (self.patch and self.patch.model_fields_set)
        ):
            raise ValueError("请提供修改字段或明确重算")
        return self


class Draft(Model):
    draft_id: Id
    session_id: Id
    task_id: Id
    version: Positive
    kind: Literal["expense_review", "trip_application"]
    status: Literal["active", "submitted", "cancelled"]
    route: Route
    needs_recheck: bool
    recheck_reason: Literal["interrupted", "application_day_changed", "policy_changed"] | None = None
    fields: Fields
    missing: list[str]
    materials: Materials
    summary: ExpenseSummary | None
    citations: list[Citation]
    can_confirm: bool
    updated_at: str


class DraftPreview(Model):
    draft: Draft
    preview_ref: Id | None


class Confirmation(VersionInput):
    preview_ref: Id
    confirmed: StrictBool

    @field_validator("confirmed")
    @classmethod
    def confirmed_only(cls, value: bool) -> bool:
        if not value:
            raise ValueError("必须明确确认")
        return value


class TicketSnapshot(Model):
    kind: Literal["expense_review", "trip_application"]
    fields: Fields
    materials: Materials
    summary: ExpenseSummary | None
    citations: list[Citation]
    confirmed_at: str
    simulation: Literal[True]


class TicketQuery(Model):
    """聊天可传工单号，调用者身份只取自认证上下文。"""

    ticket_id: str | None = Field(None, pattern=r"^EC-[0-9A-F]{6,128}$")
    limit: int = Field(5, ge=1, le=5)


class Ticket(Model):
    ticket_id: Id
    draft_id: Id
    draft_version: Positive
    status: Literal["pending_review", "pending_manual_review"]
    created_at: str
    snapshot: TicketSnapshot


class FeedbackInput(Model):
    run_id: Id
    helpful: bool
    issue_type: Literal["incorrect", "citation", "missing", "workflow", "other"] | None = None
    comment: str | None = Field(None, max_length=1000)

    @field_validator("issue_type", "comment")
    @classmethod
    def supplied_feedback(cls, value):
        if value is None:
            raise ValueError("未提供的反馈字段请省略")
        return value


class Feedback(Model):
    input: FeedbackInput
    source: Literal["demo", "test", "user"]
    updated_at: str


class ToolCall(Model):
    step: Positive
    tool: str
    status: Literal["ok", "failed", "cancelled"]
    duration_ms: int
    summary: str
    parameters: str | None = None


class ModelCall(Model):
    prompt: str
    version: str
    model: str
    source: Literal["model", "simulated"]
    status: Literal["ok", "failed"]
    duration_ms: int = Field(ge=0)
    tool: str | None = None
    tool_call_id: Id | None = None
    paired: bool | None = None
    reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class NodeTrace(Model):
    node: str
    status: str
    started_at: str
    ended_at: str | None
    reason: str | None = None


class Run(Model):
    run_id: Id
    session_id: Id
    status: RunStatus
    actual_mode: Literal["demo", "llm"]
    started_at: str
    ended_at: str | None
    last_seq: int
    tools: list[ToolCall]
    nodes: list[NodeTrace]
    citations: list[Citation]
    degraded_reason: str | None = None
    error: Error | None = None
    model_calls: list[ModelCall] | None = None
    intent: Intent | None = None
    missing: list[str] | None = None
    feedback: Feedback | None = None
    retrieval: Literal["bm25", "vector", "hybrid", "rerank"] | None = None


class SkillCard(Model):
    name: str
    description: str
    input_schema: dict
    output_schema: dict
    model_callable: bool
    example: str
    precondition: str
    errors: list[str]


class SkillList(Model):
    items: list[SkillCard]


class EvaluationFailure(Model):
    sample_id: Id
    stage: str
    reason: str
    query: str | None = None
    expected: str | None = None
    actual: str | None = None


class Evaluation(Model):
    evaluation_id: Id
    dataset_version: str
    variant: Literal["B0", "V0", "V1", "V2", "V3", "workflow"]
    sample_count: int = Field(ge=0)
    status: Literal["completed", "failed", "not_run"]
    metrics: dict[str, float | None]
    failed_sample_ids: list[Id]
    created_at: str
    reason: str | None = None
    config_summary: str | None = None
    source: Literal["offline", "model", "simulated"]
    split: Literal["dev", "test", "all"]
    tag: Id
    denominators: dict[str, int]
    failures: list[EvaluationFailure]

    @model_validator(mode="after")
    def check_metrics(self):
        import math
        from datetime import datetime

        if datetime.fromisoformat(self.created_at).utcoffset() is None:
            raise ValueError("缺少报告时区")
        if self.status == "not_run" and (self.sample_count or self.metrics or not self.reason):
            raise ValueError("未运行的方案只能记录原因")
        if set(self.failed_sample_ids) != {item.sample_id for item in self.failures}:
            raise ValueError("失败样本不一致")
        if set(self.metrics) != set(self.denominators):
            raise ValueError("指标缺少分母")
        for key, value in self.metrics.items():
            if self.denominators[key] < 0 or (value is not None and not math.isfinite(value)):
                raise ValueError("指标不合法")
        return self
