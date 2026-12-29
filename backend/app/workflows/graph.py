"""每轮有界图。SQLite 会话快照与事件日志是唯一恢复来源。"""

from collections.abc import Callable
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from ..agents.advisor import Advisor
from ..agents.extract import compact, intent_for
from ..core import Config, stamp
from ..schemas.contracts import TaskState
from ..skills.registry import Tools
from .dialog import Reply, starts_task


class Turn(TypedDict, total=False):
    intent: str
    proposed: str | None
    fallback: bool
    status: str


def execute_graph(
    raw: str,
    state: TaskState,
    new_task: bool,
    tools: Tools,
    config: Config,
    ensure_active: Callable[[], None],
    business: Callable[[], Reply],
    *,
    policy_followup: bool = False,
) -> Reply:
    text = compact(raw)
    initial = TaskState() if starts_task(text, new_task) else state
    intent = (
        "policy_qa" if policy_followup else intent_for(text, initial.intent, bool(initial.draft_id))
    )
    if intent == "ticket_lookup":
        return business()
    advisor = Advisor(config, tools.deadline, ensure_active)
    tools.advisor = advisor
    nodes = []
    reply: Reply

    def node(name, op):
        def invoke(turn: Turn):
            ensure_active()
            started = stamp()
            previous = advisor.reason
            result = op(turn)
            degraded = advisor.reason and not previous
            nodes.append(
                {
                    "node": name,
                    "started_at": started,
                    "ended_at": stamp(),
                    "status": "fallback" if degraded else "ok",
                    **({"reason": advisor.reason} if degraded else {}),
                }
            )
            return {**result, "fallback": bool(advisor.reason)}

        return invoke

    def route(turn: Turn):
        # 制度检索由服务端接续城市和日期，模型无需看到未提交草稿的费用与缺项。
        context = TaskState(intent="policy_qa") if intent == "policy_qa" else initial
        return {"proposed": advisor.route(text, context)}

    def next_step(turn: Turn):
        if not turn["fallback"] and (
            turn["intent"] in ("expense_review", "trip_application")
            or turn["intent"] == "out_of_scope"
            and initial.draft_id
            and turn["proposed"] == initial.intent
        ):
            return "extract"
        return "business"

    def extract(turn: Turn):
        advisor.extract()
        return {}

    def run(turn: Turn):
        nonlocal reply
        reply = business()
        return {"status": reply.status}

    def express(turn: Turn):
        advisor.express(reply)
        return {}

    builder = StateGraph(Turn)
    for name, op in [
        ("route", route),
        ("extract", extract),
        ("business", run),
        ("express", express),
    ]:
        builder.add_node(name, node(name, op))
    builder.add_edge(START, "route")
    builder.add_conditional_edges("route", next_step, ["extract", "business"])
    builder.add_edge("extract", "business")
    builder.add_conditional_edges(
        "business", lambda turn: END if turn["fallback"] else "express", [END, "express"]
    )
    builder.add_edge("express", END)
    # 不提供对话给外部追踪器，图状态只含分类与控制结果。
    with tracing_context(enabled=False):
        builder.compile().invoke({"intent": intent}, {"recursion_limit": 6})
    reply.actual_mode = "demo" if advisor.reason else "llm"
    reply.degraded_reason = advisor.reason or reply.degraded_reason
    reply.model_calls = advisor.calls
    reply.nodes = nodes
    return reply
