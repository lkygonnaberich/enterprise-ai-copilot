"""固定内部调用点。配置限制、计时和脱敏边界在这里统一处理。"""

import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..agents.advisor import Advisor

from ..core import Problem, digest, stamp


@dataclass(frozen=True)
class Skill:
    label: str
    input_type: str
    output_type: str
    model_allowed: bool
    precondition: str
    example: str
    errors: tuple[str, ...]


SKILLS = {
    "search_policy": Skill(
        "检索适用制度",
        "SearchInput",
        "SearchResult",
        True,
        "已识别身份和适用日。按权限筛选后检索，计费还须唯一命中受信条款。",
        "查询深圳某日的住宿上限。",
        ("VALIDATION_ERROR", "no_evidence", "conflict"),
    ),
    "extract_expense": Skill(
        "识别本轮字段",
        "ExtractionInput",
        "Delta",
        True,
        "会话属于当前用户，输入为本轮消息与当前任务快照。",
        "酒店改成每晚 480 元，只更新住宿单价。",
        ("VALIDATION_ERROR", "needs_info"),
    ),
    "calculate_expense": Skill(
        "逐晚核算费用",
        "Fields + Charges",
        "ExpenseSummary",
        True,
        "按夜准备实付金额和各自上限。内部金额为整数分，无法分摊的合计单列待核。",
        "两晚分别 400 和 600 元，逐晚取实付和上限中的较小值。",
        ("INVALID_MONEY", "NEED_NIGHTLY_RATES"),
    ),
    "check_compliance": Skill(
        "核对适用范围",
        "ComplianceInput",
        "Compliance",
        True,
        "已汇总适用依据和待核项目。预审不能替代审批。",
        "高铁商务座转人工判断。",
        ("conflict", "no_evidence", "manual_review"),
    ),
    "check_materials": Skill(
        "检查票据和附件",
        "MaterialInput",
        "Materials",
        True,
        "已明确申报项目和超标状态，材料声明只记录用户陈述。",
        "对照制度检查入住明细和发票。",
        ("needs_info", "no_evidence"),
    ),
    "generate_report": Skill(
        "生成预审草稿",
        "ReportInput",
        "Review",
        False,
        "计算、合规和材料检查结束。流程统一判断待补、普通或例外路径。",
        "生成带缺项的预审草稿，供本人修改。",
        ("DRAFT_BLOCKED", "conflict", "manual_review"),
    ),
    "get_ticket": Skill(
        "查询本人工单",
        "TicketQuery",
        "Ticket[]",
        False,
        "登录有效，查询范围由后端绑定到本人。",
        "查看我的工单状态。",
        ("UNAUTHENTICATED", "NOT_FOUND"),
    ),
    "create_ticket": Skill(
        "本人确认后建单",
        "Confirmation",
        "Ticket",
        False,
        "本人预览有效版本并明确点击确认。需幂等键，事务内重新核对依据。",
        "重试同一笔确认返回原模拟工单。",
        ("VERSION_CONFLICT", "DRAFT_BLOCKED", "POLICY_CHANGED", "IDEMPOTENCY_CONFLICT"),
    ),
}


class Tools:
    def __init__(self, sink: Callable[[str, dict], None] | None = None, timeout: float = 30):
        self.sink = sink
        self.advisor: Advisor | None = None
        self.deadline = time.monotonic() + timeout
        self.seen: set[str] = set()
        self.trace: list[dict] = []

    @contextmanager
    def step(self, tool: str, *, label: str = "", inputs: str = "", **keys: Any):
        if tool not in SKILLS or tool == "create_ticket":
            raise Problem(403, "FORBIDDEN_TOOL", "此工具不允许在对话中执行。")
        signature = digest([tool, keys])
        if signature in self.seen or len(self.seen) >= 8:
            raise Problem(409, "TOOL_LIMIT", "已停止重复调用，请检查输入。")
        if time.monotonic() >= self.deadline:
            raise Problem(504, "TIMEOUT", "本轮运行已超时。", retryable=True)
        self.seen.add(signature)
        if self.advisor:
            self.advisor.before(tool)
        info = {"tool": tool, "step": len(self.seen)}
        if self.sink:
            self.sink("tool_started", info)
        started = stamp()
        begin = time.monotonic()
        result = {}
        status = "failed"
        try:
            yield result
            if time.monotonic() > self.deadline or time.monotonic() - begin > 8:
                raise Problem(504, "TIMEOUT", "工具调用已超时。", retryable=True)
            status = "ok"
        finally:
            duration = int((time.monotonic() - begin) * 1000)
            if self.advisor:
                self.advisor.after(tool, result, status)
            # 只记录调用方主动提供的摘要，不能将用户原文、凭证或完整字段序列化。
            parameters = " · ".join(v for v in (SKILLS[tool].input_type, label, inputs) if v)
            summary = " · ".join(v for v in [SKILLS[tool].label, label, result.get("detail")] if v)
            event = {**info, "duration_ms": duration, "status": status, "result": result}
            self.trace.append(
                {
                    **event,
                    "parameters": parameters,
                    "summary": summary,
                    "started_at": started,
                    "ended_at": stamp(),
                }
            )
            if self.sink:
                self.sink(
                    "tool_finished",
                    {
                        **event,
                        "parameters": parameters,
                        "summary": summary,
                        "started_at": started,
                        "ended_at": stamp(),
                    },
                )
