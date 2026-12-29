"""T36 用真实本机编码器验证两家企业的 Chroma 文件、候选、重建、重启和停用。"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.app.core import Config, stamp
from backend.tests.conftest import connect
from backend.tests.flows import API, success
from backend.tests.test_tenants import switch

DOCUMENTS = API + "/documents"
TEXT = {"demo": "机场接驳车使用橙色车票。", "branch": "机场接驳车使用蓝色车票。"}


def attach(c, tenant):
    switch(c, tenant, "knowledge_admin")
    uploaded = success(
        c.post(
            DOCUMENTS,
            data={
                "title": "接驳车",
                "version": "v1",
                "visibility": "employees",
                "effective_from": "2026-06-01",
            },
            files={"file": ("guide.txt", TEXT[tenant].encode(), "text/plain")},
        ),
        201,
    )
    row_id = uploaded["document_row_id"]
    url = DOCUMENTS + "/" + row_id
    for _ in range(2):
        assert success(c.post(url + "/reindex"), 202)["index_status"] == "ready"
    return row_id, success(c.get(url + "/chunks"))["items"][0]["chunk_id"]


def inspect(c, tenant, entries, modes, retired):
    switch(c, tenant)
    remote = "demo" if tenant == "branch" else "branch"
    own_doc, own_key = entries[tenant]
    other_doc, other_key = entries[remote]
    engine = c.app.state.tenants.get(tenant).retrieval
    ids = set(engine.collection.get(include=[])["ids"])
    assert len(ids) == 7 and own_key in ids and other_key not in ids
    assert c.get(DOCUMENTS + "/" + other_doc + "/chunks").status_code == 404
    checks = 0
    for mode in modes:
        for day in ["2026-05-31", "2026-06-01"]:
            result = success(
                c.post(
                    API + "/knowledge/search",
                    json={
                        "query": "机场接驳车",
                        "mode": mode,
                        "as_of": day,
                        "limit": 10,
                    },
                )
            )
            assert result["actual_mode"] == mode
            keys = {h["citation"]["document_row_id"] for h in result["hits"]}
            assert other_doc not in keys and TEXT[remote] not in str(result)
            assert (own_doc in keys) == (not retired and day == "2026-06-01"), (
                tenant,
                mode,
                day,
                retired,
            )
            checks += 1
    return checks


def run(cfg: Config):
    modes = ["bm25", "vector", "hybrid"] + (["rerank"] if cfg.rerank_enabled else [])
    report = {
        "source": "local_onnx",
        "started_at": stamp(),
        "modes": modes,
        "checks": 0,
        "cycles": [],
    }
    with TemporaryDirectory() as folder:
        local = Config(
            database_url="sqlite:///" + str(Path(folder) / "primary.sqlite3"),
            demo_auth=True,
            embedding_backend="onnx",
            embedding_path=cfg.embedding_path,
            rerank_enabled=cfg.rerank_enabled,
            rerank_path=cfg.rerank_path,
            retrieval_mode=modes[-1],
        )
        entries = {}
        for i in range(2):
            with connect(local) as c:
                databases = {name: c.app.state.tenants.get(name) for name in TEXT}
                assert len({db.storage for db in databases.values()}) == 2
                stats = {}
                for name, db in databases.items():
                    engine = db.retrieval
                    if engine.actual_mode() != modes[-1]:
                        raise ValueError("请先按模型手册配置本地 ONNX 权重。")
                    stats[name] = {
                        "encoded_at_start": engine.encoder.encoded,
                        "at_start": engine.collection.count(),
                    }
                    report.update(
                        dimension=engine.encoder.dimension,
                        embedding=engine.encoder.name,
                        reranker=engine.cross.name if cfg.rerank_enabled else None,
                    )
                    assert stats[name]["encoded_at_start"] == (0 if i else 6)
                    assert stats[name]["at_start"] == (7 if i else 6)
                    if i == 0:
                        entries[name] = attach(c, name)
                    stats[name]["vectors"] = engine.collection.count()
                report["cycles"].append(stats)
                for tenant in TEXT:
                    report["checks"] += inspect(c, tenant, entries, modes, False)
                if i:
                    switch(c, "branch", "knowledge_admin")
                    success(
                        c.post(DOCUMENTS + "/" + entries["branch"][0] + "/deactivate")
                    )
                    for tenant in TEXT:
                        report["checks"] += inspect(
                            c, tenant, entries, modes, tenant == "branch"
                        )
        report.update(
            ended_at=stamp(),
            other_tenant_hits=0,
            retired_hits=0,
            reindexes_per_company=2,
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("请选择未使用的报告路径。")
    data = run(Config.load())
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print("双企业独立索引、重启复用、权限与日期检查通过。", data["checks"], "次查询")
