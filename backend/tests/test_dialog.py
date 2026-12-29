import pytest

from .flows import (
    API,
    BUDGET,
    CORRECT,
    EXAMPLE,
    FINISH,
    SEAT,
    TRIP,
    amounts,
    count,
    patch,
    preview,
    session,
    start,
    success,
    talk,
)


def test_t04_t25_t05_incremental_correction(client):
    sid = start(client, EXAMPLE)
    a = preview(client, sid)
    d = a["draft"]
    assert amounts(d) == ("2160.00", "1000.00", "300.00", "860.00")
    assert d["summary"]["conditional_cny"] == "1860.00" and d["summary"]["estimated"]
    assert d["summary"]["condition"] and d["missing"][0] == "train_seat"
    assert "席别" in session(client, sid)["messages"][-1]["body"]
    assert a["preview_ref"] is None
    talk(client, sid, CORRECT)
    b = preview(client, sid)["draft"]
    assert amounts(b) == ("1820.00", "960.00", "0.00", "860.00")
    assert b["draft_id"] == d["draft_id"] and b["version"] == d["version"] + 1
    assert b["fields"] == {**d["fields"], "hotel_rate_cny": "480.00"}
    assert b["missing"][0] == "train_seat"
    history = session(client, sid)
    change = history["state"]["changes"][-1]
    assert change == dict(
        field="hotel_rate_cny",
        before="650.00",
        after="480.00",
        source="message",
        source_message_id=history["messages"][-2]["message_id"],
    )
    assert history["messages"][1]["summary"] == d["summary"]
    talk(client, sid, SEAT)
    final = preview(client, sid)["draft"]
    assert amounts(final) == ("1820.00", "1820.00", "0.00", "0.00")
    assert final["materials"]["unverified"] == final["materials"]["declared"]
    assert len(final["materials"]["unverified"]) == 4
    assert "未验真" in session(client, sid)["messages"][-1]["body"]
    assert not final["can_confirm"] and "rail_dates" in final["missing"]


def test_t05_other_order(client):
    sid = start(client, EXAMPLE, SEAT, "房价改为480元。")
    d = preview(client, sid)["draft"]
    assert amounts(d) == ("1820.00", "1820.00", "0.00", "0.00")
    assert d["fields"]["train_round_trip_total_cny"] == "860.00"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("深圳住两晚，分别400元和600元，仅核住宿", ("1000.00", "900.00", "100.00", "0.00")),
        ("深圳住宿两晚共1000元，只报住宿", ("1000.00", "0.00", "0.00", "1000.00")),
        ("深圳每晚500元住2晚，只核住宿", ("1000.00", "1000.00", "0.00", "0.00")),
        ("武汉出差4天住3晚，每晚499.50元，只报酒店", ("1498.50", "1140.00", "358.50", "0.00")),
    ],
    ids=["T06", "T07", "T08", "T26"],
)
def test_nightly_prices(client, text, expected):
    sid = start(client, text)
    d = preview(client, sid)["draft"]
    assert amounts(d) == expected
    if "共1000" in text:
        assert not d["summary"]["nights"] and d["missing"][0] == "hotel_rates_cny"
        assert "各晚" in session(client, sid)["messages"][-1]["body"]
        talk(client, sid, "两晚分别400元和600元")
        assert amounts(preview(client, sid)["draft"]) == ("1000.00", "900.00", "100.00", "0.00")
    if expected[2] == "0.00":
        assert "manager_approval" not in d["materials"]["required"]


@pytest.mark.parametrize(
    "msg,key",
    [
        ("深圳出差0晚每晚500元", "hotel_nights"),
        ("深圳住两晚每晚-1元", "hotel_rate_cny"),
        ("深圳住两晚每晚499.509元", "hotel_rate_cny"),
        ("深圳2026年2月30日入住两晚每晚100元", "travel_dates"),
        ("深圳12月23日入住，12月21日退房，每晚400元", "travel_dates"),
    ],
)
def test_t09_invalid_inputs_do_not_become_ready(client, msg, key):
    sid = start(client, msg)
    p = preview(client, sid)
    assert p["preview_ref"] is None and key in p["draft"]["missing"]
    for changes in [
        {"hotel_rate_cny": "-0.01"},
        {"hotel_nights": 0, "hotel_rate_cny": "400.00"},
        {"hotel_rate_cny": "0.001"},
        {"hotel_nights": True},
        {"check_in": "2026-12-99"},
    ]:
        bad = patch(client, p, **changes)
        assert bad.status_code == 422 and bad.json()["fields"]
    assert count(client, "tickets") == 0 and count(client, "draft_versions") == 1


def test_t11_application_budget_and_dates(client):
    sid = start(client, TRIP)
    p = preview(client, sid)
    d = p["draft"]
    assert d["kind"] == "trip_application" and d["summary"] is None
    assert d["fields"] == dict(
        city="上海",
        origin="长沙",
        purpose="项目验收",
        travel_days=3,
        start_date="2026-12-28",
        end_date="2026-12-30",
    )
    assert d["missing"] == ["budget"] and p["preview_ref"] is None
    assert "预算" in session(client, sid)["messages"][-1]["body"]
    assert patch(client, p, budget={"min_cny": "10.00", "max_cny": "2.00"}).status_code == 422
    talk(client, sid, BUDGET)
    p = preview(client, sid)
    assert p["preview_ref"] and p["draft"]["fields"]["budget"] == dict(
        min_cny="1800.00", max_cny="2300.00"
    )
    assert count(client, "tickets") == 0


def test_t14_sessions_are_independent(client):
    changsha = start(client, "我在长沙住3晚每晚400元，只报住宿")
    shenzhen = start(client, EXAMPLE)
    saved = session(client, changsha)
    original = preview(client, changsha)
    assert amounts(original["draft"]) == ("1200.00", "1050.00", "150.00", "0.00")
    talk(client, shenzhen, CORRECT)
    assert session(client, changsha) == saved and preview(client, changsha) == original
    assert amounts(preview(client, shenzhen)["draft"])[0] == "1820.00"


def test_t26_average_exact_cents_and_cross_policy_confirmation(client):
    sid = start(
        client,
        "深圳 2026年9月30日入住，10月2日退房，住宿合计1000.01元，按均价结算，只报住宿，项目验收，普通票据齐了。",
    )
    p = preview(client, sid)
    d = p["draft"]
    assert [r["paid_cny"] for r in d["summary"]["nights"]] == ["500.01", "500.00"]
    assert amounts(d) == ("1000.01", "950.00", "50.01", "0.00")
    assert {"start_date", "end_date"} <= set(d["missing"]) and not p["preview_ref"]
    talk(client, sid, "行程与住宿日期相同。")
    p = preview(client, sid)
    d = p["draft"]
    assert d["missing"] == ["allocation_confirmed"] and not p["preview_ref"]
    ready = success(patch(client, p, allocation_confirmed=True))
    assert ready["can_confirm"] and ready["route"] == "exception"
    updated = success(
        patch(client, preview(client, sid), hotel_total_cny="999.99", average_confirmed=True)
    )
    assert "allocation_confirmed" in updated["missing"] and not updated["can_confirm"]


def test_t27_unknown_zero_materials_and_nonstandard_seat(client):
    sid = start(client, "深圳2晚每晚400元")
    original = preview(client, sid)["draft"]
    assert (
        original["summary"]["rail_cny"] is None and "rail" in original["summary"]["unknown_items"]
    )
    assert "expense_scope" in original["missing"]
    talk(client, sid, "没有交通费用，普通票据齐全。")
    d = preview(client, sid)["draft"]
    assert d["fields"]["train_round_trip_total_cny"] == "0.00"
    assert d["summary"]["rail_cny"] == "0.00" and d["summary"]["rail_status"] == "none"
    assert "rail" not in d["summary"]["unknown_items"]
    other = start(client, EXAMPLE, "高铁是商务座，普通票据齐全。")
    d = preview(client, other)["draft"]
    assert d["summary"]["rail_status"] == "manual" and not d["summary"]["conditional_cny"]
    assert "seat_manual" in d["missing"] and not d["can_confirm"]
    talk(client, other, "改为二等座，缺发票。")
    talk(client, other, FINISH)
    d = preview(client, other)["draft"]
    assert d["fields"]["receipt_status"] == "incomplete" and d["materials"]["missing"]
    assert "receipt_status" in d["missing"] and not d["can_confirm"]


def test_t29_revert_clarify_and_reset(client):
    sid = start(client, "武汉住三晚，每晚499.50元，只核住宿", "改为两晚")
    p = preview(client, sid)
    assert p["draft"]["fields"]["hotel_nights"] == 2
    assert amounts(p["draft"])[0] == "999.00"
    talk(client, sid, "按之前的算")
    p2 = preview(client, sid)
    assert p2["draft"]["version"] == 3 and p2["draft"]["fields"]["hotel_nights"] == 3
    talk(client, sid, "刚才说错了")
    p3 = preview(client, sid)
    assert "correction" in p3["draft"]["missing"] and p3["draft"]["fields"] == p2["draft"]["fields"]
    assert talk(client, sid, "请写一首关于天气的诗")["status"] == "out_of_scope"
    assert preview(client, sid) == p3
    talk(client, sid, "深圳住宿上限？")
    assert preview(client, sid) == p3
    talk(client, sid, TRIP, new_task=True)
    current = preview(client, sid)["draft"]
    assert current["task_id"] != p["draft"]["task_id"] and "hotel_rate_cny" not in current["fields"]
    assert current["missing"] == ["budget"]
    old = success(client.get(API + "/drafts/" + p["draft"]["draft_id"]))
    assert old["draft"]["status"] == "cancelled" and old["preview_ref"] is None
