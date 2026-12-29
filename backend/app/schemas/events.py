"""事件类型和 HTTP 响应共用 Pydantic 校验。只有 done 承载运行终态。"""

from typing import Literal

from pydantic import field_validator

from .contracts import Citation, Error, Id, Model, Positive, Route, RunStatus


class Event(Model):
    run_id: Id
    seq: Positive


class Started(Event):
    actual_mode: Literal["demo", "llm"]


class ToolStarted(Event):
    tool: str
    step: Positive


class ToolFinished(ToolStarted):
    duration_ms: int
    status: Literal["ok", "failed", "cancelled"]
    result: dict


class Cited(Event):
    citation: Citation


class Delta(Event):
    text: str


class Ask(Event):
    missing: list[str]
    question: str


class DraftReady(Event):
    draft_id: Id
    version: Positive
    can_confirm: bool
    route: Route


class StreamError(Event):
    error: Error


class Done(Event):
    status: RunStatus
    revision: int
    actual_mode: Literal["demo", "llm"]
    missing: list[str]
    degraded_reason: str | None = None

    @field_validator("status")
    @classmethod
    def terminal(cls, value):
        if value == "running":
            raise ValueError("done 必须为终态")
        return value


EVENT_MODELS = {
    "run_started": Started,
    "tool_started": ToolStarted,
    "tool_finished": ToolFinished,
    "citation": Cited,
    "answer_delta": Delta,
    "needs_input": Ask,
    "draft_ready": DraftReady,
    "error": StreamError,
    "done": Done,
}
