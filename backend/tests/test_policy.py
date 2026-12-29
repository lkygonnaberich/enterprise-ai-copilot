"""检索、规则命中和证据定位都从实际用户身份出发。"""

import json
import shutil
from dataclasses import replace
from datetime import datetime

import pytest

from backend.app.core import ROOT, digest
from backend.app.rag.search import bm25, tokenize

from .conftest import connect, log_in
from .flows import API, EXAMPLE, amounts, count, preview, session, start, success, talk


@pytest.mark.parametrize(
    "query,day,version,limit",
    [
        ("深圳出差，住宿标准是多少？", "2026-12-27", "v2.1", "500.00"),
        ("2026-09-30 深圳住一晚，住宿上限多少？", "2026-09-30", "v2.0", "450.00"),
        ("2026年10月1日深圳酒店上限是多少？", "2026-10-01", "v2.1", "500.00"),
    ],
    ids=["T01", "T02", "first-day"],
)
def test_versioned_policy(client, query, day, version, limit):
    sid = start(client)
    assert talk(client, sid, query)["status"] == "completed"
    answer = session(client, sid)["messages"][-1]
    assert day in answer["body"] and limit in answer["body"]
    assert ("500.00" if version == "v2.0" else "450.00") not in answer["body"]
    (citation,) = answer["citations"]
    assert citation["clause_id"] == f"TRAVEL-{version}-12" and citation["as_of"] == day
    result = success(
        client.get(
            f"{API}/documents/{citation['document_row_id']}/chunks",
            params={"chunk_id": citation["chunk_id"]},
        )
    )
    assert result["items"][0]["body"] == citation["excerpt"]
    assert limit in citation["excerpt"] and "元/晚" in citation["excerpt"]
    hits = success(
        client.post(
            API + "/knowledge/search",
            json={"query": query, "city": "深圳", "category": "hotel", "as_of": day},
        )
    )
    assert hits["outcome"] == "matched" and len(hits["hits"]) == 1
    assert hits["hits"][0]["citation"] == citation


def test_business_day_uses_shanghai(config):
    for instant, price in [
        ("2026-09-30T15:59:59+00:00", "450.00"),
        ("2026-09-30T16:00:00+00:00", "500.00"),
    ]:
        with connect(
            replace(config, clock=lambda instant=instant: datetime.fromisoformat(instant))
        ) as c:
            c.headers.update(log_in(c))
            sid = start(c, "深圳住宿标准？")
            assert price in session(c, sid)["messages"][-1]["body"]


def test_t03_two_policies_one_stay(client):
    sid = start(client, "深圳 2026 年 9 月 30 日入住，10 月 2 日退房，每晚 480 元，只核住宿。")
    d = preview(client, sid)["draft"]
    assert amounts(d) == ("960.00", "930.00", "30.00", "0.00")
    assert not d["summary"]["estimated"]
    assert [(r["stay_date"], r["clause_id"]) for r in d["summary"]["nights"]] == [
        ("2026-09-30", "TRAVEL-v2.0-12"),
        ("2026-10-01", "TRAVEL-v2.1-12"),
    ]


@pytest.mark.parametrize(
    "query",
    ["东京的住宿标准是多少？", "北京住宿上限", "2025年11月9日深圳酒店标准", "国外高铁席别规定"],
)
def test_t10_no_evidence_has_no_quote_or_citations(client, query):
    sid = start(client)
    done = talk(client, sid, query)
    assert done["status"] == "no_evidence"
    result = session(client, sid)["messages"][-1]
    assert not result["citations"] and "元" not in result["body"]
    if "东京" in query:
        assert "境外" in result["body"]
    assert not session(client, sid)["state"]["draft_id"]


def test_search_limits_and_fallback(client):
    result = success(
        client.post(API + "/knowledge/search", json={"query": "东京住宿标准", "category": "hotel"})
    )
    assert result["outcome"] == "no_evidence" and result["hits"] == []
    result = success(
        client.post(
            API + "/knowledge/search", json={"query": "深圳住宿", "mode": "hybrid", "limit": 1}
        )
    )
    assert (
        len(result["hits"]) == 1 and result["actual_mode"] == "bm25" and result["degraded_reason"]
    )
    assert (
        client.post(
            API + "/knowledge/search", json={"query": "深圳", "as_of": "2026-02-29"}
        ).status_code
        == 422
    )
    assert "深圳" in tokenize(" 深 圳 ５００.００ 元") and "500" in tokenize("500.00")
    a, b, c = bm25("深圳 住宿", ["深圳住宿深圳住宿", "住宿一个人", "汽车"])
    assert a > b > c == 0 and bm25("空", []) == []


def test_t18_conflict_stops_answer_and_confirmation(config, tmp_path):
    copied = tmp_path / "policies"
    shutil.copytree(ROOT / "knowledge", copied)
    path = copied / "policies.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    old = records["TRAVEL-v2.0-12"]
    old["effective_to"] = "2026-12-31"
    old["content_hash"] = digest({k: v for k, v in old.items() if k != "content_hash"})
    path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    with connect(replace(config, knowledge=copied)) as c:
        c.headers.update(log_in(c))
        sid = start(c)
        assert talk(c, sid, "深圳住宿标准？")["status"] == "conflict"
        answer = session(c, sid)["messages"][-1]
        assert len(answer["citations"]) == 2 and "元" not in answer["body"]
        result = success(
            c.post(API + "/knowledge/search", json={"query": "深圳住宿", "category": "hotel"})
        )
        assert result["outcome"] == "conflict" and len(result["hits"]) == 2
        mixed = "深圳住宿标准和高铁席别分别有什么规定？"
        assert talk(c, sid, mixed)["status"] == "conflict"
        answer = session(c, sid)["messages"][-1]
        assert len(answer["citations"]) == 2 and "元" not in answer["body"]
        assert {ref["document_id"] for ref in answer["citations"]} == {"TRAVEL"}
        mixed_hits = success(c.post(API + "/knowledge/search", json={"query": mixed}))
        assert mixed_hits["outcome"] == "conflict"
        prior = start(c, "2026年9月30日深圳住宿标准和高铁席别怎么规定？")
        assert talk(c, prior, "2026年10月1日呢？")["status"] == "conflict"
        conflict = session(c, prior)["messages"][-1]
        assert len(conflict["citations"]) == 2 and "元" not in conflict["body"]
        assert {r["as_of"] for r in conflict["citations"]} == {"2026-10-01"}
        assert talk(c, sid, "深圳住两晚每晚480元，只报住宿")["status"] == "conflict"
        p = preview(c, sid)
        assert p["preview_ref"] is None and not p["draft"]["can_confirm"]
        assert all(r["cap_cny"] is None for r in p["draft"]["summary"]["nights"])
        assert p["draft"]["summary"]["pending_cny"] == "960.00"


def test_t02_t10_knowledge_panel_respects_text_date_and_city_without_filters(client):
    def search(query, **options):
        return client.post(API + "/knowledge/search", json={"query": query, **options})

    old = success(search("2026 年 9 月 30 日深圳住宿上限"))
    assert old["as_of"] == "2026-09-30"
    assert [hit["citation"]["clause_id"] for hit in old["hits"]] == ["TRAVEL-v2.0-12"]
    assert old["hits"][0]["citation"]["as_of"] == old["as_of"]
    selected = success(search("深圳住宿上限", as_of="2026-10-01"))
    assert selected["hits"][0]["citation"]["version"] == "v2.1"
    for query in ("东京住宿标准是多少？", "北京的酒店上限", "境外住宿标准", "深圳高管住宿标准"):
        result = success(search(query))
        assert result["outcome"] == "no_evidence" and result["hits"] == []
    for invalid in [
        search("2026年2月30日深圳住宿标准"),
        search("2026年9月30日深圳住宿上限", as_of="2026-10-01"),
        search("深圳住宿上限", city="上海"),
    ]:
        assert success(invalid, 422)["code"] == "VALIDATION_ERROR"


def test_t01_t02_policy_follow_up_uses_only_current_session_context(client):
    sid = start(client, "深圳住宿上限是多少？")
    assert talk(client, sid, "2026年9月30日呢？")["status"] == "completed"
    reply = session(client, sid)["messages"][-1]
    assert "450.00" in reply["body"] and "500.00" not in reply["body"]
    assert [c["clause_id"] for c in reply["citations"]] == ["TRAVEL-v2.0-12"]
    assert not session(client, sid)["state"]["draft_id"]
    other = start(client, "住宿上限是多少？")
    assert session(client, other)["state"]["missing"] == ["city"]
    assert talk(client, other, "东京")["status"] == "no_evidence"
    assert not session(client, other)["messages"][-1]["citations"]


@pytest.mark.parametrize(
    "question,clause",
    [
        ("高铁商务座能报吗？", "RAIL-v1.0-04"),
        ("我能坐一等座吗？", "RAIL-v1.0-04"),
        ("住宿跨版本怎么计算？", "FAQ-v1.0-01"),
        ("住宿报销要什么材料？", "CLAIM-v1.0-08"),
        ("超标怎么处理？", "FLOW-v1.0-03"),
    ],
)
def test_policy_category_synonyms_only_cite_retrieved_clauses(client, question, clause):
    sid = start(client, question)
    answer = session(client, sid)["messages"][-1]
    assert [c["clause_id"] for c in answer["citations"]] == [clause]
    assert session(client, sid)["state"]["intent"] == "policy_qa"


@pytest.mark.parametrize(
    "question, documents, phrases",
    [
        (
            "去上海出差，住宿标准和高铁席别的规定分别是什么？",
            ["TRAVEL", "RAIL"],
            ["550.00", "二等座"],
        ),
        (
            "到长沙出差，酒店住宿上限是多少？退房日也算一晚吗？",
            ["TRAVEL", "FAQ"],
            ["350.00", "退房日不计"],
        ),
        ("武汉的酒店每晚上限和需要的报销材料有哪些？", ["TRAVEL", "CLAIM"], ["380.00", "入住明细"]),
        (
            "深圳出差，高铁允许坐什么席别、酒店每晚上限多少、要准备哪些材料？",
            ["TRAVEL", "RAIL", "CLAIM"],
            ["500.00", "二等座", "交通需行程"],
        ),
        ("2026年9月30日深圳住宿标准和审批流程是什么？", ["TRAVEL", "FLOW"], ["450.00", "待审核"]),
        ("报销申请流程和需要的凭证是什么？", ["CLAIM", "FLOW"], ["入住明细", "本人明确确认"]),
        ("高铁能报什么席别，需要哪些凭证？", ["RAIL", "CLAIM"], ["二等座", "交通需行程"]),
        ("酒店住宿和高铁报销需要哪些材料？", ["CLAIM"], ["入住明细", "交通需行程"]),
        ("超标例外还需要哪些材料？", ["CLAIM"], ["负责人审批记录"]),
    ],
    ids=[
        "hotel-rail",
        "hotel-faq",
        "hotel-claim",
        "three",
        "old-flow",
        "claim-flow",
        "rail-claim",
        "only-claim",
        "exception",
    ],
)
def test_t01_t02_multiple_policy_topics(client, question, documents, phrases):
    sid = start(client)
    assert talk(client, sid, question)["status"] == "completed"
    message = session(client, sid)["messages"][-1]
    assert [ref["document_id"] for ref in message["citations"]] == documents
    assert all(term in message["body"] for term in phrases)
    result = success(client.post(API + "/knowledge/search", json={"query": question}))
    assert result["outcome"] == "matched"
    assert sorted(hit["citation"]["document_id"] for hit in result["hits"]) == sorted(documents)
    assert count(client, "drafts") == count(client, "tickets") == 0


def test_t10_t29_mixed_topics_obey_filters_and_preserve_draft(client):
    sid = start(client, EXAMPLE)
    original = preview(client, sid)
    question = "上海住宿标准和高铁席别的规定是什么？"
    assert talk(client, sid, question)["status"] == "completed"
    assert "550.00" in session(client, sid)["messages"][-1]["body"]
    assert preview(client, sid) == original
    path = API + "/knowledge/search"
    filtered = success(client.post(path, json={"query": question, "category": "rail"}))
    assert [h["citation"]["document_id"] for h in filtered["hits"]] == ["RAIL"]
    limited = success(client.post(path, json={"query": question, "limit": 1, "mode": "hybrid"}))
    assert (
        len(limited["hits"]) == 1
        and limited["actual_mode"] == "bm25"
        and limited["degraded_reason"]
    )
    assert talk(client, sid, "东京住宿标准和高铁席别如何规定？")["status"] == "no_evidence"
    assert not session(client, sid)["messages"][-1]["citations"]
    with client.app.state.db.write() as conn:
        conn.exec_driver_sql("UPDATE documents SET status='inactive' WHERE document_id='RAIL'")
    assert talk(client, sid, question)["status"] == "no_evidence"
    incomplete = session(client, sid)["messages"][-1]
    assert not incomplete["citations"] and "550" not in incomplete["body"]
    assert preview(client, sid) == original
    assert count(client, "draft_versions") == 1 and count(client, "tickets") == 0
