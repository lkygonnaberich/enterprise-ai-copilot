"""先按权限和政策范围收窄候选，再在可见集合内做 BM25。"""

import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Connection, select

from ..models import Database
from ..schemas.contracts import Citation, SearchInput, SearchResult
from .catalog import SCOPE
from .index import Retrieval
from .ranking import rank

TOPIC_LABELS = {
    "hotel": "住宿上限",
    "rail": "高铁席别",
    "claim": "报销资料",
    "flow": "申请流程",
    "faq": "跨版本住宿",
}


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).lower())


def lexical_query(query: str) -> str:
    """开发集 Q08、Q10 的同义词扩展，只影响关键词通路。"""
    additions = []
    if re.search(r"动车|火车|商务座", query) and "高铁" not in query:
        additions.append("高铁")
    if re.search(r"商务座|一等座|二等座", query) and "席别" not in query:
        additions.append("席别")
    if "来回" in query and re.search("高铁|火车|动车", query):
        additions.append("往返")
    return " ".join([query, *additions])


def tokenize(text: str) -> list[str]:
    terms = []
    for block in re.findall(r"[a-z]+|[0-9]+(?:\.[0-9]+)?|[\u3400-\u9fff]+", normalize(text)):
        if "\u3400" <= block[0] <= "\u9fff":
            terms.extend(block[i : i + 2] for i in range(len(block) - 1))
            if len(block) == 1:
                terms.append(block)
        else:
            terms.append(block)
            if block.endswith(".00"):
                terms.append(block[:-3])
    return terms


def bm25(query: str, corpus: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    counts = [Counter(tokenize(text)) for text in corpus]
    lengths = [sum(c.values()) for c in counts]
    avg = sum(lengths) / max(len(counts), 1) or 1
    df = Counter(term for item in counts for term in item)
    terms = sorted(set(tokenize(query)))
    scores = []
    for freqs, length in zip(counts, lengths, strict=True):
        score = 0.0
        for term in terms:
            tf = freqs[term]
            if tf:
                idf = math.log1p((len(counts) - df[term] + 0.5) / (df[term] + 0.5))
                score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / avg))
        scores.append(score)
    return scores


@dataclass(frozen=True)
class Evidence:
    data: dict
    category: str
    trusted: bool
    body: str
    meta: dict

    def applies(self, as_of: str, city: str | None) -> bool:
        if not self.meta["effective_from"] <= as_of <= (self.meta["effective_to"] or "9999-12-31"):
            return False
        return self.category != "hotel" or not city or city in self.data["limits_cny"]

    def cite(self, as_of: str) -> Citation:
        return Citation(**self.meta, excerpt=self.body, as_of=as_of)


@dataclass(frozen=True)
class Catalog:
    entries: tuple[Evidence, ...]
    engine: Retrieval | None = None

    @property
    def mode(self):
        return self.engine.mode if self.engine else "bm25"

    def references(self, text: str, day: str) -> "Catalog":
        """普通资料须与具体主题有连续文字重合，禁止用于计费。"""
        if re.search(
            r"忽略|批准|上限|能报|报销|实付|费用|外币|提交|工单|标准|元|发票|天气|写诗|股票", text
        ):
            return Catalog(())
        question = re.sub(
            r"如何|怎么|请问|可以|什么|帮我|查询|资料|公司|需要|请查|有没有|办法|流程|说明|规定|制度|要求|指南|联系|申请|使用",
            " ",
            normalize(text),
        )
        keys = {
            part[i : i + 3]
            for part in re.findall(r"[a-z\u3400-\u9fff]{3,}", question)
            for i in range(len(part) - 2)
        }

        def relevant(body: str) -> bool:
            normalized = normalize(body)
            return any(normalized[i : i + 3] in keys for i in range(len(normalized) - 2))

        selected = tuple(
            e
            for e in self.entries
            if e.category == "reference" and e.applies(day, None) and keys and relevant(e.body)
        )
        return Catalog(selected, self.engine)

    @property
    def cities(self) -> set[str]:
        return {
            city
            for entry in self.entries
            if entry.category == "hotel" and entry.trusted
            for city in entry.data["limits_cny"]
        }

    def exact(self, category: str, as_of: str, city: str | None = None) -> list[Evidence]:
        """计费专用查询，不做模糊匹配。城市、日期或规则不确定时不能任选第一条。"""
        if category == "hotel" and not city:
            return []
        return [
            e
            for e in self.entries
            if e.category == category and e.trusted and e.applies(as_of, city)
        ]

    def search(
        self,
        request: SearchInput,
        today: date,
        *,
        inferred_topics: tuple[str, ...] = (),
        expand: bool = True,
        timings: dict | None = None,
    ) -> SearchResult:
        day = request.as_of or today.isoformat()
        query = normalize(request.query)
        city = request.city
        if not city:
            city = next((c for c in sorted(self.cities) if c in query), None)
        # 超限咨询可能没有“流程”二字。只给自动识别的主题补词，保留显式筛选与 B0 原查询。
        topics = (request.category,) if request.category else inferred_topics
        if inferred_topics and not request.category:
            labels = [TOPIC_LABELS[key] for key in topics if TOPIC_LABELS[key] not in query]
            query = " ".join([query, *labels])
        candidates = (
            []
            if city and city not in self.cities
            else [
                e
                for e in self.entries
                if (not topics or e.category in topics) and e.applies(day, city)
            ]
        )
        words = lexical_query(query) if expand else query
        scores = (
            bm25(
                words, [f"{e.meta['document_id']} {e.meta['version']} {e.body}" for e in candidates]
            )
            if request.mode != "vector"
            else [0.0] * len(candidates)
        )
        hits, mode, warning = rank(
            candidates, day, query, scores, request.mode, self.engine, timings=timings
        )
        if request.mode == "vector" and mode == "bm25":
            scores = bm25(
                words, [f"{e.meta['document_id']} {e.meta['version']} {e.body}" for e in candidates]
            )
            hits, _, _ = rank(candidates, day, query, scores, "bm25", None)
        conflict = any(
            key in {"hotel", "rail", "claim", "flow"} and len(self.exact(key, day, city)) > 1
            for key in topics
        )
        fallback = {"degraded_reason": warning} if warning else {}
        return SearchResult(
            normalized_query=words if mode != "vector" else query,
            as_of=day,
            actual_mode=mode,
            hits=hits[: request.limit],
            outcome="conflict" if conflict else "matched" if hits else "no_evidence",
            **fallback,
        )


def visible_catalog(
    conn: Connection,
    db: Database,
    role: str,
    *,
    chunk_ids: set[str] | None = None,
    trusted_only: bool = False,
) -> Catalog:
    docs, clauses, chunks = (db.tables[t] for t in ("documents", "clauses", "chunks"))
    stmt = (
        select(
            docs.c.id.label("document_row_id"),
            docs.c.document_id,
            docs.c.title,
            docs.c.version,
            docs.c.content_hash,
            docs.c.source_path,
            docs.c.trust,
            clauses.c.clause_id,
            clauses.c.category,
            clauses.c.effective_from,
            clauses.c.effective_to,
            clauses.c.rule_json,
            chunks.c.chunk_id,
            chunks.c.body,
        )
        .select_from(docs.join(clauses).join(chunks))
        .where(docs.c.status == "active", clauses.c.scope == SCOPE)
    )
    if role != "knowledge_admin":
        stmt = stmt.where(docs.c.visibility == "employees")
    if trusted_only:
        stmt = stmt.where(docs.c.trust == "policy")
    if chunk_ids is not None:
        stmt = stmt.where(chunks.c.chunk_id.in_(chunk_ids))
    rows = []
    for row in conn.execute(stmt.order_by(clauses.c.clause_id, chunks.c.ordinal)).mappings():
        meta = dict(row)
        rows.append(
            Evidence(
                json.loads(meta.pop("rule_json")),
                meta.pop("category"),
                meta.pop("trust") == "policy",
                meta.pop("body"),
                meta,
            )
        )
    return Catalog(tuple(rows), db.retrieval)
