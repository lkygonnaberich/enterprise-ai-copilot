"""BR02、BR04 要求分别核实行程、入住和乘车日期。"""

import pytest

from .flows import EXAMPLE, amounts, confirm, count, preview, session, start, success, talk
from .test_revisions import HOTEL


def test_t27_same_day_checkin_does_not_invent_train_dates(client):
    d = preview(client, start(client, HOTEL))["draft"]
    assert d["can_confirm"]
    assert "rail_dates" not in d["fields"]
    assert d["fields"]["train_round_trip_total_cny"] == "0.00"


def test_t03_t22_stay_alone_does_not_certify_whole_trip(client):
    sid = start(
        client,
        "2026年9月30日入住深圳，10月2日退房，每晚480元，事由是项目验收，只报住宿，普通票据齐全。",
    )
    p = preview(client, sid)
    assert amounts(p["draft"]) == ("960.00", "930.00", "30.00", "0.00")
    assert not p["preview_ref"]
    assert set(p["draft"]["missing"]) == {"start_date", "end_date"}
    talk(client, sid, "行程与住宿日期相同。")
    assert preview(client, sid)["preview_ref"]


def test_t21_separate_dates_in_one_message(client):
    sid = start(
        client,
        "2026年12月18日出发去深圳，19日入住，21日退房，23日返回。"
        "乘车日期是12月18日和22日，住2晚每晚480元，高铁往返860元，二等座，"
        "事由是项目验收，普通票据齐全，只报这两项。",
    )
    d = preview(client, sid)["draft"]
    f = d["fields"]
    assert (f["start_date"], f["end_date"]) == ("2026-12-18", "2026-12-23")
    assert (f["check_in"], f["check_out"]) == ("2026-12-19", "2026-12-21")
    assert f["rail_dates"] == ["2026-12-18", "2026-12-22"]
    assert d["can_confirm"] and amounts(d) == ("1820.00", "1820.00", "0.00", "0.00")
    assert count(client, "tickets") == 0


def test_t21_t27_rail_total_is_not_a_confirmation_of_dates(client):
    sid = start(
        client,
        EXAMPLE,
        "行程是2026年12月20日至22日，事由是项目验收，高铁往返860元，二等座，"
        "普通票据齐了，只报住宿和高铁。",
    )
    p = preview(client, sid)
    assert not p["preview_ref"]
    assert set(p["draft"]["missing"]) == {"check_in", "check_out", "rail_dates"}
    talk(client, sid, "入住和退房同起止日，乘车日期同行程。")
    f = preview(client, sid)["draft"]["fields"]
    assert f["rail_dates"] == [f["check_in"], f["check_out"]]
    assert preview(client, sid)["preview_ref"]


@pytest.mark.parametrize(
    "note", ["乘车日期是2026年12月19日和21日。", "高铁去程12月19日，返程12月21日。"]
)
def test_t17_rail_correction_only_changes_rail_dates(client, note):
    sid = start(
        client,
        "深圳2026年12月18日出发，12月22日返回，19日入住，21日退房，"
        "事由是项目验收，每晚480元，高铁往返860元，二等座，去回当天坐高铁，只报这两项，普通票据齐了。",
    )
    before = preview(client, sid)["draft"]
    assert before["can_confirm"]
    talk(client, sid, note)
    after = preview(client, sid)["draft"]
    assert after["fields"] == {**before["fields"], "rail_dates": ["2026-12-19", "2026-12-21"]}
    assert after["can_confirm"] and after["version"] > before["version"]


def test_t09_no_automatic_edit_from_invalid_date(client):
    sid = start(client, HOTEL)
    before = preview(client, sid)["draft"]
    talk(client, sid, "酒店入住日期改为2026年2月30日。")
    p = preview(client, sid)
    assert "travel_dates" in p["draft"]["missing"] and not p["preview_ref"]
    assert p["draft"]["fields"] == before["fields"]
    assert count(client, "tickets") == 0


@pytest.mark.parametrize(
    "note", ["行程与住宿日期不同。", "行程与住宿日期相同吗？", "行程和住宿日期。"]
)
def test_t03_t21_only_an_explicit_statement_can_copy_stay_dates(client, note):
    sid = start(
        client,
        "2026年9月30日入住深圳，10月2日退房，每晚480元，事由是项目验收，只报住宿，普通票据齐全。",
        note,
    )
    p = preview(client, sid)
    assert not p["preview_ref"]
    assert {"start_date", "end_date"} <= set(p["draft"]["missing"])
    assert "start_date" not in p["draft"]["fields"]
    talk(client, sid, "行程与住宿日期相同。")
    assert preview(client, sid)["preview_ref"]


def test_t09_t29_denied_check_in_freezes_previous_version(client):
    sid = start(client, HOTEL)
    before = preview(client, sid)
    talk(client, sid, "酒店不是当天入住。")
    p = preview(client, sid)
    assert not p["preview_ref"] and "travel_dates" in p["draft"]["missing"]
    assert success(confirm(client, before), 409)["code"] == "VERSION_CONFLICT"
    talk(client, sid, "确认12月20日入住。")
    assert preview(client, sid)["preview_ref"]


def test_t27_no_rail_keeps_estimated_dates_empty_for_rail(client):
    sid = start(client, "深圳住两晚，每晚450元，没有交通费用。")
    estimates = session(client, sid)["state"]["estimated_fields"]
    assert estimates["check_in"] == "2026-12-27" and "rail_dates" not in estimates
