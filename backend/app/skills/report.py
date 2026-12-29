"""将合规、材料检查与报告生成保持为纯函数，传入的制度已经过权限和有效期筛选。"""

from dataclasses import dataclass
from typing import Literal

from ..core import digest
from ..schemas.contracts import Citation, ExpenseSummary, Fields, Materials, Model, Route

LABELS = {
    "city": "目的地",
    "origin": "出发地",
    "start_date": "实际出发日",
    "end_date": "实际返回日",
    "purpose": "出差事由",
    "budget": "预算范围",
    "expense_scope": "申报范围",
    "hotel_nights": "住宿晚数",
    "hotel_rates_cny": "逐晚房价",
    "check_in": "入住日期",
    "check_out": "退房日期",
    "rail_dates": "乘车日期",
    "train_seat": "高铁席别",
    "train_round_trip_total_cny": "高铁往返总额",
    "receipt_status": "普通票据声明",
    "hotel_rate_cny": "每晚房价",
    "hotel_total_cny": "住宿总价",
    "travel_days": "出差天数",
    "correction": "要更正的字段",
    "travel_dates": "出差日期",
    "allocation_confirmed": "跨版本均价分配确认",
    "unsupported_scope": "适用范围",
    "charges": "至少一笔实际费用",
    "invoice": "住宿发票",
    "stay_details": "入住明细",
    "itinerary": "交通行程",
    "fare_proof": "费用凭证",
    "explanation": "超标情况说明",
    "manager_approval": "负责人审批记录",
    "policy": "适用制度",
    "seat_manual": "席别人工判断",
}
QUESTIONS = {
    "city": "这次出差的目的地是哪座城市？",
    "origin": "从哪里出发？",
    "hotel_nights": "一共住了几晚？",
    "hotel_rates_cny": "请补充各晚房价，例如“两晚分别 400 元和 600 元”。如果账单明确按均价结算，也请说明。",
    "train_round_trip_total_cny": "请确认高铁往返的实付合计，往返总额只计一次。",
    "train_seat": "高铁是什么席别？",
    "receipt_status": "本次申报的普通票据是否齐全？",
    "budget": "这次出差的预算范围是多少？例如“预算 1800 到 2300 元”。",
    "start_date": "请补充实际行程起止日期。",
    "end_date": "实际返回日期是哪一天？",
    "purpose": "请补充这次出差的事由。",
    "expense_scope": "请确认申报范围，例如“只报住宿”或“只报这两项”。",
    "correction": "具体想更正哪一项？原草稿已暂停确认。",
    "allocation_confirmed": "这笔住宿跨制度版本，请核对逐晚分配，并在草稿里确认均价结算。",
}


class Review(Model):
    route: Route
    summary: ExpenseSummary | None
    materials: Materials
    missing: list[str]
    issues: list[str]
    citations: list[Citation]
    policy_hash: str
    status: str
    ticket_status: str | None
    message: str
    question: str | None


@dataclass(frozen=True)
class ComplianceInput:
    summary: ExpenseSummary | None
    evidence_errors: frozenset[str]


@dataclass(frozen=True)
class Compliance:
    evidence_issue: Literal["conflict", "no_evidence"] | None
    manual: bool
    excess: bool
    zero_only: bool

    @property
    def detail(self) -> str:
        if self.evidence_issue:
            return "需核实制度"
        if self.manual:
            return "待人工判断"
        return "有超标项目" if self.excess else "已核对已知费用"


def check_compliance(data: ComplianceInput) -> Compliance:
    summary = data.summary
    issue = None
    if data.evidence_errors:
        issue = "conflict" if "conflict" in data.evidence_errors else "no_evidence"
    return Compliance(
        evidence_issue=issue,
        manual=bool(summary and summary.rail_status == "manual"),
        excess=bool(summary and summary.excess_cny not in (None, "0.00")),
        zero_only=bool(summary and summary.known_cny == "0.00" and not summary.unknown_items),
    )


@dataclass(frozen=True)
class MaterialInput:
    requirements: dict[str, list[str]]
    fields: Fields
    categories: tuple[str, ...]
    excess: bool


def check_materials(data: MaterialInput) -> Materials:
    items, fields = data.requirements, data.fields
    ordinary = [key for name in data.categories for key in items.get(name, [])]
    required = ordinary + (items.get("exception", []) if data.excess else [])
    stated = set(fields.declared_materials or [])
    if fields.receipt_status == "declared_complete":
        stated.update(ordinary)
    declared = [key for key in required if key in stated]
    return Materials(
        required=required,
        declared=declared,
        missing=[key for key in required if key not in stated],
        unverified=declared,
    )


@dataclass(frozen=True)
class ReportInput:
    kind: Literal["trip_application", "expense_review"]
    fields: Fields
    day: str
    summary: ExpenseSummary | None
    materials: Materials
    compliance: Compliance
    missing: list[str]
    issues: list[str]
    citations: list[Citation]
    routes: dict[str, str]
    unallocated: bool


def generate_report(data: ReportInput) -> Review:
    """按证据、输入、人工判断、缺项的先后顺序给出一条追问和候选路由。"""
    kind, f, day = data.kind, data.fields, data.day
    trip = kind == "trip_application"
    summary, materials = data.summary, data.materials
    manual, excess = data.compliance.manual, data.compliance.excess
    missing, issues = list(data.missing), list(data.issues)
    if data.compliance.zero_only:
        missing.append("charges")
    if not trip and f.receipt_status != "declared_complete":
        missing.append("receipt_status")
    for key in ("start_date", "end_date", "purpose"):
        if not getattr(f, key):
            missing.append(key)
    issues = list(dict.fromkeys(issues))
    priority = [
        "correction",
        "city",
        "origin",
        "hotel_rates_cny",
        "hotel_nights",
        "train_round_trip_total_cny",
        "train_seat",
        "receipt_status",
        "budget",
        "start_date",
        "end_date",
        "purpose",
        "expense_scope",
    ]
    missing = sorted(
        dict.fromkeys(issues + missing),
        key=lambda k: priority.index(k) if k in priority else len(priority),
    )
    question = None
    route = "blocked"
    if data.compliance.evidence_issue or not data.routes:
        status = data.compliance.evidence_issue or "no_evidence"
        missing.append("policy")
    elif issues:
        status = "needs_info"
        question = (
            "请核对" + "、".join(LABELS.get(k, k) for k in issues) + "，输入无效或与已有信息冲突。"
        )
    elif manual:
        status = "manual_review"
        missing.append("seat_manual")
    elif missing:
        status = "needs_info"
        question = QUESTIONS.get(missing[0], f"请补充{LABELS.get(missing[0], missing[0])}。")
    else:
        status = "completed"
        route = "exception" if excess else "standard"

    if status == "no_evidence":
        message = (
            "缺少该地区、日期或人员范围的适用制度，不能给出确定的预审结论。请联系财务人员核实。"
        )
    elif status == "conflict":
        message = "同一适用日期存在相互冲突的制度，已暂停计算结论，请转人工核实。"
    elif issues:
        message = "本轮输入需要更正，已暂停原草稿确认。"
    elif trip:
        message = f"已整理{f.origin or '出发地待补'}至{f.city or '目的地待补'}的出差申请。"
        if f.start_date and f.end_date:
            message += f"行程为 {f.start_date} 至 {f.end_date}。"
        if f.budget:
            message += f"预算 {f.budget.min_cny} 至 {f.budget.max_cny} 元。"
    elif summary.known_cny is None:
        message = "已记录出差信息，费用明细尚不完整。"
    else:
        message = f"已知支出 {summary.known_cny} 元，预计标准内 {summary.within_cny} 元。"
        if summary.excess_cny != "0.00":
            message += f"住宿超标 {summary.excess_cny} 元，超出部分需例外复核。"
        if data.unallocated:
            message = f"已知支出 {summary.known_cny} 元，住宿合计等待逐晚拆分。"
        if summary.conditional_cny:
            message += f"若高铁为二等座且票据有效，预计标准内合计 {summary.conditional_cny} 元。"
        if summary.estimated:
            message += f"未提供的费用日期按 {day} 制度暂估。"
        if f.receipt_status == "declared_complete":
            message += "普通票据由本人声明齐全，未验真。"
        if manual:
            message += "该席别需人工判断，暂不能创建工单。"
    if route != "blocked":
        message += "请预览后明确确认，仅创建本地模拟工单。"
    if question:
        message += question
    citations = data.citations
    signature = digest(
        [kind, f.city, sorted((c.clause_id, c.content_hash, c.as_of) for c in citations)]
    )
    return Review(
        route=route,
        summary=summary,
        materials=materials,
        missing=missing,
        issues=issues,
        citations=citations,
        policy_hash=signature,
        status=status,
        ticket_status=data.routes[route] if route != "blocked" else None,
        message=message,
        question=question,
    )
