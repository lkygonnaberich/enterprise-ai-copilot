"""覆盖重新声明、申报范围、修订和缺项之间的交互，均使用独立数据库。"""

import pytest

from .flows import (
    API,
    CORRECT,
    EXAMPLE,
    FINISH,
    SEAT,
    amounts,
    confirm,
    count,
    patch,
    preview,
    session,
    start,
    success,
    talk,
)

HOTEL = (
    "2026年12月20日去深圳出差，当天入住，22日退房返回，住2晚每晚400元，"
    "只报住宿，事由是项目验收，普通票据齐全，没有交通费用。"
)


def test_t04_t05_original_two_turn_dialog_and_explicit_scope(client):
    sid = start(client, EXAMPLE, "高铁是二等座，票据齐了。酒店其实是每晚480元。", "帮我提交。")
    draft = preview(client, sid)["draft"]
    assert amounts(draft) == ("1820.00", "1820.00", "0.00", "0.00")
    assert {"start_date", "end_date", "purpose", "expense_scope"} <= set(draft["missing"])
    talk(client, sid, FINISH.replace("只报这两项，", ""))
    waiting = preview(client, sid)
    assert not waiting["preview_ref"] and waiting["draft"]["missing"] == ["expense_scope"]
    talk(client, sid, "只报住宿和高铁。")
    assert preview(client, sid)["draft"]["can_confirm"]
    assert count(client, "tickets") == 0


@pytest.mark.parametrize("channel", ["chat", "form"])
def test_t27_new_positive_charge_requires_declaration_after_no_rail(client, channel):
    sid = start(client, HOTEL)
    original = preview(client, sid)
    assert original["preview_ref"]
    if channel == "chat":
        talk(client, sid, "补充高铁往返860元，去回当天坐高铁，二等座，只报这两项。")
    else:
        success(
            patch(
                client,
                original,
                expense_scope="hotel_and_rail",
                train_seat="second",
                rail_dates=["2026-12-20", "2026-12-22"],
                train_round_trip_total_cny="860.00",
            )
        )
    changed = preview(client, sid)
    d = changed["draft"]
    assert amounts(d) == ("1660.00", "800.00", "0.00", "860.00")
    assert not changed["preview_ref"] and "receipt_status" in d["missing"]
    assert {"itinerary", "fare_proof"} <= set(d["materials"]["missing"])
    assert success(confirm(client, original), 409)["code"] == "VERSION_CONFLICT"
    talk(client, sid, "普通票据齐全。")
    ready = preview(client, sid)
    assert ready["preview_ref"] and amounts(ready["draft"])[1] == "1660.00"
    assert count(client, "tickets") == 0


@pytest.mark.parametrize(
    "notice",
    [
        "票据暂时没有齐",
        "我没有拿到入住明细",
        "普通凭证还不齐全",
        "票据未齐",
        "缺少高铁行程凭证",
    ],
)
def test_t17_t27_incomplete_receipts_revoke_prior_ready_draft(client, notice):
    sid = start(client, EXAMPLE, SEAT, CORRECT, FINISH)
    p = preview(client, sid)
    assert p["preview_ref"]
    talk(client, sid, notice)
    after = preview(client, sid)
    f = after["draft"]["fields"]
    assert f["city"] == "深圳" and f["receipt_status"] == "incomplete"
    assert not after["preview_ref"] and "receipt_status" in after["draft"]["missing"]
    assert amounts(after["draft"]) == ("1820.00", "960.00", "0.00", "860.00")
    assert success(confirm(client, p), 409)["code"] == "VERSION_CONFLICT"
    assert count(client, "tickets") == 0


def test_t09_t29_ambiguous_correction_remains_frozen_until_clarified(client):
    sid = start(client, HOTEL)
    prior = preview(client, sid)
    talk(client, sid, "刚才说错了。")
    assert "correction" in preview(client, sid)["draft"]["missing"]
    talk(client, sid, "帮我提交")
    assert not preview(client, sid)["preview_ref"]
    talk(client, sid, "酒店改为每晚 -2 元。")
    assert "hotel_rate_cny" in preview(client, sid)["draft"]["missing"]
    talk(client, sid, "酒店改为每晚 385.50 元。")
    current = preview(client, sid)
    assert current["preview_ref"] and current["draft"]["version"] > prior["draft"]["version"]
    assert amounts(current["draft"]) == ("771.00", "771.00", "0.00", "0.00")
    assert success(confirm(client, prior), 409)["code"] == "VERSION_CONFLICT"


def test_t06_t26_correct_list_preserves_cents_and_does_not_mix_prices(client):
    sid = start(client, "深圳两晚分别400元和600元，仅核住宿。")
    talk(client, sid, "分别改为 400.01，600.02 元")
    p = preview(client, sid)
    assert amounts(p["draft"]) == ("1000.03", "900.01", "100.02", "0.00")
    invalid = patch(client, p, hotel_rate_cny="480.00", hotel_total_cny="960.00")
    assert invalid.status_code == 422
    assert preview(client, sid) == p
    talk(client, sid, "改为每晚 480 元")
    f = preview(client, sid)["draft"]["fields"]
    assert f["hotel_rate_cny"] == "480.00" and "hotel_rates_cny" not in f


def test_t29_unknown_destination_does_not_use_previous_city(client):
    sid = start(client, HOTEL)
    assert talk(client, sid, "目的地改为成都。")["status"] == "no_evidence"
    p = preview(client, sid)
    assert p["draft"]["fields"]["city"] == "成都" and not p["preview_ref"]
    assert not p["draft"]["citations"]
    assert amounts(p["draft"]) == ("800.00", "0.00", "0.00", "800.00")
    assert talk(client, sid, "目的地改为武汉。")["status"] == "completed"
    assert preview(client, sid)["draft"]["fields"]["city"] == "武汉"
    assert session(client, sid)["state"]["pending_action"] == "preview"
    assert success(client.get(API + "/tickets"))["items"] == []


def test_t06_t17_form_cannot_implicitly_erase_a_previous_rate(client):
    sid = start(client, "深圳两晚分别400元和600元，只报住宿。")
    p = preview(client, sid)
    invalid = patch(client, p, hotel_rate_cny="480.00")
    assert success(invalid, 422)["code"] == "VALIDATION_ERROR"
    assert preview(client, sid) == p
    changed = success(patch(client, p, hotel_rates_cny=None, hotel_rate_cny="480.00"))
    assert amounts(changed) == ("960.00", "960.00", "0.00", "0.00")


def test_t26_cannot_confirm_an_unseen_allocation(client):
    sid = start(
        client,
        "深圳2026年9月30日出发当天入住，10月2日退房返回，住宿合计1000.01元，"
        "只报住宿，项目验收，普通票据齐了。",
    )
    p = preview(client, sid)
    assert not p["preview_ref"]
    first = success(patch(client, p, average_confirmed=True, allocation_confirmed=True))
    assert first["missing"] == ["allocation_confirmed"] and not first["can_confirm"]
    assert success(patch(client, preview(client, sid), allocation_confirmed=True))["can_confirm"]
    changed = success(patch(client, preview(client, sid), hotel_total_cny="999.99"))
    assert changed["missing"] == ["allocation_confirmed"]
    assert [n["paid_cny"] for n in changed["summary"]["nights"]] == ["500.00", "499.99"]
    assert not changed["can_confirm"]


def test_t17_t29_unchanged_values_do_not_clear_ambiguous_correction(client):
    sid = start(client, HOTEL, "刚才说错了。")
    assert not preview(client, sid)["preview_ref"]
    talk(client, sid, "深圳")
    p = preview(client, sid)
    assert not p["preview_ref"] and "correction" in p["draft"]["missing"]
    assert not success(patch(client, p, city="深圳"))["can_confirm"]
    assert success(patch(client, preview(client, sid), hotel_rate_cny="395.00"))["can_confirm"]


def test_t21_asking_for_submission_only_reopens_preview(client):
    sid = start(client, HOTEL)
    p = preview(client, sid)
    talk(client, sid, "帮我提交")
    assert preview(client, sid) == p
    assert count(client, "tickets") == 0 and count(client, "draft_versions") == 1


@pytest.mark.parametrize(
    "statement", ["普通票据齐了吗？", "如果票据齐全呢？", "假设发票和明细齐了"]
)
def test_t27_hypothetical_receipts_are_not_a_declaration(client, statement):
    sid = start(client, HOTEL.replace("普通票据齐全，", ""))
    assert not preview(client, sid)["preview_ref"]
    talk(client, sid, statement)
    p = preview(client, sid)
    assert not p["preview_ref"] and "receipt_status" in p["draft"]["missing"]


def test_t17_t28_explicit_request_types_match_contract(client):
    sid = start(client, HOTEL)
    s = session(client, sid)
    p = preview(client, sid)
    did = p["draft"]["draft_id"]
    for value in [1, "true", False, None]:
        assert (
            client.patch(
                API + "/drafts/" + did, json={"version": 1, "recalculate": value}
            ).status_code
            == 422
        )
    assert preview(client, sid) == p
    run_id = s["messages"][-1]["run_id"]
    for key in ("issue_type", "comment"):
        result = client.post(
            API + "/feedback", json={"run_id": run_id, "helpful": False, key: None}
        )
        assert result.status_code == 422
    for key in ("city", "category", "as_of"):
        result = client.post(API + "/knowledge/search", json={"query": "深圳", key: None})
        assert result.status_code == 422
    assert count(client, "feedback") == 0


@pytest.mark.parametrize(
    "possibility",
    [
        "如果把房价改为每晚480元呢？",
        "假设高铁是二等座，票据齐了呢？",
        "如果有负责人审批记录，这笔可以报吗？",
        "能否改为三晚？",
    ],
)
def test_t29_hypothesis_is_not_a_confirmed_revision(client, possibility):
    sid = start(client, EXAMPLE)
    initial = preview(client, sid)
    assert talk(client, sid, possibility)["status"] == "needs_info"
    assert "未写入草稿" in session(client, sid)["messages"][-1]["body"]
    assert preview(client, sid) == initial
    assert count(client, "draft_versions") == 1
    assert count(client, "tickets") == 0
    talk(client, sid, CORRECT)
    assert amounts(preview(client, sid)["draft"]) == ("1820.00", "960.00", "0.00", "860.00")
