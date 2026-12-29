"""旧会话、待补草稿和已确认工单应在升级与跨日后继续可用。"""

from dataclasses import replace
from datetime import datetime
from shutil import copytree

import pytest

from backend.app.core import encode
from backend.app.models import Database, database
from backend.app.rag.catalog import seed

from .conftest import connect, log_in
from .flows import (
    API,
    BUDGET,
    CORRECT,
    EXAMPLE,
    FINISH,
    SEAT,
    TRIP,
    amounts,
    confirm,
    count,
    preview,
    session,
    start,
    success,
    talk,
)


def test_existing_p0_session_can_resume_after_knowledge_migration(config):
    db = Database(config.database_url)
    sid, rid = "old_session", "old_turn"
    when = "2026-12-26T10:00:00.000000Z"
    state = {"last_run_id": rid, "intent": "policy_qa", "confirmed_fields": {"city": "深圳"}}
    try:
        db.migrate("0001_local_workflow")
        assert "evaluations" not in db.tables
        seed(db, config.knowledge)
        with db.write() as conn:
            conn.execute(
                db.tables["sessions"]
                .insert()
                .values(
                    id=sid,
                    owner_id="emp_demo",
                    title="旧版模拟会话",
                    state_json=encode(state),
                    revision=1,
                    updated_at=when,
                )
            )
            conn.execute(
                db.tables["runs"]
                .insert()
                .values(
                    id=rid,
                    session_id=sid,
                    client_request_id="old_request",
                    request_hash="old",
                    mode="demo",
                    status="completed",
                    started_at=when,
                    ended_at=when,
                )
            )
            conn.execute(
                db.tables["messages"]
                .insert()
                .values(
                    id="old_reply",
                    run_id=rid,
                    role="assistant",
                    body="此前查询的城市为深圳。",
                    created_at=when,
                )
            )
    finally:
        db.close()

    with connect(config) as c:
        c.headers.update(log_in(c))
        prior = session(c, sid)
        assert prior["session"]["revision"] == 1
        assert prior["state"]["confirmed_fields"]["city"] == "深圳"
        assert prior["messages"][0]["actual_mode"] == "demo"
        assert (
            c.get(f"{API}/sessions/{sid}", headers=log_in(c, "knowledge_admin")).status_code == 404
        )
        talk(c, sid, "住宿上限是多少？")
        after = session(c, sid)
        assert after["messages"][0] == prior["messages"][0]
        assert "500" in after["messages"][-1]["body"]
        assert success(c.get(f"{API}/runs/{rid}"))["actual_mode"] == "demo"
        assert count(c, "tickets") == 0
        with c.app.state.db.read() as conn:
            assert (
                conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
                == "0004_sandbox"
            )
            assert conn.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
            assert not conn.exec_driver_sql("PRAGMA foreign_key_check").all()


def test_t20_upgrade_from_directory_with_unicode_spaces_and_percent(tmp_path, monkeypatch):
    folder = tmp_path / "差旅 项目 100% 本地"
    scripts = "backend/migrations"
    copytree(database.ROOT / scripts, folder / scripts)
    monkeypatch.setattr(database, "ROOT", folder)
    db = Database("sqlite:///runtime/本地 数据库.sqlite3")
    try:
        db.migrate("0001_local_workflow")
        db.migrate()
        db.migrate()
        with db.read() as conn:
            assert (
                conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
                == "0004_sandbox"
            )
            assert conn.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
    finally:
        db.close()
    assert (folder / "runtime/本地 数据库.sqlite3").is_file()


@pytest.mark.parametrize("revision", ["0001_local_workflow", "0002_knowledge"])
def test_t20_t28_t36_upgrade_with_open_draft_and_original_confirmation(config, revision):
    # 只在 pytest 的独立文件库中重建旧表结构。工单与幂等键用真实 HTTP 路径生成。
    with connect(config) as c:
        c.headers.update(log_in(c))
        open_sid = start(c, EXAMPLE)
        initial = preview(c, open_sid)
        sid = start(c, EXAMPLE, CORRECT, SEAT, FINISH)
        old = preview(c, sid)
        ticket = success(confirm(c, old), 201)
        rid = session(c, sid)["state"]["last_run_id"]
        success(c.post(API + "/feedback", json={"run_id": rid, "helpful": True}))

    db = Database(config.database_url)
    try:
        db.migrate(revision, downgrade=True)
        assert "tenant_identity" not in db.tables
        assert ("uploads" in db.tables) == (revision == "0002_knowledge")
    finally:
        db.close()

    with connect(config) as c:
        c.headers.update(log_in(c))
        assert preview(c, open_sid) == initial
        talk(c, open_sid, CORRECT)
        edited = preview(c, open_sid)["draft"]
        assert edited["version"] == initial["draft"]["version"] + 1
        assert amounts(edited) == ("1820.00", "960.00", "0.00", "860.00")
        assert count(c, "feedback") == 1
        assert success(confirm(c, old)) == ticket
        branch = success(
            c.post(API + "/demo/login", json={"profile": "employee", "tenant": "branch"})
        )
        other = {"Authorization": "Bearer " + branch["access_token"]}
        assert success(c.get(API + "/tickets", headers=other))["items"] == []
        assert c.get(API + "/sessions/" + sid, headers=other).status_code == 404
        assert c.get(API + "/drafts/" + edited["draft_id"], headers=other).status_code == 404
        assert c.get(API + "/runs/" + rid, headers=other).status_code == 404
        with c.app.state.db.read() as conn:
            assert conn.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
            assert not conn.exec_driver_sql("PRAGMA foreign_key_check").all()

    with connect(config) as c:
        c.headers.update(log_in(c))
        assert success(confirm(c, old)) == ticket
        assert preview(c, open_sid)["draft"] == edited
        assert count(c, "tickets") == count(c, "confirmation_keys") == 1


@pytest.mark.parametrize("messages", [(TRIP, BUDGET), (EXAMPLE, CORRECT, SEAT, FINISH)])
def test_t17_t20_t30_midnight_requires_explicit_recalculation(config, messages):
    now = datetime.fromisoformat("2026-12-27T15:59:59+00:00")
    with connect(replace(config, clock=lambda: now)) as c:
        c.headers.update(log_in(c))
        sid = start(c, *messages)
        p = preview(c, sid)
        first = p["draft"]
        assert p["preview_ref"] and first["can_confirm"]
        assert "recheck_reason" not in first
        before = session(c, sid)
        now = datetime.fromisoformat("2026-12-27T16:00:00+00:00")
        aged = preview(c, sid)
        assert aged["preview_ref"] is None
        assert aged["draft"] == {
            **first,
            "can_confirm": False,
            "needs_recheck": True,
            "recheck_reason": "application_day_changed",
        }
        assert success(c.get(API + "/drafts"))["items"] == [aged["draft"]]
        assert success(confirm(c, p), 409)["code"] == "POLICY_CHANGED"
        assert session(c, sid) == before
        assert count(c, "draft_versions") == first["version"]
        assert count(c, "tickets") == count(c, "confirmation_keys") == 0
        path = API + "/drafts/" + first["draft_id"]
        updated = success(c.patch(path, json={"version": first["version"], "recalculate": True}))
        assert updated["version"] == first["version"] + 1
        assert updated["can_confirm"] and not updated["needs_recheck"]
        assert updated["summary"] == first["summary"]
        assert {r["as_of"] for r in updated["citations"] if r["document_id"] == "FLOW"} == {
            "2026-12-28"
        }
        assert success(confirm(c, p), 409)["code"] == "VERSION_CONFLICT"
        current = preview(c, sid)
        assert current["preview_ref"] != p["preview_ref"]
        submitted = success(confirm(c, current), 201)
        now = datetime.fromisoformat("2026-12-28T16:00:00+00:00")
        assert success(confirm(c, current)) == submitted
        closed = success(c.get(path))["draft"]
        assert closed["status"] == "submitted" and not closed["needs_recheck"]
        assert count(c, "tickets") == 1


def test_t17_t20_t25_reply_points_to_the_actual_version_after_form_edit(client):
    sid = start(client, EXAMPLE)
    original = preview(client, sid)["draft"]
    origin = {"draft_id": original["draft_id"], "version": 1}
    chat = session(client, sid)
    assert "draft_origin" not in chat["messages"][0]
    assert chat["messages"][1]["draft_origin"] == origin
    edited = success(
        client.patch(
            API + "/drafts/" + original["draft_id"],
            json={"version": 1, "patch": {"hotel_rate_cny": "480.00"}},
        )
    )
    assert edited["version"] == 2 and edited["summary"]["known_cny"] == "1820.00"
    updated = session(client, sid)
    assert updated["messages"] == chat["messages"]
    assert updated["messages"][1]["summary"]["known_cny"] == "2160.00"
    talk(client, sid, SEAT)
    path = API + "/sessions/" + sid + "?limit=2"
    newest = success(client.get(path))
    assert newest["messages"][-1]["draft_origin"] == {**origin, "version": 3}
    assert "draft_origin" not in newest["messages"][0]
    earlier = success(
        client.get(API + "/sessions/" + sid, params={"limit": 2, "cursor": newest["next_cursor"]})
    )
    assert earlier["messages"] == chat["messages"]
    assert count(client, "tickets") == 0


def test_t19_t30_read_does_not_issue_a_stale_reference(client):
    sid = start(client, EXAMPLE, CORRECT, SEAT, FINISH)
    original = preview(client, sid)
    with client.app.state.db.write() as conn:
        conn.exec_driver_sql("UPDATE documents SET status='inactive' WHERE document_id='RAIL'")
    fresh = preview(client, sid)
    assert fresh["preview_ref"] is None
    assert fresh["draft"]["recheck_reason"] == "policy_changed"
    assert fresh["draft"] == success(client.get(API + "/drafts"))["items"][0]
    assert fresh["draft"]["summary"] == original["draft"]["summary"]
    assert success(confirm(client, original), 409)["code"] == "POLICY_CHANGED"
    assert count(client, "tickets") == 0
