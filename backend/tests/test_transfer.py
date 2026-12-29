"""非空副本迁移。仅操作测试目录，模拟传输中断和原件缺失。"""

from pathlib import Path

import pytest
from sqlalchemy import event, func, select

from backend.app.models import Database

from .flows import success
from .test_collaboration import run_review, ticket
from .test_documents import upload


def test_t37_transfer_and_rollback(client, tmp_path):
    from backend.app.models.transfer import copy_snapshot

    source = client.app.state.db
    t = ticket(client)
    success(run_review(client, t), 201)
    doc = success(upload(client), 201)
    source_path = source.storage / "uploads" / (doc["document_row_id"] + ".md")
    target = Database("sqlite:///" + str(tmp_path / "next.sqlite3"))
    try:
        target.migrate()
        with pytest.raises(ValueError, match="归属"):
            copy_snapshot(source, target, "branch")

        def interrupt(conn, cursor, stmt, parameters, context, many):
            if stmt.startswith("INSERT INTO tickets"):
                raise RuntimeError("simulated stop")

        event.listen(target.engine, "before_cursor_execute", interrupt)
        with pytest.raises(RuntimeError, match="simulated stop"):
            copy_snapshot(source, target, "demo")
        event.remove(target.engine, "before_cursor_execute", interrupt)
        with target.read() as conn:
            assert conn.scalar(select(func.count()).select_from(target.tables["users"])) == 0
        assert not target.storage.exists()
        original = source_path.read_bytes()
        source_path.write_bytes(b"wrong")
        with pytest.raises(ValueError, match="原件"):
            copy_snapshot(source, target, "demo")
        source_path.write_bytes(original)
        result = copy_snapshot(source, target, "demo")
        assert result["files"] == 1
        assert (target.storage / "uploads" / source_path.name).read_bytes() == original
        assert result["tables"]["review_runs"] == result["tables"]["tickets"] == 1
        with pytest.raises(ValueError, match="空"):
            copy_snapshot(source, target, "demo")
        with target.read() as conn:
            assert conn.scalar(select(target.tables["tickets"].c.id)) == t["ticket_id"]
    finally:
        target.close()


def test_t37_offline_sqlite_backup_does_not_rewrite_original(client, tmp_path):
    from backend.app.models.transfer import copy_snapshot, sqlite_copy

    previous = client.app.state.db
    t = ticket(client)
    path = Path(previous.engine.url.database)
    before = path.read_bytes()
    dest = Database("sqlite:///" + str(tmp_path / "restored.sqlite3"))
    try:
        dest.migrate()
        with sqlite_copy(path, "demo") as duplicate:
            assert duplicate.engine.url.database != str(path)
            copy_snapshot(duplicate, dest, "demo")
        with dest.read() as conn:
            assert conn.scalar(select(dest.tables["tickets"].c.id)) == t["ticket_id"]
        assert path.read_bytes() == before
    finally:
        dest.close()


def test_t37_first_setup_rejects_bad_port_without_poisoning_config(tmp_path, monkeypatch):
    from scripts import services

    private = tmp_path / "runtime" / "p2-services.json"
    monkeypatch.setattr(services, "SETTINGS", private)
    for pair in ((15432, 15432), (80, 16379), (65536, 16379)):
        with pytest.raises(ValueError, match="端口"):
            services.local_settings(True, *pair)
        assert not private.exists()
    import socket

    free = services.ephemeral()
    ports = int(free["P2_DB_PORT"]), int(free["P2_CACHE_PORT"])
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", ports[0]))
        taken.listen()
        with pytest.raises(ValueError, match="端口"):
            services.local_settings(True, *ports)
        assert not private.exists()
    first = services.local_settings(True, *ports)
    assert services.local_settings(True, 25432, 26379) == first
    assert services.local_settings(False, 0, 0) == first
    assert len({first[k] for k in services.SECRET_KEYS}) == len(services.SECRET_KEYS)
    assert tuple(int(first[k]) for k in ("P2_DB_PORT", "P2_CACHE_PORT")) == ports


@pytest.mark.parametrize("bad", ["", "{", "null", '{"NAME":"other"}'])
def test_t37_malformed_config_is_never_overwritten(tmp_path, monkeypatch, bad):
    from scripts import services

    private = tmp_path / "p2-services.json"
    private.write_text(bad, encoding="utf-8")
    monkeypatch.setattr(services, "SETTINGS", private)
    with pytest.raises(SystemExit, match="配置无效"):
        services.local_settings(True, 15432, 16379)
    assert private.read_text(encoding="utf-8") == bad


def test_t37_rejects_equal_ports_in_existing_config(tmp_path, monkeypatch):
    import json

    from scripts import services

    private = tmp_path / "p2-services.json"
    monkeypatch.setattr(services, "SETTINGS", private)
    cfg = services.settings(15432, 16379)
    cfg["P2_CACHE_PORT"] = cfg["P2_DB_PORT"]
    private.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(SystemExit, match="配置无效"):
        services.local_settings(False, 0, 0)
