import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import func, select

from backend.app.core import ROOT
from backend.app.models import Database
from backend.app.rag.catalog import seed, segments

from .conftest import connect

LOGIN = "/api/v1/demo/login"


def test_health_login_and_request_limits(config):
    with connect(replace(config,demo_auth=False)) as c:
        assert c.post(LOGIN,json={"profile":"employee"}).status_code == 404
    with connect(replace(config,mode="llm")) as c:
        result = c.get("/api/v1/health")
        assert result.json()["actual_mode"] == "demo"
        assert result.json()["service"] == "degraded"
        assert "token" not in result.text
        assert result.headers["X-Request-ID"]
        assert c.post(LOGIN,json={"profile":"employee"},headers={"Origin":"https://invalid.test"}).status_code == 403
        assert c.post(LOGIN,content="x"*65537).status_code == 413
        err = c.post(LOGIN,json={"profile":"employee","user_id":"other"})
        assert err.status_code == 422
        assert err.json()["request_id"] == err.headers["X-Request-ID"]
        assert "other" not in err.text
        assert c.post(LOGIN,content="text").status_code == 415


def test_migrations_seed_idempotence_and_isolation(config, tmp_path):
    knowledge=tmp_path/"knowledge"
    shutil.copytree(ROOT/"knowledge",knowledge)
    (knowledge/"reference").mkdir(exist_ok=True)
    shutil.copy(Path(__file__).parent/"fixtures/guide.md",knowledge/"reference")
    db=Database(config.database_url)
    try:
        for _ in range(2):
            db.migrate()
            seed(db,knowledge)
            with db.read() as conn:
                for key,n in {"documents":7,"clauses":7,"chunks":8,"users":2,"tickets":0}.items():
                    assert conn.scalar(select(func.count()).select_from(db.tables[key])) == n
                assert conn.exec_driver_sql("pragma foreign_keys").scalar() == 1
                assert not conn.exec_driver_sql("pragma foreign_key_check").all()
        with db.write() as conn:
            conn.exec_driver_sql("UPDATE documents SET status='inactive' WHERE document_id='RAIL'")
        seed(db,knowledge)
        with db.read() as conn:
            assert conn.exec_driver_sql("SELECT status FROM documents WHERE document_id='RAIL'").scalar()=="inactive"
        db.migrate("base")
        assert "users" not in db.tables
        db.migrate()
        assert "users" in db.tables
        source=knowledge/"policies.json"
        source.write_text(source.read_text(encoding="utf-8").replace("450.00","499.00"), encoding="utf-8")
        with pytest.raises(ValueError,match="内容哈希"):
            seed(db,knowledge)
    finally:
        db.close()


def test_long_paragraph_and_table():
    assert segments("abcdefghi",5,1) == ["abcde","efghi"]
    header = "| 城市 | 元/晚 |\n|---|---|"
    block = header + "\n| 深圳 | 500 |\n| 上海 | 550 |"
    parts = segments(block,40,2)
    assert len(parts)==2 and all(s.startswith(header) for s in parts)
