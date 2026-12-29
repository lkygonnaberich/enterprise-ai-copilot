"""消息级恰好一次处理、已提交帧续读、并发取消与崩溃恢复。"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from time import sleep

import pytest

from backend.app.core import Problem
from backend.app.schemas.contracts import MessageInput
from backend.app.services import runs
from backend.app.services.auth import Actor
from backend.app.skills.registry import Tools

from .conftest import connect, log_in
from .flows import (
    API,
    BUDGET,
    CORRECT,
    EXAMPLE,
    TRIP,
    amounts,
    confirm,
    count,
    events,
    preview,
    session,
    start,
    success,
    talk,
)


def test_t24_t28_replay_order_and_deduplication(client):
    sid = start(client)
    url = f"{API}/sessions/{sid}/messages"
    body = {"text": EXAMPLE, "expected_revision": 0, "client_request_id": "retry-message"}
    frames = events(client.post(url, json=body))
    names = [name for name, _ in frames]
    assert names[0] == "run_started" and names[-1] == "done" and names.count("done") == 1
    assert names.count("tool_started") == names.count("tool_finished") == 6
    assert names.count("draft_ready") == 1 and names.count("answer_delta") == 1
    assert "needs_input" in names and "citation" in names
    for cut in (0, 2, len(frames) - 1, len(frames)):
        assert (
            events(client.post(url, json=body, headers={"Last-Event-ID": str(cut)})) == frames[cut:]
        )
    for kwargs, code in [
        ({"json": {**body, "text": "另外一个请求"}}, "REQUEST_ID_CONFLICT"),
        ({"json": body, "headers": {"Last-Event-ID": "9999"}}, "CURSOR_CONFLICT"),
        ({"json": {**body, "client_request_id": "different"}}, "VERSION_CONFLICT"),
    ]:
        assert success(client.post(url, **kwargs), 409)["code"] == code
    assert count(client, "runs") == count(client, "draft_versions") == 1
    assert count(client, "messages") == 2 and count(client, "run_events") == len(frames)
    trace = success(client.get(API + "/runs/" + frames[0][1]["run_id"]))
    assert trace["last_seq"] == len(frames) and len(trace["tools"]) == 6
    assert (
        len(trace["nodes"]) == 6
        and trace["citations"] == session(client, sid)["messages"][-1]["citations"]
    )


def test_t24_cancel_while_computing_freezes_draft(client, monkeypatch):
    sid = start(client, TRIP, BUDGET)
    saved = preview(client, sid)
    state = session(client, sid)
    entered, release = Event(), Event()
    original = runs._compute
    running = []

    def wait_inside(db, job, config):
        running.append(job.run_id)
        entered.set()
        assert release.wait(timeout=8)
        return original(db, job, config)

    monkeypatch.setattr(runs, "_compute", wait_inside)
    url = f"{API}/sessions/{sid}/messages"
    body = {
        "text": "预算改成1000元",
        "expected_revision": state["session"]["revision"],
        "client_request_id": "cancelled",
    }
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, url, json=body)
        try:
            assert entered.wait(timeout=8)
            another = client.post(url, json={**body, "client_request_id": "competing"})
            assert success(another, 409)["code"] == "SESSION_BUSY"
            assert success(confirm(client, saved), 409)["code"] == "SESSION_BUSY"
            assert not preview(client, sid)["preview_ref"]
            end = success(client.post(f"{API}/runs/{running[0]}/cancel"))
            assert end["status"] == "cancelled"
        finally:
            release.set()
        frames = events(future.result(timeout=8))
    assert [name for name, _ in frames] == ["run_started", "done"] and frames[-1][1][
        "status"
    ] == "cancelled"
    p = preview(client, sid)
    assert p["draft"]["needs_recheck"] and not p["preview_ref"]
    assert p["draft"]["fields"] == saved["draft"]["fields"]
    assert success(confirm(client, saved), 409)["code"] == "DRAFT_BLOCKED"
    talk(client, sid, "帮我提交")
    assert preview(client, sid) == p and count(client, "draft_versions") == 2
    fresh = success(
        client.patch(
            API + "/drafts/" + p["draft"]["draft_id"],
            json={"version": p["draft"]["version"], "recalculate": True},
        )
    )
    assert not fresh["needs_recheck"] and fresh["can_confirm"]
    assert fresh["version"] == 3 and fresh["fields"] == saved["draft"]["fields"]
    assert success(confirm(client, saved), 409)["code"] == "VERSION_CONFLICT"
    assert count(client, "tickets") == 0


def test_t20_service_reopens_same_user_and_draft(config):
    with connect(config) as first:
        old = log_in(first)
        first.headers.update(old)
        sid = start(first, EXAMPLE)
        before = preview(first, sid)
        old_session = session(first, sid)
    with connect(config) as second:
        assert second.get(API + "/sessions", headers=old).status_code == 401
        second.headers.update(log_in(second))
        assert session(second, sid) == old_session and preview(second, sid) == before
        talk(second, sid, CORRECT)
        after = preview(second, sid)
        assert after["draft"]["draft_id"] == before["draft"]["draft_id"]
        assert amounts(after["draft"]) == ("1820.00", "960.00", "0.00", "860.00")
        assert count(second, "tickets") == 0


def test_t20_unfinished_run_becomes_interrupted_once(config):
    with connect(config) as c:
        c.headers.update(log_in(c))
        sid = start(c, TRIP, BUDGET)
        body = MessageInput(
            text="预算改成10元", expected_revision=2, client_request_id="interrupted-case"
        )
        rid, _ = runs.begin(c.app.state.db, Actor("emp_demo", "employee"), sid, body, 0, "req_test")
    for _ in range(2):
        with connect(config) as c:
            c.headers.update(log_in(c))
            trace = success(c.get(f"{API}/runs/{rid}"))
            assert trace["status"] == "interrupted" and trace["error"]["code"] == "INTERRUPTED"
            replay = events(c.post(f"{API}/sessions/{sid}/messages", json=body.model_dump()))
            assert [k for k, _ in replay] == ["run_started", "error", "done"]
            assert not preview(c, sid)["preview_ref"] and count(c, "tickets") == 0
            assert session(c, sid)["session"]["revision"] == 3


def test_tool_allowlist_budget_and_repetition():
    tools = Tools()
    for invalid in ("create_ticket", "unregistered"):
        with pytest.raises(Problem) as exc, tools.step(invalid):
            pytest.fail("不应触发")
        assert exc.value.code == "FORBIDDEN_TOOL"
    with tools.step("search_policy", n=0):
        pass
    with pytest.raises(Problem, match="重复"), tools.step("search_policy", n=0):
        pytest.fail()
    for i in range(1, 8):
        with tools.step("search_policy", n=i):
            pass
    with pytest.raises(Problem, match="重复"), tools.step("search_policy", n=8):
        pytest.fail()


def test_bounded_timeout_releases_session(config, monkeypatch):
    original = runs._compute

    def delayed(db, job, config):
        sleep(0.12)
        return original(db, job, config)

    monkeypatch.setattr(runs, "_compute", delayed)
    with connect(replace(config, timeout=0.04)) as c:
        c.headers.update(log_in(c))
        sid = start(c)
        frames = events(
            c.post(
                f"{API}/sessions/{sid}/messages",
                json={"text": TRIP, "client_request_id": "timeout", "expected_revision": 0},
            )
        )
        assert [k for k, _ in frames] == ["run_started", "error", "done"]
        assert frames[-2][1]["error"]["code"] == "TIMEOUT" and frames[-1][1]["status"] == "failed"
        assert count(c, "drafts") == count(c, "tickets") == 0
