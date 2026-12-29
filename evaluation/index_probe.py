"""使用本地模型和临时库校验跨重启复用、可见性、时间边界与停用。"""

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.app.core import Config, stamp
from backend.tests.conftest import connect, log_in
from backend.tests.flows import API, success
from backend.tests.test_documents import DOCS, upload


def check(config: Config) -> dict:
    with TemporaryDirectory() as folder:
        cfg = replace(
            config,
            demo_auth=True,
            mode="demo",
            branch_database_url="",
            redis_url="",
            database_url="sqlite:///" + str(Path(folder) / "index.sqlite"),
        )
        record = {"source": "model", "started_at": stamp(), "builds": []}
        for cycle in range(2):
            with connect(cfg) as c:
                c.headers.update(log_in(c))
                db = c.app.state.db
                engine = db.retrieval
                if engine.embedding != "ready" or engine.rerank != "ready":
                    raise SystemExit("请按模型手册配置本地向量和重排。")
                info = {
                    "encoded_at_startup": engine.encoder.encoded,
                    "count": engine.collection.count(),
                }
                record["builds"].append(info)
                assert info["count"] == 6 and info["encoded_at_startup"] == (
                    0 if cycle else 6
                )
                record.update(
                    index=engine.version,
                    dimension=engine.encoder.dimension,
                    embedding=engine.encoder.name,
                    reranker=engine.cross.name,
                )
                if cycle == 0:
                    continue
                admin = log_in(c, "knowledge_admin")
                row = success(
                    upload(c, visibility="admin", effective_from="2026-06-01"), 201
                )["document_row_id"]
                result = []
                for mode in ("bm25", "vector", "hybrid", "rerank"):
                    for headers, day, allowed in [
                        (admin, "2026-05-31", False),
                        ({}, "2026-06-01", False),
                        (admin, "2026-06-01", True),
                    ]:
                        body = {
                            "query": "会议室预约",
                            "mode": mode,
                            "as_of": day,
                            "limit": 10,
                        }
                        found = success(
                            c.post(
                                API + "/knowledge/search", headers=headers, json=body
                            )
                        )
                        assert (
                            found["actual_mode"] == mode
                            and (row in str(found)) == allowed
                        )
                    result.append(mode)
                record["verified_modes"] = result
                for _ in range(2):
                    assert (
                        success(c.post(f"{DOCS}/{row}/reindex", headers=admin), 202)[
                            "index_status"
                        ]
                        == "ready"
                    )
                record["count_after_two_rebuilds"] = engine.collection.count()
                assert record["count_after_two_rebuilds"] == 7
                success(c.post(f"{DOCS}/{row}/deactivate", headers=admin))
                found = success(
                    c.post(API + "/knowledge/search", headers=admin, json=body)
                )
                assert row not in str(found) and found["actual_mode"] == "rerank"
                record["retired_visible"] = False
        return {**record, "ended_at": stamp()}


if __name__ == "__main__":
    print(json.dumps(check(Config.load()), indent=2, ensure_ascii=False))
