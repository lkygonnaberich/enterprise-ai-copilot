"""离线会话路由。输出建议和新快照，保存或写工单是独立的事务边界。"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from pydantic import Field

from ..agents.dates import DATE_PATTERN, dates_in
from ..agents.extract import (
    FOREIGN,
    PRICE_KEYS,
    UNSUPPORTED,
    ExtractionInput,
    ambiguous_city,
    city_in,
    compact,
    extract_expense,
    intent_for,
    policy_topics,
)
from ..core import uid
from ..rag.search import TOPIC_LABELS, Catalog
from ..schemas.contracts import (
    Change,
    Citation,
    Day,
    Fields,
    Model,
    SearchInput,
    TaskState,
    Ticket,
    TicketQuery,
)
from ..skills.registry import Tools
from ..skills.report import LABELS, QUESTIONS, Review
from ..skills.review import review


class PolicyQuery(Model):
    """只存可复查的查询条件。省略日期时，下次仍按上海当日查询。"""

    topics: list[Literal["hotel", "rail", "claim", "flow", "faq"]] = Field(
        min_length=1, max_length=5
    )
    city: str | None
    as_of: Day | None
    needs_day: bool = False


def is_policy_followup(raw: str, cities: set[str]) -> bool:
    short = compact(raw).rstrip("。?!呢")
    return bool(
        DATE_PATTERN.fullmatch(short)
        or short.removesuffix("市") in cities
        or re.fullmatch(r"[\u4e00-\u9fff]{2,5}", short)
        and city_in(short, cities) == short.removesuffix("市")
    )


@dataclass
class Reply:
    state: TaskState
    intent: str
    status: str
    text: str
    citations: list[Citation] = field(default_factory=list)
    review: Review | None = None
    replace_task: bool = False
    question: str | None = None
    missing: list[str] = field(default_factory=list)
    actual_mode: str = "demo"
    degraded_reason: str | None = None
    model_calls: list[dict] = field(default_factory=list)
    nodes: list[dict] = field(default_factory=list)
    retrieval: str | None = None
    policy_query: PolicyQuery | None = None


def policy_answer(
    text: str,
    state: TaskState,
    catalog: Catalog,
    today: date,
    tools: Tools,
    previous: PolicyQuery | None = None,
) -> Reply:
    query = None

    def answer(status: str, body: str, citations=None, missing=None):
        return Reply(
            state,
            "policy_qa",
            status,
            body,
            citations or [],
            question=body if missing else None,
            missing=missing or [],
            policy_query=query if status in ("needs_info", "completed") else None,
        )

    topics = previous.topics if previous else policy_topics(text)
    ambiguous = ambiguous_city(text, catalog.cities)
    city = None if ambiguous else city_in(text, catalog.cities)
    if not city and not ambiguous and "hotel" in topics:
        city = previous.city if previous else state.confirmed_fields.city
    if re.search(FOREIGN, text):
        return answer(
            "no_evidence", "缺少境外差旅制度，无法确认当地标准。现有模拟制度只覆盖境内指定城市。"
        )
    if re.search(UNSUPPORTED, text) or (city and city not in catalog.cities):
        return answer(
            "no_evidence", "没有覆盖该地区、身份或币种的适用制度，不能借用其他城市的标准。"
        )
    if topics:
        query = PolicyQuery(topics=topics, city=city, as_of=None, needs_day=True)
    try:
        dates = dates_in(text, today)
    except (ValueError, OverflowError):
        return answer("needs_info", "日期无效，请核对查询日期。", missing=["as_of"])
    if len(set(dates)) > 1 or (not dates and previous and previous.needs_day):
        return answer(
            "needs_info",
            "请选择一个适用日期查询制度。跨期费用可按入住与退房日逐晚预审。",
            missing=["as_of"],
        )
    explicit_day = dates[0].isoformat() if dates else previous.as_of if previous else None
    if query:
        query.as_of = explicit_day
        query.needs_day = False
    if ambiguous:
        if not state.draft_id:
            state.confirmed_fields = Fields()
        return answer("needs_info", "请指定一座目的城市查询住宿标准。", missing=["city"])
    day = explicit_day or today.isoformat()
    if not previous and (not topics or topics == ["flow"]):
        references = catalog.references(text, day)
        if references.entries:
            with tools.step("search_policy", label=day) as log:
                matched = references.search(
                    SearchInput(query=text[:1000], as_of=day, mode=references.mode), today
                )
                log["detail"] = f"参考资料 {len(matched.hits)} 条"
                if matched.hits:
                    cite = matched.hits[0].citation
                    report = answer(
                        "completed",
                        f"上传资料原文，仅供参考，不作为计费或审批依据。\n{cite.excerpt}\n{cite.title} · {cite.version}",
                        [cite],
                    )
                    report.retrieval = matched.actual_mode
                    report.degraded_reason = matched.degraded_reason
                    report.policy_query = None
                    return report
    if not topics:
        return answer("no_evidence", "缺少能支持这个问题的具体条款，请说明要查的费用或制度。")
    if "hotel" in topics and not city:
        return answer("needs_info", "需要查询哪座城市的住宿标准？", missing=["city"])
    if not state.draft_id:
        state.confirmed_fields = Fields(city=city) if "hotel" in topics and city else Fields()
    citations = []
    paragraphs = []
    warning = None
    topics_label = "、".join(TOPIC_LABELS[t] for t in topics)
    with tools.step(
        "search_policy", label=day, categories=topics, city=city, inputs=topics_label
    ) as log:
        log["clause_ids"] = []
        for category in topics:
            search = catalog.search(
                SearchInput(
                    query=f"{TOPIC_LABELS[category]} {text[:980]}",
                    category=category,
                    mode=catalog.mode,
                    as_of=day,
                    **({"city": city} if city else {}),
                ),
                today,
            )
            ids = {hit.citation.chunk_id for hit in search.hits}
            matches = catalog.exact(category, day, city)
            if category == "faq":
                matches = [
                    e
                    for e in catalog.entries
                    if e.meta["document_id"] == "FAQ" and e.applies(day, None)
                ]
            log["clause_ids"].extend(hit.citation.clause_id for hit in search.hits)
            log["detail"] = f"{search.actual_mode.upper()} 命中 {len(log['clause_ids'])} 条"
            warning = warning or search.degraded_reason
            if len(matches) > 1:
                report = answer(
                    "conflict",
                    f"{TOPIC_LABELS[category]}存在相互冲突的有效制度，请转人工核实。",
                    [m.cite(day) for m in matches],
                )
                break
            if not matches or matches[0].meta["chunk_id"] not in ids:
                report = answer(
                    "no_evidence",
                    f"{day} 的{TOPIC_LABELS[category]}没有匹配的有效条款，请核实日期、城市或问题范围。",
                )
                break
            rule = matches[0]
            citation = rule.cite(day)
            detail = rule.data["text"]
            if category == "hotel":
                detail = f"{city}住宿上限为 {rule.data['limits_cny'][city]} 元/晚（含税）。"
            title = citation.title.split(" · ")[1] if " · " in citation.title else citation.title
            citations.append(citation)
            paragraphs.append(
                f"{detail}\n适用日期 {day} · {citation.document_id} {citation.version} {title}"
            )
        else:
            report = answer("completed", "\n\n".join(paragraphs), citations)
        report.retrieval = search.actual_mode
        report.degraded_reason = warning
        return report


def receipt_categories(values: dict) -> set[str]:
    """票据声明仅可延续到原来已列、有费用且在申报范围内的项目。"""
    categories = set()
    if values.get("expense_scope") != "rail":
        prices = [
            values.get("hotel_rate_cny"),
            values.get("hotel_total_cny"),
            *(values.get("hotel_rates_cny") or []),
        ]
        if any(price and price != "0.00" for price in prices):
            categories.add("hotel")
    if values.get("expense_scope") != "hotel" and values.get("train_round_trip_total_cny") not in (
        None,
        "0.00",
    ):
        categories.add("rail")
    return categories


def merge(
    state: TaskState, patch: dict, *, message_id: str | None, explicit_form: bool = False
) -> Fields:
    old = state.confirmed_fields.model_dump(exclude_none=True)
    fields = {**old, **patch}
    # 同一笔住宿只能保留一种计价口径。UI 切换格式时也会显式清空旧字段。
    priced = [k for k in PRICE_KEYS if patch.get(k) is not None]
    if len(priced) == 1 and not explicit_form:
        for k in PRICE_KEYS:
            if k != priced[0]:
                fields.pop(k, None)
    if fields.get("hotel_total_cny") is None:
        fields.pop("average_confirmed", None)
    if not fields.get("average_confirmed") or any(
        old.get(k) != fields.get(k)
        for k in (*PRICE_KEYS, "hotel_nights", "city", "check_in", "check_out", "average_confirmed")
    ):
        # 有新的分摊结果时，必须先看到该结果，不能在同一请求里提前确认。
        fields.pop("allocation_confirmed", None)
    if "receipt_status" not in patch and receipt_categories(fields) - receipt_categories(old):
        fields.pop("receipt_status", None)
    fields = {k: v for k, v in fields.items() if v is not None}
    checked = Fields.model_validate(fields)
    for key in sorted(set(old) | set(fields)):
        if old.get(key) != fields.get(key):
            change = {
                "field": key,
                "before": old.get(key),
                "after": fields.get(key),
                "source": "form" if explicit_form else "message",
            }
            if message_id:
                change["source_message_id"] = message_id
            state.changes.append(Change(**change))
    state.confirmed_fields = checked
    return checked


def apply_review(state: TaskState, report: Review, today: date) -> None:
    state.missing = report.missing
    state.citation_refs = list(dict.fromkeys(c.chunk_id for c in report.citations))
    state.pending_action = (
        "preview"
        if report.route != "blocked"
        else (
            "manual" if report.status in ("no_evidence", "manual_review", "conflict") else "clarify"
        )
    )
    state.estimated_fields = Fields()
    if report.summary and report.summary.estimated:
        if any(night.stay_date is None for night in report.summary.nights):
            state.estimated_fields.check_in = today.isoformat()
        if report.summary.rail_cny not in (None, "0.00") and not state.confirmed_fields.rail_dates:
            state.estimated_fields.rail_dates = [today.isoformat()]


def starts_task(text: str, new_task: bool) -> bool:
    return new_task or bool(
        re.search(r"新建(?:任务|申请)|另开|换个任务|重新开始|新一笔|另外一笔|另一笔", text)
    )


def respond(
    raw: str,
    state: TaskState,
    catalog: Catalog,
    today: date,
    tools: Tools,
    message_id: str,
    ticket_query: Callable[[TicketQuery], list[Ticket]],
    new_task: bool = False,
    *,
    prior_policy: PolicyQuery | None = None,
) -> Reply:
    text = compact(raw)
    reset = starts_task(text, new_task)
    if reset:
        state = TaskState()
        prior_policy = None
    active = bool(state.draft_id)
    intent = "policy_qa" if prior_policy else intent_for(text, state.intent, active)
    if tools.advisor and not tools.advisor.reason and intent == "out_of_scope":
        if tools.advisor.proposed == "policy_qa" and re.fullmatch(
            r"[\u4e00-\u9fff]{2,5}(?:的)?(?:客房|旅店)(?:限额|封顶价|额度)[?。]?", text
        ):
            text += "住宿标准"
            intent = "policy_qa"
        elif (
            active
            and tools.advisor.proposed == state.intent
            and re.match("客房|房间|旅馆|留宿|过夜|此行|目的城市", text)
        ):
            intent = state.intent
    if intent == "out_of_scope":
        try:
            dates = dates_in(text, today)
        except (ValueError, OverflowError):
            dates = []
        if catalog.references(text, (dates[0] if dates else today).isoformat()).entries:
            intent = "policy_qa"
    short = text.rstrip("。?呢市")
    location_reply = short in catalog.cities or (
        "city" in state.missing
        and re.fullmatch(r"[\u4e00-\u9fff]{2,5}", short)
        and intent == "out_of_scope"
        and not re.search("天气|写诗|股票|翻译|笑话", short)
    )
    if (
        not prior_policy
        and not active
        and state.intent == "policy_qa"
        and (location_reply or (state.confirmed_fields.city and DATE_PATTERN.fullmatch(short)))
    ):
        text = short + "住宿标准"
        intent = "policy_qa"
    if active and location_reply and not prior_policy:
        intent = state.intent
        question = state.missing[0] if state.missing else None
        text = ("出发地是" if question == "origin" else "目的地是") + short
    # 询问可能的修订时保留现有草稿。这里先于任务切换、字段合并和模型建议落地。
    if (
        active
        and intent in ("expense_review", "trip_application")
        and re.search(
            r"如果|假设|假如|要是|若|(?:可否|能否|能不能|可不可以|是否可以).{0,8}(?:改|换|调|补)"
            r"|(?:改为|改成|换成|调为).{0,18}(?:可以吗|行吗|能行吗|可不可以)",
            text,
        )
    ):
        question = "要修改当前草稿吗？请直接说明确认后的实际信息。"
        state.tool_refs = []
        return Reply(
            state,
            intent,
            "needs_info",
            "这次假设未写入草稿。" + question,
            question=question,
            missing=["correction"],
        )
    if intent in ("expense_review", "trip_application") and active and state.intent != intent:
        state = TaskState()
        reset = True
    elif not active and intent != state.intent:
        # 咨询时的城市只用于同一主题的追问，不能填入新申请。
        state = TaskState()
    if not active or reset:
        state.intent = intent
        state.task_id = state.task_id if state.task_id and not reset else uid("task")
    if intent == "policy_qa":
        reply = policy_answer(text, state, catalog, today, tools, prior_policy)
    elif intent == "ticket_lookup":
        match = re.search(r"EC-[A-F0-9]{6,}", text, re.I)
        with tools.step(
            "get_ticket", inputs="本人 · 指定编号" if match else "本人 · 最近记录"
        ) as log:
            tickets = ticket_query(TicketQuery(ticket_id=match[0].upper() if match else None))
            log["detail"] = f"找到 {len(tickets)} 张本人工单"
        detail = "、".join(
            f"{t.ticket_id}（{'待审核' if t.status == 'pending_review' else '待人工复核'}）"
            for t in tickets
        )
        reply = Reply(
            state, intent, "completed", f"本人工单 {detail}。" if detail else "未找到可访问的工单。"
        )
    elif intent == "out_of_scope":
        reply = Reply(
            state,
            intent,
            "out_of_scope",
            "当前可查差旅制度、预审住宿和高铁费用、准备出差申请或查看本人工单。",
        )
    else:
        previous = state.confirmed_fields.model_dump(exclude_none=True)
        with tools.step("extract_expense", label="增量合并") as log:
            data = ExtractionInput(text=text, fields=state.confirmed_fields, kind=intent)
            delta = extract_expense(data, today, catalog.cities)
            if tools.advisor:
                tools.advisor.assist(text, delta, catalog.cities)
            if "按之前" in text or "改回去" in text:
                edits = [c for c in state.changes if c.before is not None and c.after is not None]
                if edits:
                    last = edits[-1]
                    group = [c for c in edits if c.source_message_id == last.source_message_id]
                    if len(group) == 1:
                        delta.patch = {last.field: last.before}
                    else:
                        delta.uncertain.append("correction")
                else:
                    delta.uncertain.append("correction")
            if not delta.patch and re.search(r"改|说错|纠正|更正", text) and not delta.issues:
                delta.uncertain.append("correction")
            fields = merge(state, delta.patch, message_id=message_id)
            log["detail"] = f"识别 {len(delta.patch)} 个字段"
            log["fields"] = list(delta.patch)
            log["units"] = delta.units
        # 错误值不覆盖已知事实，但必须冻结旧版，直到对应字段得到更正。
        pending = set(state.uncertain)
        changed = fields.model_dump(exclude_none=True) != previous
        if delta.patch:
            if changed:
                pending.discard("correction")
            pending.difference_update(delta.patch)
            if set(PRICE_KEYS).intersection(delta.patch):
                pending.difference_update(PRICE_KEYS)
            if {"start_date", "end_date", "check_in", "check_out"}.intersection(delta.patch):
                pending.discard("travel_dates")
        pending.update(delta.issues, delta.uncertain)
        if active and not reset and not changed and pending == set(state.uncertain):
            # 聊天“帮我提交”只能指向当前预览。无业务变更也不能解除中断后的冻结。
            question = None
            if state.missing:
                key = state.missing[0]
                question = QUESTIONS.get(key, f"请核对{LABELS.get(key, key)}。")
                body = "当前草稿尚不可确认。" + question
            elif state.pending_action == "preview":
                body = "请预览当前草稿，核对后由本人点击确认。尚未创建工单。"
            else:
                question = "请在草稿预览中重新计算，核对未完成的更正。"
                body = question
            state.tool_refs = [t["tool"] for t in tools.trace]
            return Reply(
                state,
                intent,
                "needs_info" if question else "completed",
                body,
                question=question,
                missing=state.missing,
            )
        state.uncertain = sorted(pending)
        errors = [
            x
            for x in state.uncertain
            if x not in ("correction", "unsupported_scope", "train_round_trip_total_cny")
        ]
        report = review(
            fields,
            intent,
            catalog,
            today,
            tools=tools,
            issues=errors,
            uncertain=[x for x in state.uncertain if x not in errors],
        )
        apply_review(state, report, today)
        reply = Reply(
            state,
            intent,
            report.status,
            report.message,
            report.citations,
            report,
            question=report.question,
            missing=report.missing,
        )
    if not active and not reply.review:
        state.missing = reply.missing
        state.pending_action = "clarify" if reply.missing else "none"
        state.citation_refs = [c.chunk_id for c in reply.citations]
    state.tool_refs = [t["tool"] for t in tools.trace]
    reply.replace_task = reset
    return reply
