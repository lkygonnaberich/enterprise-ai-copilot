"""B06/C06 组合咨询回归。每个子问题分别核对结论、有效期与条款。"""

from dataclasses import replace
from datetime import datetime

import pytest

from backend.app.core import encode
from backend.app.providers import chat

from .conftest import connect, log_in
from .flows import API, CORRECT, EXAMPLE, count, patch, preview, session, start, success, talk
from .test_deepseek import BASE, DUMMY, SimulatedHTTP

RAIL = ("RAIL-v1.0-04", "高铁二等座", "其他席别交人工判断", "往返合计只计一次")
CLAIM = ("CLAIM-v1.0-08", "入住明细", "交通需行程与费用凭证", "情况说明和负责人审批记录")
FLOW = ("FLOW-v1.0-03", "本人明确确认", "待审核", "待人工复核")
FAQ = ("FAQ-v1.0-01", "退房日不计", "每晚查看当天适用")

CASES = {
    "M01": (
        "长沙的住宿限额是多少？高铁可以坐一等座吗？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "350.00 元/晚"), RAIL],
    ),
    "M02": (
        "去武汉住酒店每晚最多能报多少，报销时要提供哪些材料？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "380.00 元/晚"), CLAIM],
    ),
    "M03": (
        "上海住宿封顶金额是多少？高铁往返合计算几次？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "550.00 元/晚"), RAIL],
    ),
    "M04": (
        "2026年9月30日深圳的住宿标准是多少，动车能报什么席别？",
        "2026-09-30",
        [("TRAVEL-v2.0-12", "450.00 元/晚"), RAIL],
    ),
    "M05": ("高铁允许乘坐什么席别，超标后怎么处理？", "2026-12-27", [RAIL, FLOW]),
    "M06": ("超标后要交哪些材料，超标申请怎么处理？", "2026-12-27", [CLAIM, FLOW]),
    "M07": ("住宿发票和二等座车票的凭证要求是什么？", "2026-12-27", [CLAIM]),
    "M08": ("酒店和高铁的报销材料清单是什么？", "2026-12-27", [CLAIM]),
    "M09": (
        "长沙出差，住宿标准、火车席别和所需材料分别是什么？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "350.00 元/晚"), RAIL, CLAIM],
    ),
    "M10": (
        "武汉的住宿上限是多少？跨版本要怎么算？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "380.00 元/晚"), FAQ],
    ),
    "M11": ("高铁往返合计是算一次还是两次？另外需要哪些票据？", "2026-12-27", [RAIL, CLAIM]),
    "M12": (
        "深圳每晚最多报多少？需要提供哪些发票？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "500.00 元/晚"), CLAIM],
    ),
    "M13": (
        "去上海出差，宾馆限额、动车席别和报销流程分别怎么规定？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "550.00 元/晚"), RAIL, FLOW],
    ),
    "M14": (
        "2026年10月1日深圳住宿标准和报销凭证要求是什么？",
        "2026-10-01",
        [("TRAVEL-v2.1-12", "500.00 元/晚"), CLAIM],
    ),
    "M15": (
        "武汉住宿上限、退房日是否计费、报销材料和申请流程分别有什么要求？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "380.00 元/晚"), CLAIM, FLOW, FAQ],
    ),
    "M16": (
        "上海的酒店标准和高铁席别分别是多少？还需要哪些凭证？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "550.00 元/晚"), RAIL, CLAIM],
    ),
    "N01": (
        "出差去武汉，酒店每晚限额和车票往返合计怎么算？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "380.00 元/晚"), RAIL],
    ),
    "N02": (
        "深圳住宿一晚最高可以报多少？同时想了解超标后的处理流程。",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "500.00 元/晚"), FLOW],
    ),
    "N03": (
        "我想问长沙的住宿标准，还有高铁能坐什么座位？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "350.00 元/晚"), RAIL],
    ),
    "N04": (
        "2026年9月30日的上海酒店上限、交通席别和申请流程是什么？",
        "2026-09-30",
        [("TRAVEL-v2.0-12", "500.00 元/晚"), RAIL, FLOW],
    ),
    "N05": ("报销需要准备哪些凭证？超出住宿标准要怎么处理？", "2026-12-27", [CLAIM, FLOW]),
    "N06": ("高铁一等座的报销材料需要哪些？", "2026-12-27", [CLAIM]),
    "N07": ("超标例外需要哪些材料，哪些要走人工复核？", "2026-12-27", [CLAIM, FLOW]),
    "N08": (
        "2026年10月1日深圳住宿限额、退房日规则和交通报销凭证有哪些？",
        "2026-10-01",
        [("TRAVEL-v2.1-12", "500.00 元/晚"), CLAIM, FAQ],
    ),
    "actual-limit-and-route": (
        "深圳的住宿标准是多少？超过住宿上限如何处理？",
        "2026-12-27",
        [("TRAVEL-v2.1-12", "500.00 元/晚"), FLOW],
    ),
    "excess-materials-only": ("超过住宿上限需要什么材料？", "2026-12-27", [CLAIM]),
    "flow-only": ("超出住宿标准要怎么处理？", "2026-12-27", [FLOW]),
    "expense-over-cap": ("住宿费超过限额了，怎么处理？", "2026-12-27", [FLOW]),
}


def assert_subanswers(answer, day, expected):
    paragraphs = answer["body"].split("\n\n")
    assert len(paragraphs) == len(answer["citations"]) == len(expected)
    for (clause, *facts), ref, paragraph in zip(
        expected, answer["citations"], paragraphs, strict=True
    ):
        assert ref["clause_id"] == clause and ref["as_of"] == day
        assert all(fact in paragraph for fact in facts) and day in paragraph
        assert ref["document_id"] in paragraph and ref["version"] in paragraph


@pytest.mark.parametrize("question,day,expected", CASES.values(), ids=list(CASES))
def test_t01_t02_policy_subquestions_match_their_own_citations(client, question, day, expected):
    sid = start(client)
    done = talk(client, sid, question)
    assert count(client, "drafts") == count(client, "tickets") == 0
    assert done["status"] == "completed"
    assert_subanswers(session(client, sid)["messages"][-1], day, expected)
    result = success(client.post(API + "/knowledge/search", json={"query": question, "limit": 5}))
    hits = [hit["citation"] for hit in result["hits"]]
    assert sorted(c["clause_id"] for c in hits) == sorted(item[0] for item in expected)
    assert all(c["as_of"] == day for c in hits)


def test_t10_expense_route_search_obeys_scope_filters_and_deactivation(client):
    path = API + "/knowledge/search"
    question = "超出住宿标准要怎么处理？"
    matched = success(client.post(path, json={"query": question, "limit": 1}))
    assert [hit["citation"]["document_id"] for hit in matched["hits"]] == ["FLOW"]
    for filters in ({"category": "rail"}, {"city": "东京"}, {"as_of": "2025-12-31"}):
        result = success(client.post(path, json={"query": question, **filters}))
        assert result["outcome"] == "no_evidence" and not result["hits"]
    other = "我在北京住宿费超过限额了，怎么处理？"
    assert not success(client.post(path, json={"query": other}))["hits"]
    assert talk(client, start(client), other)["status"] == "no_evidence"
    with client.app.state.db.write() as conn:
        conn.exec_driver_sql("UPDATE documents SET status='inactive' WHERE document_id='FLOW'")
    assert not success(client.post(path, json={"query": question}))["hits"]
    assert talk(client, start(client), question)["status"] == "no_evidence"


@pytest.mark.parametrize("simulated", [False, True], ids=["demo", "simulated-deepseek"])
def test_t29_policy_questions_never_replace_shenzhen_draft(config, monkeypatch, simulated):
    if simulated:
        config = replace(
            config, mode="llm", llm_base_url=BASE, llm_model="deepseek-flash", llm_api_key=DUMMY
        )
        # 模拟模型会把部分咨询误判为预审。工作流仍须只读检索，避免改写已有行程。
        provider = SimulatedHTTP(config)
        monkeypatch.setattr(chat, "make_provider", lambda cfg: provider)
    with connect(config) as client:
        client.headers.update(log_in(client))
        sid = start(client, EXAMPLE, CORRECT)
        before = preview(client, sid)
        for question, day, expected in CASES.values():
            done = talk(client, sid, question)
            assert preview(client, sid) == before, question
            assert done["status"] == "completed", question
            assert_subanswers(session(client, sid)["messages"][-1], day, expected)
            run = success(client.get(API + "/runs/" + done["run_id"]))
            assert [t["tool"] for t in run["tools"]] == ["search_policy"]
            if simulated:
                assert run["actual_mode"] == "llm" and not run.get("degraded_reason")
                assert all(
                    v["source"] == "simulated" and v["status"] == "ok" for v in run["model_calls"]
                )
                assert [v["tool"] for v in run["model_calls"] if v.get("paired")] == [
                    "search_policy"
                ]
        assert count(client, "draft_versions") == 2 and count(client, "tickets") == 0


@pytest.mark.parametrize("simulated", [False, True], ids=["demo", "simulated-deepseek"])
def test_t02_t20_followup_retains_topics_and_day_after_restart(config, monkeypatch, simulated):
    if simulated:
        config = replace(
            config, mode="llm", llm_base_url=BASE, llm_model="deepseek-flash", llm_api_key=DUMMY
        )
        provider = SimulatedHTTP(config)
        monkeypatch.setattr(chat, "make_provider", lambda cfg: provider)
    with connect(config) as client:
        client.headers.update(log_in(client))
        sid = start(client, "2026年9月30日住宿标准和高铁席别分别怎么规定？")
        assert session(client, sid)["state"]["missing"] == ["city"]
    with connect(config) as client:
        client.headers.update(log_in(client))
        for message, day, version, amount in (
            ("深圳", "2026-09-30", "v2.0", "450.00"),
            ("2026年10月1日呢？", "2026-10-01", "v2.1", "500.00"),
            ("武汉市呢？", "2026-10-01", "v2.1", "380.00"),
        ):
            done = talk(client, sid, message)
            assert done["status"] == "completed" and done["actual_mode"] == config.actual_mode
            answer = session(client, sid)["messages"][-1]
            assert_subanswers(answer, day, [(f"TRAVEL-{version}-12", amount), RAIL])
            run = success(client.get(API + "/runs/" + done["run_id"]))
            assert [t["tool"] for t in run["tools"]] == ["search_policy"]
            assert "policy_query" not in run
        assert count(client, "drafts") == count(client, "tickets") == 0


def test_t29_followup_does_not_replace_destination_or_hide_explicit_correction(client):
    sid = start(client, EXAMPLE, CORRECT)
    original = preview(client, sid)
    question = "2026年9月30日深圳和武汉的住宿标准和高铁席别怎么规定？"
    assert talk(client, sid, question)["status"] == "needs_info"
    answer = talk(client, sid, "武汉")
    assert preview(client, sid) == original
    assert answer["status"] == "completed"
    assert_subanswers(
        session(client, sid)["messages"][-1], "2026-09-30", [("TRAVEL-v2.0-12", "330.00"), RAIL]
    )
    talk(client, sid, "目的地改为长沙。")
    assert session(client, sid)["state"]["confirmed_fields"]["city"] == "长沙"
    assert preview(client, sid)["draft"]["version"] == 3
    assert count(client, "tickets") == 0


def test_t10_t14_followup_rechecks_current_clauses_and_stays_in_session(client):
    sid = start(client, "深圳住宿上限、报销凭证和流程是什么？")
    other = start(client, "高铁席别有什么规定？")
    talk(client, other, "2026年9月30日呢？")
    assert_subanswers(session(client, other)["messages"][-1], "2026-09-30", [RAIL])
    with client.app.state.db.write() as conn:
        conn.exec_driver_sql("UPDATE documents SET status='inactive' WHERE document_id='CLAIM'")
    assert talk(client, sid, "武汉呢？")["status"] == "no_evidence"
    assert not session(client, sid)["messages"][-1]["citations"]
    assert count(client, "drafts") == 0


def test_t29_followup_expires_on_new_task_and_form_change(client):
    question = "2026年9月30日住宿上限和席别规定是什么？"
    sid = start(client, question)
    talk(client, sid, "深圳", new_task=True)
    assert not session(client, sid)["messages"][-1]["citations"]
    active = start(client, EXAMPLE, "上海住宿上限和高铁席别是什么？")
    success(patch(client, preview(client, active), hotel_rate_cny="480.00"))
    talk(client, active, "武汉")
    assert session(client, active)["state"]["confirmed_fields"]["city"] == "武汉"
    assert preview(client, active)["draft"]["version"] == 3


def test_t02_followup_invalid_or_multiple_days_need_one_explicit_day(client):
    sid = start(client, "2026年9月30日和10月1日深圳住宿上限及高铁席别？")
    assert session(client, sid)["state"]["missing"] == ["as_of"]
    assert talk(client, sid, "2026年2月30日")["status"] == "needs_info"
    assert not session(client, sid)["messages"][-1]["citations"]
    assert talk(client, sid, "2026年9月30日")["status"] == "completed"
    assert_subanswers(
        session(client, sid)["messages"][-1], "2026-09-30", [("TRAVEL-v2.0-12", "450.00"), RAIL]
    )


def test_t02_followup_keeps_explicit_day_only_across_shanghai_midnight(config):
    now = datetime.fromisoformat("2026-09-30T15:59:59+00:00")
    with connect(replace(config, clock=lambda: now)) as client:
        client.headers.update(log_in(client))
        implicit = start(client, "住宿标准和高铁席别怎么规定？")
        explicit = start(client, "今天住宿标准和高铁席别怎么规定？")
        now = datetime.fromisoformat("2026-09-30T16:00:00+00:00")
        for sid, day, version, price in (
            (implicit, "2026-10-01", "v2.1", "500.00"),
            (explicit, "2026-09-30", "v2.0", "450.00"),
        ):
            talk(client, sid, "深圳")
            assert_subanswers(
                session(client, sid)["messages"][-1], day, [(f"TRAVEL-{version}-12", price), RAIL]
            )


def test_t12_t16_followup_model_omits_active_expense_amounts(config, monkeypatch):
    cfg = replace(
        config, mode="llm", llm_base_url=BASE, llm_model="deepseek-flash", llm_api_key=DUMMY
    )
    provider = SimulatedHTTP(cfg)
    monkeypatch.setattr(chat, "make_provider", lambda cfg: provider)
    with connect(cfg) as client:
        client.headers.update(log_in(client))
        sid = start(client, EXAMPLE, CORRECT)
        before = preview(client, sid)
        offset = len(provider.sent)
        for question in ("深圳和武汉住宿标准和高铁席别怎么规定？", "武汉", "2026年9月30日呢？"):
            done = talk(client, sid, question)
            assert done["actual_mode"] == "llm"
            assert preview(client, sid) == before
        sent = encode(provider.sent[offset:])
        assert "480.00" not in sent and "860.00" not in sent
        assert_subanswers(
            session(client, sid)["messages"][-1], "2026-09-30", [("TRAVEL-v2.0-12", "330.00"), RAIL]
        )
