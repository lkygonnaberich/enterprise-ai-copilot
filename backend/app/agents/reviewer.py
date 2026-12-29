"""各角色只规划自己的检查顺序。必检项、工具入参、结论和后续权限由服务端决定。"""

import asyncio
import time
from typing import Literal

from ..core import Config
from ..prompts import Prompt
from ..providers import chat, review_mcp
from ..schemas.collaboration import Reviewer, ReviewerTrace, Tool
from ..schemas.contracts import Model
from ..skills.checks import CHECKS, RIGHTS


class Selection(Model):
    first: Tool


PLAN = Prompt(
    "review_priority",
    "1.0",
    ("reviewer", "risk", "candidates"),
    Selection,
    "只选 candidates 中一个优先检查项，返回 first。费用异常先核金额，缺少凭证先核清单。不得改写结果。",
    {"first": "create_ticket"},
)


def milliseconds(started: float) -> int:
    return max(0, round((time.perf_counter() - started) * 1000))


def resolve_order(role: Reviewer, values: dict[Tool, Model]) -> list[Tool]:
    order = list(RIGHTS[role])
    if role == "policy":
        cost = values["reconcile_amounts"]
        if cost.excess or cost.pending:
            order.reverse()
    elif role == "materials" and not values["coverage"].missing:
        order.reverse()
    return order


def risk_flags(role: Reviewer, values: dict[Tool, Model]) -> dict[str, bool]:
    if role == "policy":
        charge = values["reconcile_amounts"]
        return {
            "over_limit": bool(charge.excess),
            "pending": bool(charge.pending),
            "has_rail": bool(charge.rail),
        }
    return {
        "missing": bool(values["coverage"].missing),
        "unverified": bool(values["receipt_scope"].unverified),
    }


def suggest(
    cfg: Config, trace: ReviewerTrace, choices: list[Tool], risk: dict[str, bool], budget: float
) -> list[Tool]:
    # 不发送单号、材料正文、城市、金额、日期或员工信息。
    if cfg.actual_mode != "llm" or budget <= 0:
        raise chat.ProtocolError("模型不可用")
    provider = chat.make_provider(cfg)
    trace.planner = provider.source
    schema = PLAN.output.model_json_schema()
    schema["properties"]["first"] = {"type": "string", "enum": list(choices)}
    payload = {
        "model": cfg.llm_model,
        "temperature": 0,
        "stream": False,
        "max_tokens": 128,
        "messages": PLAN.messages(
            reviewer=trace.node, risk=risk, candidates=list(RIGHTS[trace.node])
        ),
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": PLAN.name, "schema": schema},
        },
    }
    trace.model_requests = 1
    response = provider.complete(payload, min(cfg.llm_timeout, budget))
    for output, key in (("input_tokens", "prompt_tokens"), ("output_tokens", "completion_tokens")):
        n = (response.get("usage") or {}).get(key)
        if type(n) is int and 0 <= n < 10**8:
            setattr(trace, output, n)
    result = response["choices"]
    if len(result) != 1 or result[0].get("finish_reason") != "stop":
        raise chat.ProtocolError("异常终止")
    message = result[0]["message"]
    if message.get("role") != "assistant" or any(
        message.get(key) for key in ("tool_calls", "function_call", "refusal")
    ):
        raise chat.ProtocolError("非法工具或拒答")
    first = Selection.model_validate(chat.decode(message["content"])).first
    if first not in choices:
        raise chat.ProtocolError("角色越权")
    return [first, *[name for name in choices if name != first]]


async def inspect_as(
    role: Reviewer,
    inputs: dict[Tool, Model],
    strategy: Literal["single", "team"],
    cfg: Config,
    deadline: float,
) -> ReviewerTrace:
    started = time.perf_counter()
    trace = ReviewerTrace(
        node=role,
        planner="direct" if strategy == "single" else "rules",
        transport="local" if strategy == "single" else "mcp",
        checks=[],
        elapsed_ms=0,
        model_requests=0,
        input_tokens=None,
        output_tokens=None,
        error=None,
    )
    stage = "复核工具"
    try:
        async with asyncio.timeout(max(0, deadline - time.perf_counter())):
            if time.perf_counter() >= deadline:
                raise TimeoutError
            if strategy == "single":
                trace.checks = [CHECKS[name](inputs[name]) for name in RIGHTS[role]]
            else:
                stage = "MCP 目录"
                async with review_mcp.connection(role) as client:
                    await review_mcp.check_directory(client, role)
                    order = resolve_order(role, inputs)
                    if len(order) > 1 and cfg.mode == "llm":
                        stage = "模型规划"
                        order = await asyncio.to_thread(
                            suggest,
                            cfg,
                            trace,
                            order,
                            risk_flags(role, inputs),
                            deadline - time.perf_counter(),
                        )
                    for name in order:
                        stage = "MCP 只读工具"
                        trace.checks.append(
                            await review_mcp.invoke(client, role, name, inputs[name])
                        )
        if time.perf_counter() > deadline:
            raise TimeoutError
        if len(trace.checks) != len(RIGHTS[role]) or {v.tool for v in trace.checks} != set(
            RIGHTS[role]
        ):
            raise ValueError("未完成必查工具")
    except TimeoutError:
        trace.error = stage + "超时，请重试。"
    except Exception as exc:
        # SDK 任务组将子任务错误封装为 ExceptionGroup，底层信息可能含请求正文。
        trace.error = stage + (
            "超时，请重试。"
            if isinstance(exc, ExceptionGroup) and exc.subgroup(TimeoutError)
            else "未完成或返回越权内容，已停止放行。"
        )
    trace.elapsed_ms = milliseconds(started)
    return trace
