"""E02 本机集成复验。启动全新的随机 Compose 项目，只清理本次创建的临时项目。"""

import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

import psycopg
from psycopg.conninfo import conninfo_to_dict
from redis import Redis
from redis.exceptions import NoPermissionError
from sqlalchemy import event, func, select

from backend.app.core import Config, stamp
from backend.app.models import Database
from backend.app.models.transfer import copy_snapshot, sqlite_copy
from backend.tests.conftest import connect, log_in
from backend.tests.flows import (
    API,
    CORRECT,
    EXAMPLE,
    FINISH,
    SEAT,
    confirm,
    preview,
    start,
    success,
)
from backend.tests.test_collaboration import run_review, ticket
from backend.tests.test_documents import upload
from backend.tests.test_sandbox import INBOX, address, command, inbox_revision
from backend.tests.test_tenants import switch
from scripts.services import compose, ephemeral, up, urls

REPORTS = API + "/evaluations?limit=100"
CONCURRENCY = 4


def capacity(c, expected):
    def worker(_):
        before = time.perf_counter()
        response = success(c.get(REPORTS))
        if response != expected:
            raise ValueError("对照结果不一致")
        return round(1000 * (time.perf_counter() - before), 3)

    for i in range(3):
        worker(i)
    start_at = time.perf_counter()
    with ThreadPoolExecutor(CONCURRENCY) as pool:
        latencies = list(pool.map(worker, range(40)))
    duration = time.perf_counter() - start_at
    return {
        "requests": len(latencies),
        "concurrency": CONCURRENCY,
        "duration_seconds": duration,
        "rps": round(len(latencies) / duration, 2),
        "median_ms": statistics.median(latencies),
        "p95_ms": sorted(latencies)[37],
        "latencies_ms": latencies,
    }


def acl(cfg: Config) -> dict:
    rejected = 0
    for uri, other in (
        (cfg.database_url, "travel_branch"),
        (cfg.branch_database_url, "travel_demo"),
    ):
        opts = conninfo_to_dict(uri.replace("postgresql+psycopg:", "postgresql:"))
        with psycopg.connect(**opts) as conn:
            pg, admin = conn.execute(
                "SELECT current_setting('server_version'), current_setting('is_superuser')"
            ).fetchone()
            assert admin == "off"
        opts["dbname"] = other
        try:
            with psycopg.connect(**opts):
                raise ValueError("企业账号能够连接对方数据库")
        except psycopg.OperationalError as exc:
            assert "permission denied" in str(exc)
            rejected += 1
    denied = False
    with Redis.from_url(cfg.redis_url) as client:
        try:
            client.get("forbidden:outside")
        except NoPermissionError:
            denied = True
    assert denied and rejected == 2
    return {
        "postgres": pg,
        "cross_connect_denied": rejected,
        "cache_outside_denied": denied,
    }


def delivery_request(c, t):
    p = success(c.get(address(t)))["preview"]
    assert p["amount_cny"] == "1820.00"
    return {
        "confirmed": True,
        "review_id": p["review_id"],
        "preview_ref": p["preview_ref"],
    }


def migration(local: Config, cfg: Config, folder: Path):
    with connect(local) as c:
        c.headers.update(log_in(c))
        original = ticket(c)
        report = success(run_review(c, original), 201)
        prepared = delivery_request(c, original)
        sent = success(command(c, address(original), prepared), 201)
        undo = {"confirmed": True, "delivery_id": sent["delivery_id"]}
        recalled = success(
            command(c, address(original) + "/withdraw", undo, "initial-withdrawal")
        )
        assert recalled["status"] == "withdrawn"
        messages = success(c.get(INBOX))
        assert messages["unread"] == 2
        success(c.post(INBOX + "/" + messages["items"][0]["notification_id"] + "/read"))
        notices = success(c.get(INBOX))
        assert notices["unread"] == 1
        doc = success(upload(c), 201)
        assert len(success(c.get(REPORTS))["items"]) == 32
        source_path = Path(c.app.state.db.engine.url.database)
    pg = Database(cfg.database_url, pg_storage=cfg.pg_storage)
    dest = Database("sqlite:///" + str(folder / "return.sqlite3"))
    try:
        pg.migrate("0002_knowledge")
        pg.migrate()
        pg.migrate("0002_knowledge", downgrade=True)
        assert "review_runs" not in pg.tables and "deliveries" not in pg.tables
        pg.migrate()
        with sqlite_copy(source_path, "demo") as source:

            def abort(conn, cursor, statement, params, ctx, many):
                if statement.startswith("INSERT INTO tickets"):
                    raise InterruptedError("模拟事务内中断")

            event.listen(pg.engine, "before_cursor_execute", abort)
            try:
                copy_snapshot(source, pg, "demo")
                raise AssertionError("未中断")
            except InterruptedError:
                with pg.read() as conn:
                    for name in [
                        "sessions",
                        "users",
                        "documents",
                        "tickets",
                        "tenant_identity",
                    ]:
                        assert (
                            conn.scalar(
                                select(func.count()).select_from(pg.tables[name])
                            )
                            == 0
                        )
                assert not pg.storage.exists()
            finally:
                event.remove(pg.engine, "before_cursor_execute", abort)
            outgoing = copy_snapshot(source, pg, "demo")
        dest.migrate()
        returning = copy_snapshot(pg, dest, "demo")
        assert outgoing == returning and returning["files"] == 1
        for db in [pg, dest]:
            assert (db.storage / "uploads" / (doc["document_row_id"] + ".md")).is_file()
        restored = replace(
            local, database_url=dest.engine.url.render_as_string(hide_password=False)
        )
    finally:
        pg.close()
        dest.close()
    with connect(restored) as c:
        c.headers.update(log_in(c))
        url = f"{API}/tickets/{original['ticket_id']}"
        assert success(c.get(url)) == original
        assert success(c.get(url + "/reviews"))["items"] == [report]
        assert success(c.get(address(original)))["delivery"] == recalled
        assert success(command(c, address(original), prepared)) == recalled
        assert success(c.get(INBOX)) == notices
        assert success(c.get(f"{API}/documents/{doc['document_row_id']}/chunks"))[
            "items"
        ]
    return dict(outgoing, round_trip=True, rollback=True), original


def concurrent(c, tenant):
    switch(c, tenant)
    sid = start(c, EXAMPLE, CORRECT, SEAT, FINISH)
    draft = preview(c, sid)
    assert draft["draft"]["summary"]["within_cny"] == "1820.00"
    users = Barrier(CONCURRENCY, timeout=10)

    def one(i):
        users.wait()
        r = confirm(c, draft, key="same-user-same-key" + str(i % 2))
        assert r.status_code in {200, 201}, r.status_code
        return r.status_code, r.json()["ticket_id"]

    with ThreadPoolExecutor(CONCURRENCY) as pool:
        rows = list(pool.map(one, range(CONCURRENCY)))
    assert len({v[1] for v in rows}) == 1
    statuses = sorted(v[0] for v in rows)
    assert statuses == [200] * (CONCURRENCY - 1) + [201]
    return statuses, rows[0][1]


def sandbox_concurrency(c, tenant: str, ticket_id: str) -> dict:
    """真实数据库事务，收件端在同进程。人为丢弃一次已经落库的财务回执。"""
    t = success(c.get(API + "/tickets/" + ticket_id))
    report = success(run_review(c, t), 201)
    assert report["verdict"] == "clear"
    body, url = delivery_request(c, t), address(t)
    db = c.app.state.tenants.get(tenant)
    send = db.sandbox.send
    lost = []

    async def lose(channel, payload):
        receipt = await send(channel, payload)
        assert channel == "finance"
        lost.append(receipt.receipt_id)
        raise TimeoutError

    def race(path, data, prefix):
        gate = Barrier(CONCURRENCY, timeout=10)

        def worker(index):
            gate.wait()
            r = command(c, path, data, prefix + str(index % 2))
            return r.status_code, success(r, r.status_code)["delivery_id"]

        with ThreadPoolExecutor(CONCURRENCY) as pool:
            rows = list(pool.map(worker, range(CONCURRENCY)))
        assert len({r[1] for r in rows}) == 1
        return sorted(r[0] for r in rows), rows[0][1]

    db.sandbox.send = lose
    try:
        statuses, did = race(url, body, "shared-sandbox-submit-")
    finally:
        db.sandbox.send = send
    assert len(lost) == 1 and statuses == [200, 200, 200, 201]
    assert success(c.get(url))["delivery"]["events"][0]["state"] == "retry"
    with ThreadPoolExecutor(CONCURRENCY) as pool:
        copies = list(
            pool.map(
                lambda _: success(c.post(url + "/retry", json={"delivery_id": did})),
                range(CONCURRENCY),
            )
        )
    assert all(
        r["status"] == "received" and r["events"][0]["receipt_id"] == lost[0]
        for r in copies
    )
    withdrawn, same = race(
        url + "/withdraw",
        {"confirmed": True, "delivery_id": did},
        "shared-sandbox-withdraw-",
    )
    assert same == did and withdrawn == [200] * CONCURRENCY
    item = success(c.get(url))["delivery"]
    notices = [n for n in success(c.get(INBOX))["items"] if n["ticket_id"] == ticket_id]
    assert (
        item["status"] == "withdrawn"
        and len({e["receipt_id"] for e in item["events"]}) == 4
    )
    assert [n["action"] for n in notices] == ["withdraw", "submit"]
    assert success(c.get(API + "/tickets/" + ticket_id)) == t
    return {
        "submit": statuses,
        "withdraw": withdrawn,
        "retried": len(copies),
        "receipt_reused": True,
        "notifications": len(notices),
        "receipts": len(item["events"]),
        "audit": len(item["audit"]),
    }


def execute(stack, folder: Path) -> dict:
    info = urls(stack)

    def clock():
        return datetime.fromisoformat("2026-12-27T02:00:00+00:00")

    cfg = Config(
        database_url=info["DATABASE_URL"],
        branch_database_url=info["BRANCH_DATABASE_URL"],
        redis_url=info["COPILOT_REDIS_URL"],
        pg_storage=folder / "postgres",
        clock=clock,
        demo_auth=True,
    )
    local = Config(
        database_url="sqlite:///" + str(folder / "first.sqlite3"),
        clock=clock,
        demo_auth=True,
    )
    result = {"started_at": stamp(), "source": "local_services", **acl(cfg)}
    result["migration"], old = migration(local, cfg, folder)
    with connect(local) as c:
        c.headers.update(log_in(c))
        expected = success(c.get(REPORTS))
        result["sqlite"] = capacity(c, expected)
    with connect(replace(cfg, redis_url="")) as c:
        switch(c, "demo")
        assert len(success(c.get(API + "/documents"))["items"]) == 7
        assert success(c.get(API + "/tickets/" + old["ticket_id"])) == old
        result["postgres_direct"] = capacity(c, expected)
    with connect(cfg) as c:
        seen = {}
        revisions = {}
        for tenant in ("demo", "branch"):
            switch(c, tenant)
            revisions[tenant] = inbox_revision(c)
        for tenant in ("demo", "branch"):
            codes, key = concurrent(c, tenant)
            result[tenant + "_statuses"] = codes
            assert inbox_revision(c) == revisions[tenant]
            result[tenant + "_sandbox"] = sandbox_concurrency(c, tenant, key)
            updated = inbox_revision(c)
            assert updated != revisions[tenant]
            revisions[tenant] = updated
            seen[tenant] = key
            cache = c.app.state.tenants.get(tenant).reports
            assert cache.status() == "ready"
            before = time.perf_counter()
            assert success(c.get(REPORTS)) == expected
            result[tenant + "_cold_ms"] = round(
                (time.perf_counter() - before) * 1000, 3
            )
            reference = cache.client.get(cache.key)
            assert reference
            # 用已经到期的绝对时间，让真实 Redis 立即过期，无需等待正常的 300 秒。
            cache.client.set(cache.key, reference, pxat=1)
            assert cache.client.get(cache.key) is None
            assert success(c.get(REPORTS)) == expected
            assert cache.client.get(cache.key) == reference
            cache.client.set(cache.key, b"[]", ex=5)
            assert (
                success(c.get(REPORTS)) == expected
                and cache.client.get(cache.key) != b"[]"
            )
            if tenant == "demo":
                result["redis_hot"] = capacity(c, expected)
        assert seen["demo"] != seen["branch"]
        for tenant in ("demo", "branch"):
            switch(c, tenant)
            assert inbox_revision(c) == revisions[tenant]
            other = "demo" if tenant == "branch" else "branch"
            assert c.get(API + "/tickets/" + seen[other]).status_code == 404
            assert (
                c.get(API + "/tickets/" + seen[other] + "/sandbox").status_code == 404
            )
            assert all(
                n["ticket_id"] != seen[other] for n in success(c.get(INBOX))["items"]
            )
            assert (
                c.get(API + "/tickets/" + seen[other] + "/reviews").status_code == 404
            )
        result["inbox_pulses_isolated"] = True
        result["expired_cache_recovered"] = True
        result["corrupt_cache_recovered"] = True
        compose(stack, "stop", "cache")
        assert success(c.get(REPORTS)) == expected
        assert success(c.get(API + "/review/workflow"))["cache"] == "unavailable"
        result["redis_offline_recovered"] = True
        extra = ticket(c, key="offline-cache-confirm-01")
        assert extra["ticket_id"] not in seen.values()
        assert success(run_review(c, extra), 201)["verdict"] == "clear"
        sent = success(
            command(
                c, address(extra), delivery_request(c, extra), "offline-cache-submit-01"
            ),
            201,
        )
        assert sent["status"] == "received" and all(
            e["state"] == "received" for e in sent["events"]
        )
        assert inbox_revision(c) != revisions["branch"]
        switch(c, "demo")
        assert inbox_revision(c) == revisions["demo"]
        result["confirmed_and_delivered_without_cache"] = True
    result["finished_at"] = stamp()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("请使用新的报告路径。")
    # 不读取 services.py up 的配置。新项目名及密码全部由本进程生成。
    stack = ephemeral()
    try:
        up(stack)
        with TemporaryDirectory() as folder:
            data = execute(stack, Path(folder))
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(data, out, indent=2, ensure_ascii=False)
            out.write("\n")
        for key in ("sqlite", "postgres_direct", "redis_hot"):
            print(key, data[key]["rps"], "req/s", data[key]["median_ms"], "ms")
        print(
            "跨库拒绝、迁移回滚、双向比对、并发确认、沙箱丢包、撤回及缓存故障检查通过。"
        )
    finally:
        compose(stack, "down", "--volumes")


if __name__ == "__main__":
    main()
