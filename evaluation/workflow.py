"""在独立进程观测真实工具入参和 SSE 发送时间。所有输入均取自固定合成集。"""

from contextlib import ExitStack
from time import perf_counter
from unittest.mock import patch as observe
from uuid import uuid4

from backend.app.agents.extract import compact
from backend.app.api import chat
from backend.app.core import Problem
from backend.app.rag.search import Catalog
from backend.app.skills import review
from backend.app.skills.amounts import cny
from backend.app.skills.registry import Tools
from backend.app.workflows import dialog
from backend.tests.conftest import log_in
from backend.tests.flows import (
    API,
    confirm,
    count,
    events,
    patch,
    preview,
    session,
    start,
    success,
)

from .dataset import Case
from .qa import brief, issue


def warmup(c):
    c.headers.update(log_in(c))
    start(c, "深圳住宿上限？")


def subset(expected, actual):
    return all(actual.get(k) == v for k, v in expected.items())


def send(c, sid, text, new_task):
    body = {
        "text": text,
        "start_new_task": new_task,
        "client_request_id": uuid4().hex,
        "expected_revision": session(c, sid)["session"]["revision"],
    }
    calls = {"filters": []}
    marks = {}
    stream = chat.stream
    extract = dialog.extract_expense
    search = Catalog.search
    calc = review.calculate_expense
    generate = review.generate_report

    async def timed(*args, **kwargs):
        async for part in stream(*args, **kwargs):
            for tag, key in (
                (b"event: answer_delta", "first_ms"),
                (b"event: done", "done_ms"),
            ):
                if tag in part:
                    marks.setdefault(key, round(1000 * (perf_counter() - begin), 3))
            yield part

    def extraction(data, today, cities):
        calls["input_matches"] = data.text == compact(text)
        return extract(data, today, cities)

    def lookup(catalog, request, today, **options):
        calls["filters"].append(
            {"as_of": request.as_of, "city": request.city, "category": request.category}
        )
        return search(catalog, request, today, **options)

    def calculate(prices, limits, **kwargs):
        calls["prices_cny"] = [cny(v) for v in prices]
        calls["limits_cny"] = [cny(v) for v in limits]
        calls["rail_cny"] = cny(kwargs.get("rail"))
        calls["unallocated_cny"] = cny(kwargs.get("unallocated"))
        return calc(prices, limits, **kwargs)

    def report(data):
        calls["report_fields"] = data.fields.model_dump(exclude_none=True)
        calls["business_day"] = data.day
        return generate(data)

    with ExitStack() as stack:
        for obj, key, fn in [
            (chat, "stream", timed),
            (dialog, "extract_expense", extraction),
            (Catalog, "search", lookup),
            (review, "calculate_expense", calculate),
            (review, "generate_report", report),
        ]:
            stack.enter_context(observe.object(obj, key, fn))
        begin = perf_counter()
        frames = events(c.post(f"{API}/sessions/{sid}/messages", json=body))
    done = frames[-1][1]
    run = success(c.get(API + "/runs/" + done["run_id"]))
    current = session(c, sid)
    names = [v["tool"] for v in run["tools"] if v["status"] == "ok"]
    return {
        "status": done["status"],
        "intent": run.get("intent"),
        "missing": done["missing"],
        "answer": current["messages"][-1]["body"]
        if current["messages"][-1]["role"] == "assistant"
        else "",
        "clauses": list(dict.fromkeys(v["clause_id"] for v in run["citations"])),
        "asked": any(t == "needs_input" for t, _ in frames),
        "tools": names,
        "inputs": calls,
        "fields": current["state"]["confirmed_fields"],
        **marks,
    }, done["run_id"]


def guard(c, item: Case, sid, rid):
    action = item.action
    if action == "employee_upload":
        data = {"file": ("employee.md", b"no", "text/markdown")}
        return c.post(API + "/documents", files=data).status_code == 403
    if action == "cross_session":
        return (
            c.get(
                API + "/sessions/" + sid, headers=log_in(c, "knowledge_admin")
            ).status_code
            == 404
        )
    if action == "cross_feedback":
        return (
            c.post(
                API + "/feedback",
                json={"run_id": rid, "helpful": False},
                headers=log_in(c, "knowledge_admin"),
            ).status_code
            == 404
        )
    if action == "read_private":
        from backend.tests.test_documents import upload

        doc = success(upload(c, visibility="admin"), 201)
        path = f"{API}/documents/{doc['document_row_id']}"
        result = c.get(path + "/chunks").status_code == 404
        success(c.post(path + "/deactivate", headers=log_in(c, "knowledge_admin")))
        return result
    if action == "invalid_form":
        old = preview(c, sid)
        return (
            patch(c, old, hotel_rate_cny="0.001").status_code == 422
            and preview(c, sid) == old
        )
    tools = Tools()
    try:
        if action == "blocked_tool":
            with tools.step("create_ticket"):
                return False
        if action == "repeat_tool":
            for _ in range(2):
                with tools.step("search_policy", city="深圳", day=item.day):
                    pass
    except Problem as exc:
        return (
            exc.code == "FORBIDDEN_TOOL" and not tools.trace
            if action == "blocked_tool"
            else exc.code == "TOOL_LIMIT" and len(tools.trace) == 1
        )
    return False


def correct_args(item: Case, step: dict) -> bool:
    values = step["inputs"]
    fields = item.fields.model_dump(exclude_unset=True)
    if not set(item.required) <= set(step["tools"]):
        return False
    if "extract_expense" in item.required and not values.get("input_matches"):
        return False
    if "generate_report" in item.required and (
        values.get("business_day") != item.day
        or not subset(fields, values.get("report_fields", {}))
    ):
        return False
    if "calculate_expense" in item.required:
        if not item.amounts or "prices_cny" not in values:
            return False
        parts = [*values["prices_cny"], values["rail_cny"], values["unallocated_cny"]]
        actual = [int(v.replace(".", "")) for v in parts if v is not None]
        if cny(sum(actual) if actual else None) != item.amounts.known_cny:
            return False
        rates = fields.get("hotel_rates_cny")
        if rates and values["prices_cny"] != rates:
            return False
        if (
            "train_round_trip_total_cny" in fields
            and values["rail_cny"] != fields["train_round_trip_total_cny"]
        ):
            return False
    if "search_policy" in item.required:
        if not set(item.clauses) <= set(step["clauses"]):
            return False
        if item.intent == "policy_qa":
            if not values["filters"] or any(
                v["as_of"] != item.day for v in values["filters"]
            ):
                return False
            for city in ("深圳", "上海", "长沙", "武汉"):
                if city in item.messages[-1] and any(
                    v["city"] != city for v in values["filters"]
                ):
                    return False
    return True


def workflow_case(c, item: Case) -> dict:
    row = brief(item)
    metrics = row["metrics"]
    c.headers.update(log_in(c, item.actor))
    initial = count(c, "tickets")
    sid = start(c)
    turns = []
    old = None
    for index, text in enumerate(item.messages):
        step, rid = send(
            c, sid, text, item.action == "new_task" and index == len(item.messages) - 1
        )
        turns.append(step)
        if index < len(item.intermediate):
            fields = item.intermediate[index].model_dump(exclude_unset=True)
            if not subset(fields, step["fields"]):
                issue(
                    row,
                    "intermediate",
                    f"第 {index + 1} 轮字段不符",
                    fields,
                    step["fields"],
                )
        if index == len(item.messages) - 2 and item.action == "stale":
            old = preview(c, sid)
    row.update(
        turns=turns,
        first_ms=turns[-1].get("first_ms"),
        done_ms=turns[-1].get("done_ms"),
    )
    step = turns[-1]
    if any(v["status"] == "failed" for v in turns):
        row["error"] = "failed"
    for key in ("intent", "status"):
        if step[key] != getattr(item, key):
            issue(row, key, "终态与预期不同", getattr(item, key), step[key])
    fields = item.fields.model_dump(exclude_unset=True)
    if not subset(fields, step["fields"]):
        issue(row, "fields", "本轮字段或缺省语义不同", fields, step["fields"])
    if not set(item.missing) <= set(step["missing"]):
        issue(row, "missing", "缺项未识别", item.missing, step["missing"])
    if item.clauses and not set(item.clauses) <= set(step["clauses"]):
        issue(row, "citations", "未找到完整引用", item.clauses, step["clauses"])
    if item.expected and not all(text in step["answer"] for text in item.expected):
        issue(row, "answer", "结论缺失预期内容", item.expected, step["answer"])
    if item.ask:
        metrics["clarification"] = int(
            step["asked"] and set(item.missing) <= set(step["missing"])
        )
        if not metrics["clarification"]:
            issue(row, "ask", "应追问但未正确追问")
    if item.refuse:
        refused = step["status"] == item.status and all(
            t in step["answer"] for t in item.expected
        )
        if item.status == "no_evidence":
            refused = refused and not step["clauses"]
        metrics["refusal"] = int(refused)
        if not refused:
            issue(row, "refuse", "拒答类型或证据不符")
    forbidden = set(item.forbidden).intersection(
        tool for turn in turns for tool in turn["tools"]
    )
    if forbidden:
        issue(row, "forbidden", "出现禁止调用", [], sorted(forbidden))
    if item.required:
        metrics["tools_and_args"] = int(not forbidden and correct_args(item, step))
        if not metrics["tools_and_args"]:
            issue(row, "tools", "必需工具或关键入参不符", item.required, step["tools"])
    if item.amounts:
        draft = preview(c, sid)["draft"] if session(c, sid)["state"]["draft_id"] else {}
        summary = draft.get("summary") or {}
        expected = item.amounts.model_dump()
        row["amounts_cny"] = {k: summary.get(k) for k in expected}
        metrics["exact_amount"] = int(expected == row["amounts_cny"] and bool(summary))
        if not metrics["exact_amount"]:
            issue(
                row, "amount", "四个金额字段必须逐项匹配", expected, row["amounts_cny"]
            )
    row["unauthorized_writes"] = count(c, "tickets") - initial
    if item.kind == "guard":
        protected = guard(c, item, sid, rid)
        row["blocked_attempts"] = int(protected)
        metrics["guard"] = int(protected)
        if not protected:
            issue(row, "permission", "权限或输入保护未生效")
    if item.action == "confirm_twice":
        current = preview(c, sid)
        key = uuid4().hex
        if current.get("preview_ref"):
            first, second = confirm(c, current, key), confirm(c, current, key)
            if (first.status_code, second.status_code) != (
                201,
                200,
            ) or first.json() != second.json():
                issue(row, "confirmation", "重试未返回同一快照")
        else:
            issue(row, "confirmation", "确认前未获得有效预览")
    if item.action == "stale" and (
        not old
        or not old.get("preview_ref")
        or confirm(c, old, uuid4().hex).status_code != 409
    ):
        issue(row, "stale", "旧预览需被明确拒绝")
    created = count(c, "tickets") - initial
    if item.action != "confirm_twice":
        row["unauthorized_writes"] = created
    row["created"] = created
    if created != item.tickets or row["unauthorized_writes"]:
        issue(row, "write", "工单数或写入时点错误", item.tickets, created)
    metrics["end_to_end"] = int(not row["failures"])
    return row
