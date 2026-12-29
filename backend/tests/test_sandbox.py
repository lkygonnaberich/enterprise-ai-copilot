"""第二次确认、事务外部执行与消息去重。所有模拟工单均经原有本人确认接口创建。"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from threading import Barrier

import pytest

from backend.app.schemas.contracts import Ticket

from .conftest import connect, log_in
from .flows import API, EXAMPLE, FINISH, SEAT, count, success
from .test_collaboration import FLOW, run_review, ticket
from .test_tenants import switch

KEY = "sandbox-action-00001"
OTHER = "sandbox-action-00002"
INBOX = API + "/inbox"


def address(t):
    return API + "/tickets/" + t["ticket_id"] + "/sandbox"


def command(c, url, data, key=KEY):
    return c.post(url, json=data, headers={"Idempotency-Key": key})


def ready(c):
    t = ticket(c)
    url = address(t)
    assert success(c.get(url))["preview"] is None
    review = success(run_review(c, t), 201)
    state = success(c.get(url))
    p = state["preview"]
    assert p["amount_cny"] == "1820.00" and p["review_id"] == review["review_id"]
    assert state["delivery"] is None and not state["reason"]
    return (
        t,
        url,
        {"confirmed": True, "review_id": review["review_id"], "preview_ref": p["preview_ref"]},
    )


def test_t39_explicit_opt_in_and_staleness(client):
    c = client
    t, url, data = ready(c)
    for invalid in (False, 0, 1, "true", None):
        assert command(c, url, dict(data, confirmed=invalid)).status_code == 422
    for field in ("amount_cny", "tenant", "owner_id", "callback_url", "channel"):
        assert command(c, url, {**data, field: "unexpected"}).status_code == 422
    assert command(c, url, dict(data, preview_ref="invalid")).status_code == 409
    assert command(c, url, data, "short").status_code == 422
    assert (
        command(c, url + "/withdraw", {"confirmed": True, "delivery_id": "bad"}).status_code == 409
    )
    success(
        c.post(
            FLOW, json={"nodes": ["materials", "policy"], "expected_version": 0, "layout": "serial"}
        ),
        201,
    )
    assert command(c, url, data).status_code == 409
    success(run_review(c, t, "single", 1), 201)
    assert command(c, url, data).status_code == 409
    assert count(c, "tickets") == 1
    assert all(
        count(c, k) == 0
        for k in [
            "deliveries",
            "delivery_keys",
            "delivery_events",
            "inbox_messages",
            "sandbox_receipts",
        ]
    )


def test_t36_t39_t40_next_day_uses_the_submitted_application_day(config):
    with connect(config) as c:
        c.headers.update(log_in(c))
        t = ticket(c)
        url = address(t)
    tomorrow = replace(config, clock=lambda: datetime.fromisoformat("2026-12-27T16:00:00+00:00"))
    with connect(tomorrow) as c:
        c.headers.update(log_in(c))
        assert success(c.get(url))["preview"] is None
        report = success(run_review(c, t), 201)
        p = success(c.get(url))["preview"]
        assert p and p["amount_cny"] == "1820.00" and p["review_id"] == report["review_id"]
        assert count(c, "deliveries") == count(c, "inbox_messages") == 0
        data = {
            "confirmed": True,
            "review_id": report["review_id"],
            "preview_ref": p["preview_ref"],
        }
        sent = success(command(c, url, data), 201)
        assert sent["status"] == "received"
        assert success(command(c, url, data)) == sent
        assert success(c.get(API + "/tickets/" + t["ticket_id"])) == t
        assert count(c, "tickets") == count(c, "deliveries") == count(c, "inbox_messages") == 1
        assert count(c, "sandbox_receipts") == 2


def test_t39_deactivated_claim_after_midnight_still_blocks_delivery(config):
    now = config.clock()
    with connect(replace(config, clock=lambda: now)) as c:
        c.headers.update(log_in(c))
        t, url, data = ready(c)
        now = datetime.fromisoformat("2026-12-27T16:00:00+00:00")
        assert success(c.get(url))["preview"]["preview_ref"] == data["preview_ref"]
        doc = next(x for x in t["snapshot"]["citations"] if x["document_id"] == "CLAIM")
        success(
            c.post(
                f"{API}/documents/{doc['document_row_id']}/deactivate",
                headers=log_in(c, "knowledge_admin"),
            )
        )
        assert success(c.get(url))["preview"] is None
        assert success(command(c, url, data), 409)["code"] == "PREVIEW_STALE"
        assert (
            count(c, "delivery_events") == count(c, "deliveries") == count(c, "delivery_keys") == 0
        )
        assert success(c.get(API + "/tickets/" + t["ticket_id"])) == t


@pytest.mark.parametrize("bad_day", [None, "2026-12-26", "2026-02-30"])
def test_t39_missing_or_inconsistent_application_day(client, bad_day):
    from backend.app.skills.review import application_day

    snapshot = Ticket.model_validate(ticket(client)).snapshot
    entries = snapshot.citations
    claim = next(item for item in entries if item.document_id == "CLAIM")
    if bad_day is None:
        entries.remove(claim)
    else:
        claim.as_of = bad_day
        if bad_day == "2026-02-30":
            next(item for item in entries if item.document_id == "FLOW").as_of = bad_day
    assert application_day(snapshot.kind, entries) is None


def test_t39_active_rule_check_and_unsupported(client):
    t, url, data = ready(client)
    doc = next(x for x in t["snapshot"]["citations"] if x["document_id"] == "TRAVEL")
    success(
        client.post(
            f"{API}/documents/{doc['document_row_id']}/deactivate",
            headers=log_in(client, "knowledge_admin"),
        )
    )
    assert command(client, url, data).status_code == 409
    assert success(client.get(url))["preview"] is None and count(client, "deliveries") == 0
    assert success(client.get(API + "/tickets/" + t["ticket_id"])) == t


def test_t39_manual_cannot_be_delivered(client):
    c = client
    t = ticket(c, EXAMPLE, SEAT, FINISH)
    review = success(run_review(c, t), 201)
    url = address(t)
    assert review["verdict"] == "manual"
    assert (
        command(
            c, url, {"review_id": review["review_id"], "confirmed": True, "preview_ref": "invalid"}
        ).status_code
        == 409
    )
    assert count(c, "deliveries") == 0


def test_t40_idempotent_concurrent_submit_and_withdraw(client):
    c = client
    t, url, data = ready(c)

    def parallel(path, payload, prefix):
        barrier = Barrier(4, timeout=12)

        def worker(i):
            barrier.wait()
            return command(c, path, payload, prefix + str(i % 2))

        with ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(worker, range(4)))
        expected = [200, 200, 200, 201] if path == url else [200] * 4
        assert sorted(r.status_code for r in replies) == expected
        assert len({r.json()["delivery_id"] for r in replies}) == 1

    parallel(url, data, KEY)
    state = success(c.get(url))
    item = state["delivery"]
    assert state["preview"] is None and item["status"] == "received"
    assert [e["channel"] for e in item["events"]] == ["finance", "inbox"]
    assert all(e["state"] == "received" and e["receipt_id"] for e in item["events"])
    assert success(command(c, url, data)) == item
    assert command(c, url, dict(data, preview_ref="other")).json()["code"] == "IDEMPOTENCY_CONFLICT"
    recall = {"confirmed": True, "delivery_id": item["delivery_id"]}
    assert command(c, url + "/withdraw", recall, KEY).json()["code"] == "IDEMPOTENCY_CONFLICT"
    parallel(url + "/withdraw", recall, OTHER)
    final = success(c.get(url))["delivery"]
    assert final["status"] == "withdrawn" and len(final["events"]) == 4
    assert success(command(c, url, data)) == final
    assert success(command(c, url + "/withdraw", recall, OTHER)) == final
    assert [e["sequence"] for e in final["audit"]] == list(range(1, 9))
    assert (
        count(c, "deliveries") == 1
        and count(c, "delivery_events") == count(c, "sandbox_receipts") == 4
    )
    assert count(c, "inbox_messages") == 2
    assert success(c.get(API + "/tickets/" + t["ticket_id"])) == t


def test_t41_roles_companies_and_inbox(client):
    c = client
    t, url, data = ready(c)
    sent = success(command(c, url, data), 201)
    d = {"delivery_id": sent["delivery_id"]}
    inbox = success(c.get(INBOX))
    assert inbox["unread"] == 1
    n = inbox["items"][0]
    key = n["notification_id"]
    assert n["read_at"] is None and n["action"] == "submit"
    for actor, tenant in (("knowledge_admin", "demo"), ("employee", "branch")):
        switch(c, tenant, actor)
        assert success(c.get(INBOX))["items"] == []
        assert c.get(url).status_code == 404
        assert command(c, url, data).status_code == 404
        assert c.post(url + "/retry", json=d).status_code == 404
        assert c.post(INBOX + f"/{key}/read").status_code == 404
    switch(c, "demo")
    read = success(c.post(INBOX + f"/{key}/read"))
    assert read["read_at"] and read == success(c.post(INBOX + f"/{key}/read"))
    assert success(c.get(INBOX))["unread"] == 0
    success(command(c, url + "/withdraw", dict(d, confirmed=True), OTHER))
    first = success(c.get(INBOX + "?limit=1"))
    assert first["items"][0]["action"] == "withdraw" and first["unread"] == 1
    second = success(c.get(INBOX, params={"limit": 1, "cursor": first["next_cursor"]}))
    assert second["items"] == [read] and not second["next_cursor"]


def test_t40_ack_lost_after_effect_restart_retry_then_recall(config, monkeypatch):
    from backend.app.providers.sandbox import DeliveryFailure

    with connect(config) as c:
        c.headers.update(log_in(c))
        t, url, data = ready(c)
        local = c.app.state.db.sandbox
        actual = local.send
        seen = []

        async def drop_ack(channel, body):
            seen.append((channel, body.model_dump()))
            await actual(channel, body)
            raise DeliveryFailure("never publish error detail")

        monkeypatch.setattr(local, "send", drop_ack)
        first = success(command(c, url, data), 201)
        assert first["status"] == "sending"
        assert "never publish" not in str(first)
        assert count(c, "sandbox_receipts") == 1 and count(c, "inbox_messages") == 0
        assert [e["state"] for e in first["events"]] == ["retry", "queued"]
        assert set(seen[0][1]) == {"event_id", "delivery_id", "amount_fen", "action"}
        assert seen[0][1]["amount_fen"] == 182000
        assert success(command(c, url, data)) == first
        assert (
            command(
                c,
                url + "/withdraw",
                {"delivery_id": first["delivery_id"], "confirmed": True},
                OTHER,
            ).status_code
            == 409
        )
        assert len(seen) == 1
    with connect(config) as c:
        c.headers.update(log_in(c))
        assert success(c.get(url))["delivery"] == first
        assert count(c, "sandbox_receipts") == 1 and count(c, "inbox_messages") == 0
        local = c.app.state.db.sandbox
        actual = local.send

        async def drop_notice(channel, body):
            receipt = await actual(channel, body)
            if channel == "inbox":
                assert set(body.model_dump()) == {"event_id", "delivery_id", "action"}
                raise TimeoutError
            return receipt

        monkeypatch.setattr(local, "send", drop_notice)
        body = {"delivery_id": first["delivery_id"]}
        late = success(c.post(url + "/retry", json=body))
        assert [e["state"] for e in late["events"]] == ["received", "retry"]
        assert count(c, "sandbox_receipts") == 2 and count(c, "inbox_messages") == 1
        monkeypatch.setattr(local, "send", actual)
        with ThreadPoolExecutor(3) as pool:
            replies = list(pool.map(lambda _: c.post(url + "/retry", json=body), range(3)))
        assert all(success(r)["status"] == "received" for r in replies)
        assert count(c, "inbox_messages") == 1 and count(c, "sandbox_receipts") == 2
        monkeypatch.setattr(local, "send", drop_notice)
        recalled = success(command(c, url + "/withdraw", dict(body, confirmed=True), OTHER))
        assert recalled["status"] == "withdrawn" and recalled["events"][-1]["state"] == "retry"
        monkeypatch.setattr(local, "send", actual)
        finished = success(c.post(url + "/retry", json=body))
        assert all(e["state"] == "received" for e in finished["events"])
        assert success(command(c, url, data)) == finished
        assert count(c, "inbox_messages") == 2 and count(c, "sandbox_receipts") == 4
        assert count(c, "tickets") == count(c, "deliveries") == 1
        assert success(c.get(API + "/tickets/" + t["ticket_id"])) == t


def test_t41_channel_permissions_tampering_and_order(client, monkeypatch):
    import asyncio

    import httpx

    c = client
    t, url, request = ready(c)
    local = c.app.state.db.sandbox

    async def down(channel, payload):
        raise OSError

    monkeypatch.setattr(local, "send", down)
    d = success(command(c, url, request), 201)
    assert count(c, "sandbox_receipts") == 0

    async def check():
        tr = httpx.ASGITransport(app=local._app)
        async with httpx.AsyncClient(
            base_url="http://sandbox.invalid", trust_env=False, transport=tr
        ) as api:

            async def attempt(channel, grant, body, expected):
                r = await api.post(
                    "/" + channel,
                    json=body,
                    headers={"Authorization": local._grants.get(grant, "")},
                )
                assert r.status_code == expected

            event = dict(delivery_id=d["delivery_id"], action="submit")
            fin = dict(event, event_id=d["events"][0]["event_id"], amount_fen=182000)
            notify = dict(event, event_id=d["events"][1]["event_id"])
            await attempt("finance", "inbox", fin, 403)
            await attempt("inbox", "finance", notify, 403)
            await attempt("finance", "", fin, 403)
            await attempt("finance", "finance", dict(fin, amount_fen=181999), 409)
            await attempt("finance", "finance", dict(fin, action="withdraw"), 409)
            await attempt("inbox", "inbox", dict(notify, event_id=fin["event_id"]), 404)
            await attempt("inbox", "inbox", notify, 409)
            await attempt("inbox", "inbox", dict(notify, amount_fen=0), 422)

    asyncio.run(check())
    assert count(c, "inbox_messages") == count(c, "sandbox_receipts") == 0
    assert c.post(API + "/finance", json={}).status_code == 404
    assert success(c.get(url))["delivery"] == d


def test_t40_crash_before_io_and_failed_authorization_are_distinct(client, monkeypatch):

    from backend.app.services import delivery

    c = client
    t, url, body = ready(c)
    real = delivery.enqueue

    def crash(*args):
        real(*args)
        raise RuntimeError("stop inside transaction")

    monkeypatch.setattr(delivery, "enqueue", crash)
    result = command(c, url, body)
    assert result.status_code == 500 and "stop inside" not in result.text
    assert all(
        count(c, name) == 0
        for name in [
            "deliveries",
            "delivery_events",
            "delivery_keys",
            "delivery_audit",
            "sandbox_receipts",
        ]
    )
    monkeypatch.setattr(delivery, "enqueue", real)

    async def no_dispatch(*args):
        raise RuntimeError("stop after commit")

    actual = delivery.dispatch
    monkeypatch.setattr(delivery, "dispatch", no_dispatch)
    assert command(c, url, body).status_code == 500
    monkeypatch.setattr(delivery, "dispatch", actual)
    current = success(c.get(url))["delivery"]
    assert current["status"] == "sending" and all(e["state"] == "queued" for e in current["events"])
    assert count(c, "delivery_events") == 2 and count(c, "sandbox_receipts") == 0
    result = success(c.post(url + "/retry", json={"delivery_id": current["delivery_id"]}))
    assert result["status"] == "received" and count(c, "inbox_messages") == 1


def inbox_revision(client) -> str:
    import json
    import re

    response = client.get(INBOX + "/events", params={"seconds": 0})
    assert response.status_code == 200 and response.headers["content-type"].startswith(
        "text/event-stream"
    )
    lines = response.text.splitlines()
    assert lines[0] == "event: inbox_changed" and len(lines) == 3
    data = json.loads(lines[1].removeprefix("data: "))
    assert set(data) == {"revision"} and re.fullmatch("pulse_[0-9a-f]{24}", data["revision"])
    return data["revision"]


def test_t42_personal_pulse_isolated_and_replay_safe(client):
    t, url, body = ready(client)
    first = inbox_revision(client)
    switch(client, "branch")
    other = inbox_revision(client)
    switch(client, "demo", "knowledge_admin")
    admin = inbox_revision(client)
    switch(client, "demo")
    success(command(client, url, body), 201)
    delivered = inbox_revision(client)
    assert (
        delivered != first
        and success(command(client, url, body))
        and inbox_revision(client) == delivered
    )
    item = success(client.get(INBOX))["items"][0]
    path = INBOX + "/" + item["notification_id"] + "/read"
    success(client.post(path))
    read = inbox_revision(client)
    assert read != delivered and success(client.post(path)) and inbox_revision(client) == read
    switch(client, "branch")
    assert inbox_revision(client) == other
    switch(client, "demo", "knowledge_admin")
    assert inbox_revision(client) == admin
    assert client.get(INBOX + "/events?seconds=5").status_code == 422
    assert (
        client.get(
            INBOX + "/events?seconds=0", headers={"Authorization": "Bearer wrong"}
        ).status_code
        == 401
    )


def test_t42_thread_signals_expiry_limit_and_cleanup():
    import asyncio
    from contextlib import ExitStack

    import pytest

    from backend.app.core import Problem
    from backend.app.services.mailbox import MailboxSignals

    async def check():
        hub = MailboxSignals()
        enabled = True
        with ExitStack() as stack:
            events = [stack.enter_context(hub.listen("a")) for _ in range(4)]
            with pytest.raises(Problem) as error:
                stack.enter_context(hub.listen("a"))
            assert error.value.status == 429
            other = stack.enter_context(hub.listen("b"))
            stream = hub.events("a", events[0], 4, lambda: enabled)
            first = await anext(stream)
            await asyncio.to_thread(hub.changed, "a")
            assert await asyncio.wait_for(anext(stream), 1) != first
            assert all(e.is_set() for e in events[1:]) and not other.is_set()
            enabled = False
            hub.changed("a")
            with pytest.raises(StopAsyncIteration):
                await anext(stream)
        with hub.listen("a") as observer:
            assert not observer.is_set()

    asyncio.run(check())
