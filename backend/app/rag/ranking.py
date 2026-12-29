"""每路先按版本化条款去重再融合。分数只描述排序，不代表正确率。"""

import math
from time import perf_counter

from ..schemas.contracts import SearchHit
from .index import IndexUnavailable, Retrieval

DEPTH = 10
RRF_OFFSET = 60


def rank(
    candidates,
    day: str,
    query: str,
    lexical: list[float],
    mode: str,
    engine: Retrieval | None,
    depth: int = DEPTH,
    timings: dict | None = None,
) -> tuple[list[SearchHit], str, str | None]:
    docs = {e.meta["chunk_id"]: e for e in candidates}
    warning = None
    order = {}
    scores = {}

    def route(name, pairs):
        seen = set()
        for key, score in pairs:
            item = docs[key]
            clause = tuple(item.meta[k] for k in ("document_id", "version", "clause_id"))
            if clause in seen:
                continue
            seen.add(clause)
            pos = len(seen)
            order.setdefault(clause, key)
            detail = scores.setdefault(clause, {})
            detail[name] = round(score, 8)
            detail[name + "_rank"] = pos
            if pos == depth:
                break

    if mode != "bm25":
        try:
            if not engine or engine.embedding != "ready":
                raise IndexUnavailable
            pair = engine.vector(query, list(docs))
            if any(key not in docs or not math.isfinite(score) for key, score in pair):
                raise IndexUnavailable
            route("vector", pair)
        except IndexUnavailable:
            warning = "向量检索不可用或索引未就绪，已使用 BM25。"
            mode = "bm25"
    if mode != "vector":
        pairs = sorted(
            ((e.meta["chunk_id"], v) for e, v in zip(candidates, lexical, strict=True) if v > 0),
            key=lambda x: (-x[1], x[0]),
        )
        route("bm25", pairs)
    ranked = list(order)
    if mode in ("hybrid", "rerank"):
        for detail in scores.values():
            detail["rrf"] = round(
                sum(
                    1 / (RRF_OFFSET + detail[route_name + "_rank"])
                    for route_name in ("bm25", "vector")
                    if route_name in detail
                ),
                10,
            )
        ranked.sort(key=lambda k: (-scores[k]["rrf"], k))
        ranked = ranked[:depth]
        if mode == "rerank":
            try:
                if engine.rerank != "ready":
                    raise IndexUnavailable
                started = perf_counter()
                values = engine.rerank_scores(query, [docs[order[k]].body for k in ranked])
                if timings is not None:
                    timings["rerank_ms"] = round((perf_counter() - started) * 1000, 3)
                if len(values) != len(ranked) or not all(math.isfinite(v) for v in values):
                    raise IndexUnavailable
                for k, value in zip(ranked, values, strict=True):
                    scores[k]["rerank"] = round(value, 8)
                ranked.sort(key=lambda k: -scores[k]["rerank"])
            except IndexUnavailable:
                warning = "重排不可用，已保留两路融合结果。"
                mode = "hybrid"
    return (
        [
            SearchHit(rank=i, citation=docs[order[k]].cite(day), scores=scores[k])
            for i, k in enumerate(ranked, 1)
        ],
        mode,
        warning,
    )
