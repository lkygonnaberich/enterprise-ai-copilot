"""候选过滤与融合测试不需要安装模型或外连服务。"""

from dataclasses import replace

from .conftest import connect, log_in
from .flows import API, success
from .test_documents import upload


class FakeIndex:
    version = None
    rerank = "ready"
    embedding = "ready"
    mode = "hybrid"
    warning = None

    def __init__(self):
        self.filters = []

    def vector(self, text, ids):
        self.filters.append(ids)
        return [(key, 0.8 - i * 0.01) for i, key in enumerate(reversed(ids))]

    def rerank_scores(self, query, bodies):
        return [3.0 if "上限" in body else 1.0 for body in bodies]


def test_prefilter_and_rrf(client):
    c = client
    private = success(upload(c, visibility="admin"), 201)
    engine = FakeIndex()
    c.app.state.db.retrieval = engine
    for mode in ("vector", "hybrid", "rerank"):
        result = success(
            c.post(
                API + "/knowledge/search",
                json={"query": "深圳住宿", "mode": mode, "as_of": "2026-12-01"},
            )
        )
        assert result["actual_mode"] == mode
        assert len(engine.filters[-1]) == 1
        assert "TRAVEL-v2.1" in engine.filters[-1][0]
        scores = result["hits"][0]["scores"]
        assert scores["vector_rank"] == 1
        if mode != "vector":
            assert round(scores["rrf"], 6) == round(2 / 61, 6)
            assert scores["bm25_rank"] == 1
        if mode == "rerank":
            assert "rerank" in scores
        else:
            assert "rerank" not in scores
    result = success(
        c.post(API + "/knowledge/search", json={"query": "会议室预约", "mode": "vector"})
    )
    assert private["document_row_id"] not in str(engine.filters[-1]) + str(result)
    assert "TRAVEL-v2.0" not in str(engine.filters[-1])
    admin = log_in(c, "knowledge_admin")
    result = success(
        c.post(
            API + "/knowledge/search", json={"query": "会议室预约", "mode": "vector"}, headers=admin
        )
    )
    assert private["document_row_id"] in str(engine.filters[-1])
    assert len({v["citation"]["clause_id"] for v in result["hits"]}) == len(result["hits"])


def test_missing_models_fall_back_without_paths(config, tmp_path):
    cfg = replace(
        config,
        embedding_backend="onnx",
        embedding_path=tmp_path / "absent",
        rerank_enabled=True,
        retrieval_mode="rerank",
    )
    with connect(cfg) as c:
        c.headers.update(log_in(c))
        health = success(c.get(API + "/health"))
        assert health["embedding"] == health["rerank"] == "unavailable"
        assert health["service"] == "degraded" and health["retrieval"] == "bm25"
        result = success(
            c.post(API + "/knowledge/search", json={"query": "住宿上限", "mode": "rerank"})
        )
        assert result["actual_mode"] == "bm25" and result["degraded_reason"]
        assert str(tmp_path) not in str(health) + str(result)


def test_failed_update_leaves_old_version_and_other_indexes_usable(client):
    from types import SimpleNamespace

    from .test_documents import DOCS

    c = client
    existing = success(upload(c), 201)
    engine = c.app.state.db.retrieval
    engine.version = "test-index-failure"
    engine.encoder = SimpleNamespace(name="simulated", dimension=8)
    engine.mode = "vector"
    engine.embedding = "ready"

    class Unavailable:
        def get(self, **kwargs):
            raise OSError("simulated")

        def upsert(self, **kwargs):
            raise OSError("simulated")

    engine.collection = Unavailable()
    replacement = success(
        upload(
            c,
            "会议室预约请联系服务台。".encode(),
            version="v2",
            replaces_id=existing["document_row_id"],
        ),
        201,
    )
    assert replacement["status"] == "failed" and "索引" in replacement["last_error"]
    assert not engine.failed and engine.actual_mode() == "vector"
    rows = success(c.get(DOCS))["items"]
    assert existing["document_row_id"] in {d["document_row_id"] for d in rows}
    admin = log_in(c, "knowledge_admin")
    path = DOCS + "/" + existing["document_row_id"]
    assert success(c.post(path + "/reindex", headers=admin), 202)["index_status"] == "failed"
    assert engine.failed == {existing["document_row_id"]}
    assert engine.actual_mode() == "bm25"
    success(c.post(path + "/deactivate", headers=admin))
    assert not engine.failed and engine.actual_mode() == "vector"
