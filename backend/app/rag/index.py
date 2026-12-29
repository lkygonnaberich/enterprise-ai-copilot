"""当前企业的 SQL 库决定候选资格，Chroma 只存向量、块编号和内容校验值。"""

import logging
import os
import threading

from sqlalchemy import select, update

from ..core import Config, digest
from ..models import Database
from ..models.database import upsert
from ..providers.onnx import LocalEncoder

QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："
LOGGER = logging.getLogger("copilot")


class IndexUnavailable(Exception):
    pass


def generation(model: LocalEncoder) -> str:
    return (
        "zh-"
        + digest(
            [model.model_sha, model.token_sha, model.dimension, "cls-l2-512-v1", QUERY_PREFIX]
        )[:32]
    )


class Retrieval:
    def __init__(self, config: Config, db: Database):
        self.embedding = "disabled"
        self.rerank = "disabled"
        self.mode = config.retrieval_mode
        self.version = None
        self.warning = None
        self.client = None
        self.lock = threading.RLock()
        self.ready: set[str] = set()
        self.failed: set[str] = set()
        if config.embedding_backend != "none":
            self.embedding = "unavailable"
            try:
                if config.embedding_backend != "onnx" or not config.embedding_path:
                    raise ValueError("向量配置不完整")
                self._load(config, db)
            except Exception as exc:
                LOGGER.warning("embedding_init=%s", type(exc).__name__)
                self.warning = "本地向量模型或索引不可用，已使用 BM25。"
        if config.rerank_enabled:
            self.rerank = "unavailable"
            try:
                if not config.rerank_path:
                    raise ValueError("未配置重排模型")
                self.cross = LocalEncoder(config.rerank_path, reranker=True)
                self.rerank = "ready"
            except Exception as exc:
                LOGGER.warning("rerank_init=%s", type(exc).__name__)
                self.warning = self.warning or "本地重排模型不可用。"
        if self.mode != self.actual_mode():
            self.warning = self.warning or "所选检索能力未启用，已使用可用检索方式。"

    def _load(self, config: Config, db: Database):
        os.environ["ANONYMIZED_TELEMETRY"] = "False"
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        import chromadb
        from chromadb.config import Settings

        path = db.storage / "chroma"
        if path.is_symlink() or db.storage.is_symlink():
            raise ValueError("非法存储路径")
        self.encoder = LocalEncoder(config.embedding_path)
        version = generation(self.encoder)
        self.client = chromadb.PersistentClient(
            path=str(path), settings=Settings(anonymized_telemetry=False)
        )
        self.collection = self.client.get_or_create_collection(
            name=version,
            metadata={"hnsw:space": "cosine", "dimension": self.encoder.dimension},
            embedding_function=None,
        )
        if self.collection.metadata.get("dimension") != self.encoder.dimension:
            raise ValueError("索引维度不匹配")
        self.version = version
        self.embedding = "ready"

    def close(self):
        if self.client is not None:
            self.client.close()

    def actual_mode(self):
        if self.mode == "bm25" or self.embedding != "ready" or self.failed:
            return "bm25"
        if self.mode == "rerank" and self.rerank != "ready":
            return "hybrid"
        return self.mode

    def release(self, doc: str) -> None:
        """停用或失败的待发布版本不应影响其他资料的就绪状态。调用前须释放写事务。"""
        with self.lock:
            self.failed.discard(doc)

    def _store(self, db, doc, status):
        builds, docs = db.tables["index_builds"], db.tables["documents"]
        with db.write() as conn:
            if conn.scalar(select(docs.c.status).where(docs.c.id == doc)) not in (
                "active",
                "processing",
            ):
                return False
            conn.execute(
                update(builds)
                .where(
                    builds.c.document_row_id == doc,
                    builds.c.backend == "chroma",
                    builds.c.index_version != self.version,
                )
                .values(status="retired")
            )
            values = dict(
                model=self.encoder.name,
                dimension=self.encoder.dimension,
                status=status,
                last_error="向量索引构建失败，请重建。" if status == "failed" else None,
            )
            conn.execute(
                upsert(conn, builds)
                .values(document_row_id=doc, backend="chroma", index_version=self.version, **values)
                .on_conflict_do_update(
                    index_elements=["document_row_id", "backend", "index_version"], set_=values
                )
            )
        return True

    def index(self, db: Database, doc: str, rows: list, *, force: bool = False) -> bool:
        with self.lock:
            if not self._store(db, doc, "building"):
                return False
            keys = [r["chunk_id"] for r in rows]
            self.ready.difference_update(keys)
            try:
                known = {}
                if not force:
                    for start in range(0, len(keys), 250):
                        found = self.collection.get(
                            ids=keys[start : start + 250], include=["metadatas"]
                        )
                        known.update(zip(found["ids"], found["metadatas"], strict=True))
                pending = [
                    r
                    for r in rows
                    if known.get(r["chunk_id"])
                    != {"chunk_id": r["chunk_id"], "hash": r["content_hash"]}
                ]
                for start in range(0, len(pending), 8):
                    batch = pending[start : start + 8]
                    self.collection.upsert(
                        ids=[r["chunk_id"] for r in batch],
                        metadatas=[
                            {"chunk_id": r["chunk_id"], "hash": r["content_hash"]} for r in batch
                        ],
                        embeddings=self.encoder.embed([r["body"] for r in batch]),
                    )
            except Exception as exc:
                LOGGER.warning("index_build=%s", type(exc).__name__)
                if self._store(db, doc, "failed"):
                    self.failed.add(doc)
                return False
            if not self._store(db, doc, "ready"):
                return False
            self.ready.update(keys)
            self.failed.discard(doc)
            return True

    def vector(self, text: str, ids: list[str]) -> list[tuple[str, float]]:
        if not ids:
            return []
        with self.lock:
            if not self.version or not self.ready.issuperset(ids):
                raise IndexUnavailable
            try:
                embedding = self.encoder.embed([QUERY_PREFIX + text])
                results = []
                for offset in range(0, len(ids), 250):
                    allowed = ids[offset : offset + 250]
                    data = self.collection.query(
                        query_embeddings=embedding,
                        where={"chunk_id": {"$in": allowed}},
                        n_results=len(allowed),
                        include=["distances"],
                    )
                    if not set(data["ids"][0]).issubset(allowed) or not data["ids"][0]:
                        raise IndexUnavailable
                    results.extend(
                        (key, 1.0 - distance)
                        for key, distance in zip(data["ids"][0], data["distances"][0], strict=True)
                    )
                return sorted(results, key=lambda p: (-p[1], p[0]))
            except Exception as exc:
                raise IndexUnavailable from exc

    def rerank_scores(self, query: str, bodies: list[str]) -> list[float]:
        if self.rerank != "ready":
            raise IndexUnavailable
        try:
            return self.cross.score(query, bodies) if bodies else []
        except Exception as exc:
            raise IndexUnavailable from exc
