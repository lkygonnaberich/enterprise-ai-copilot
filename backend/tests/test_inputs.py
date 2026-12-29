"""用任务书的原句及常见变体核对规则抽取的边界。"""

import pytest

from .flows import EXAMPLE, amounts, count, preview, session, start, talk


def test_t02_original_consultation_and_multiple_dates(client):
    sid = start(client, "2026年9月30日在深圳住一晚，上限多少？")
    msg = session(client, sid)["messages"][-1]
    assert "450.00" in msg["body"] and "500.00" not in msg["body"]
    assert [c["clause_id"] for c in msg["citations"]] == ["TRAVEL-v2.0-12"]
    assert talk(client, sid, "9月30日和10月1日深圳住宿标准？")["status"] == "needs_info"
    assert not session(client, sid)["messages"][-1]["citations"]


def test_t04_expense_mentioning_origin_is_not_an_advance_budget(client):
    sid = start(
        client, "2026年12月20日从长沙到深圳出差3天，住2晚每晚650元，高铁往返860元，能报多少？"
    )
    d = preview(client, sid)["draft"]
    assert d["kind"] == "expense_review" and d["fields"]["origin"] == "长沙"
    assert d["fields"]["city"] == "深圳" and d["missing"][0] == "train_seat"
    assert amounts(d) == ("2160.00", "1000.00", "300.00", "860.00")


def test_t07_t27_two_fares_without_total_require_an_explicit_aggregate(client):
    sid = start(client, "深圳每晚400元住两晚，去程高铁380元，返程高铁420元，预审报销。")
    d = preview(client, sid)["draft"]
    assert "train_round_trip_total_cny" in d["missing"]
    assert d["summary"]["rail_cny"] is None
    assert d["summary"]["known_cny"] == "800.00"
    talk(client, sid, "高铁往返共800元。")
    assert preview(client, sid)["draft"]["summary"]["known_cny"] == "1600.00"


def test_t09_t25_correction_does_not_change_location_or_lose_prior_amount(client):
    sid = start(client, EXAMPLE, "我的房价改为-30元。")
    d = preview(client, sid)["draft"]
    assert "hotel_rate_cny" in d["missing"]
    assert d["fields"]["city"] == "深圳"
    assert d["fields"]["hotel_rate_cny"] == "650.00"
    talk(client, sid, "每晚修改为480元。")
    assert amounts(preview(client, sid)["draft"]) == ("1820.00", "960.00", "0.00", "860.00")


def test_t10_never_use_first_city_for_a_multi_city_question(client):
    sid = start(client)
    assert talk(client, sid, "上海和深圳的住宿上限分别是多少？")["status"] == "needs_info"
    assert not session(client, sid)["messages"][-1]["citations"]
    assert talk(client, sid, "深圳")["status"] == "completed"
    assert "500.00" in session(client, sid)["messages"][-1]["body"]
    assert count(client, "drafts") == 0


@pytest.mark.parametrize("origin", ["长沙", "从长沙出发。", "出发地是长沙。"])
def test_t11_origin_reply_keeps_destination(client, origin):
    sid = start(client, "准备出差申请，下周一去上海出差3天，项目验收，预算2000元。")
    assert preview(client, sid)["draft"]["missing"] == ["origin"]
    talk(client, sid, origin)
    d = preview(client, sid)["draft"]
    assert d["fields"]["city"] == "上海" and d["fields"]["origin"] == "长沙"
    assert d["can_confirm"]


def test_t29_multi_city_expense_needs_one_destination(client):
    sid = start(client, "深圳和上海住宿共2晚，每晚500元，只报住宿。")
    p = preview(client, sid)
    assert not p["preview_ref"] and "city" in p["draft"]["missing"]
    assert "city" not in p["draft"]["fields"]
    assert amounts(p["draft"]) == ("1000.00", "0.00", "0.00", "1000.00")
    talk(client, sid, "目的地是深圳。")
    assert amounts(preview(client, sid)["draft"]) == ("1000.00", "1000.00", "0.00", "0.00")


@pytest.mark.parametrize(
    "note", ["酒店按均价结算吗？", "如果住宿按均价结算会怎样？", "住宿不同意平摊。"]
)
def test_t07_t26_only_accept_explicit_average_confirmation(client, note):
    sid = start(client, "深圳住宿两晚共1000.01元，只报住宿。", note)
    d = preview(client, sid)["draft"]
    assert not d["fields"].get("average_confirmed")
    assert not d["summary"]["nights"] and "hotel_rates_cny" in d["missing"]
    talk(client, sid, "酒店明确按均价结算。")
    assert [n["paid_cny"] for n in preview(client, sid)["draft"]["summary"]["nights"]] == [
        "500.01",
        "500.00",
    ]


def test_t29_ask_for_rules_with_an_active_expense_draft(client):
    """制度咨询优先于按“动车、票据、住宿”等名词续填，填表的陈述仍能正常接续。"""
    sid = start(client, EXAMPLE)
    prior = preview(client, sid)
    for query, ids in [
        ("动车可以选一等座吗？", ["RAIL-v1.0-04"]),
        ("坐火车没写席别需要追问吗？", ["RAIL-v1.0-04"]),
        ("动车来回总价会算几次？", ["RAIL-v1.0-04"]),
        ("跨期住宿只有合计，按什么方式拆分？", ["FAQ-v1.0-01"]),
        ("高铁二等座有什么限制，还得准备哪些交通凭证？", ["RAIL-v1.0-04", "CLAIM-v1.0-08"]),
    ]:
        assert talk(client, sid, query)["status"] == "completed", query
        msg = session(client, sid)["messages"][-1]
        assert [ref["clause_id"] for ref in msg["citations"]] == ids
        assert preview(client, sid) == prior
    talk(client, sid, "高铁是二等座，普通票据齐了。")
    current = preview(client, sid)["draft"]
    assert current["version"] == prior["draft"]["version"] + 1
    assert amounts(current) == ("2160.00", "1860.00", "300.00", "0.00")


@pytest.mark.parametrize("query", ["如果是二等座呢？", "一等座还是二等座？", "是不是商务座？"])
def test_t29_seat_question_never_declares_the_actual_seat(client, query):
    sid = start(client, EXAMPLE)
    prior = preview(client, sid)
    talk(client, sid, query)
    assert preview(client, sid) == prior
    assert count(client, "tickets") == 0
