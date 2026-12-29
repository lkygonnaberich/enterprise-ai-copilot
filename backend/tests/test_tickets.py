"""真实 SQLite 文件与独立连接，核实确认、快照和事务回滚。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import event

from .flows import (
    API,
    BUDGET,
    CORRECT,
    EXAMPLE,
    FINISH,
    KEY,
    SEAT,
    TRIP,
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


def test_t21_confirm_only_after_preview(client):
    sid = start(client, EXAMPLE, CORRECT, SEAT, FINISH)
    assert count(client, "tickets") == 0
    p = preview(client, sid)
    d = p["draft"]
    assert p["preview_ref"] and d["can_confirm"] and d["route"] == "standard"
    assert d["fields"]["rail_dates"] == ["2026-12-20", "2026-12-22"]
    assert not d["summary"]["estimated"] and amounts(d) == ("1820.00", "1820.00", "0.00", "0.00")
    assert count(client, "tickets") == 0
    for invalid in (False, 0, 1, "true", None):
        assert confirm(client, p, confirmed=invalid).status_code == 422
    assert confirm(client, p, key="short").status_code == 422
    assert confirm(client, p, preview_ref="wrong").json()["code"] == "PREVIEW_STALE"
    assert count(client, "tickets") == 0
    ticket = success(confirm(client, p), 201)
    assert ticket["status"] == "pending_review" and ticket["snapshot"]["simulation"] is True
    for k in ("fields", "kind", "materials", "summary", "citations"):
        assert ticket["snapshot"][k] == d[k]
    assert ticket["draft_version"] == d["version"]
    assert success(client.get(API + "/tickets/" + ticket["ticket_id"])) == ticket
    assert success(client.get(API + "/tickets"))["items"] == [ticket]
    assert session(client, sid)["state"]["draft_id"] is None
    assert patch(client, p, hotel_rate_cny="123.00").json()["code"] == "DRAFT_CLOSED"
    talk(client, sid, "查询我的工单")
    assert ticket["ticket_id"] in session(client, sid)["messages"][-1]["body"]
    assert count(client, "tickets") == 1


def test_t22_exception_only_goes_to_manual_queue(client):
    sid = start(
        client,
        "深圳2026年12月20日入住，22日退房，住2晚每晚650元，只报住宿，事由是项目验收，普通票据齐全，缺负责人审批记录。",
    )
    p = preview(client, sid)
    d = p["draft"]
    assert amounts(d) == ("1300.00", "1000.00", "300.00", "0.00")
    assert {"start_date", "end_date"} <= set(d["missing"]) and not p["preview_ref"]
    talk(client, sid, "行程与住宿日期相同。")
    p = preview(client, sid)
    d = p["draft"]
    assert p["preview_ref"] and d["route"] == "exception" and not d["missing"]
    assert set(d["materials"]["missing"]) == {"explanation", "manager_approval"}
    assert success(confirm(client, p), 201)["status"] == "pending_manual_review"
    assert count(client, "tickets") == 1


def test_t13_simultaneous_confirm_two_connections(client):
    sid = start(client, TRIP, BUDGET)
    p = preview(client, sid)
    gate = Barrier(2, timeout=8)
    drivers = set()
    engine = client.app.state.db.engine

    def synchronize(conn, cursor, statement, parameters, context, executemany):
        if statement == "BEGIN IMMEDIATE":
            drivers.add(id(conn.connection.driver_connection))
            gate.wait()

    event.listen(engine, "before_cursor_execute", synchronize)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            answers = list(pool.map(lambda key: confirm(client, p, key), [KEY, KEY + "-alternate"]))
    finally:
        event.remove(engine, "before_cursor_execute", synchronize)
    assert len(drivers) == 2
    assert sorted(r.status_code for r in answers) == [200, 201]
    replay = success(confirm(client, p, KEY))
    assert all(r.json() == replay for r in answers)
    assert count(client, "tickets") == 1 and count(client, "confirmation_keys") == 2


@pytest.mark.parametrize("mode", ["chat", "form"])
def test_t17_cached_preview_cannot_submit_after_edit(client, mode):
    sid = start(client, EXAMPLE, SEAT, FINISH)
    p = preview(client, sid)
    assert p["preview_ref"]
    if mode == "chat":
        talk(client, sid, CORRECT)
    else:
        saved = success(patch(client, p, hotel_rate_cny="480.00"))
        assert saved["summary"]["known_cny"] == "1820.00"
        assert session(client, sid)["state"]["changes"][-1]["source"] == "form"
    updated = preview(client, sid)
    assert updated["preview_ref"] != p["preview_ref"]
    assert updated["draft"]["version"] == p["draft"]["version"] + 1
    assert success(confirm(client, p), 409)["code"] == "VERSION_CONFLICT"
    assert success(patch(client, p, hotel_rate_cny="450.00"), 409)["code"] == "VERSION_CONFLICT"
    assert count(client, "tickets") == 0 and count(client, "confirmation_keys") == 0


def test_t28_lost_response_payload_reuse_and_rollback(client, caplog):
    sid = start(client, TRIP, BUDGET)
    p = preview(client, sid)
    db = client.app.state.db
    with db.write() as conn:
        conn.exec_driver_sql("""CREATE TRIGGER fail_after_ticket BEFORE INSERT ON confirmation_keys
            BEGIN SELECT RAISE(ABORT,'sensitive-detail-should-never-leak'); END""")
    failure = confirm(client, p)
    assert failure.status_code == 500 and failure.json()["code"] == "INTERNAL_ERROR"
    assert "sensitive-detail" not in caplog.text + failure.text
    assert KEY not in caplog.text and p["preview_ref"] not in caplog.text
    assert count(client, "tickets") == count(client, "confirmation_keys") == 0
    assert preview(client, sid) == p
    with db.write() as conn:
        conn.exec_driver_sql("DROP TRIGGER fail_after_ticket")
    assert confirm(client, p).status_code == 201
    # 模拟客户端收到成功前断开，使用原键和不同键都只能拿到原单。
    replay = success(confirm(client, p))
    assert success(confirm(client, p, KEY + "-new")) == replay
    response = confirm(client, p, version=99)
    assert success(response, 409)["code"] == "IDEMPOTENCY_CONFLICT"
    assert count(client, "tickets") == 1 and count(client, "confirmation_keys") == 2


def test_t30_trip_submit_cancel_and_policy_drift(client):
    first = start(client, TRIP, "预算2200元")
    p = preview(client, first)
    assert p["draft"]["fields"]["budget"] == {"min_cny": "2200.00", "max_cny": "2200.00"}
    assert success(confirm(client, p), 201)["status"] == "pending_review"
    second = start(client, TRIP, BUDGET)
    p = preview(client, second)
    path = API + "/drafts/" + p["draft"]["draft_id"] + "/cancel"
    for _ in range(2):
        assert (
            success(client.post(path, json={"version": p["draft"]["version"]}))["status"]
            == "cancelled"
        )
    assert success(confirm(client, p, KEY + "-cancel"), 409)["code"] == "DRAFT_CLOSED"
    third = start(client, EXAMPLE, SEAT, FINISH)
    p = preview(client, third)
    did = p["draft"]["draft_id"]
    db = client.app.state.db
    with db.write() as conn:
        conn.exec_driver_sql(
            "UPDATE documents SET status='inactive' WHERE document_id='TRAVEL' AND version='v2.1'"
        )
    assert success(confirm(client, p, KEY + "-stale"), 409)["code"] == "POLICY_CHANGED"
    refreshed = success(
        client.patch(
            API + "/drafts/" + did, json={"version": p["draft"]["version"], "recalculate": True}
        )
    )
    assert not refreshed["can_confirm"] and "policy" in refreshed["missing"]
    assert count(client, "tickets") == count(client, "confirmation_keys") == 1
