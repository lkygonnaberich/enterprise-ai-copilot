"""可信 JSON 由仓库维护。Markdown 只进入参考区，没有计费或工具调用权限。"""

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field, model_validator
from sqlalchemy import Connection, select

from ..core import digest, encode
from ..models import Database
from ..models.database import upsert
from ..schemas.contracts import Day, Id, Model, Price

CATEGORIES = {"TRAVEL": "hotel", "RAIL": "rail", "CLAIM": "claim", "FLOW": "flow", "FAQ": "faq"}
SCOPE = "domestic_single_employee"


class Source(Model):
    label: Literal["模拟制度"]
    document_id: Literal["TRAVEL", "RAIL", "CLAIM", "FLOW", "FAQ"]
    version: Id
    clause_id: Id
    chunk_id: Id
    effective_from: Day
    effective_to: Day | None
    source_path: str
    scope: Literal["domestic_single_employee"]
    title: str
    text: str
    content_hash: str
    limits_cny: dict[str, Price] | None = None
    eligible_seat: Literal["second"] | None = None
    other_seats: Literal["manual"] | None = None
    materials: dict[str, list[str]] | None = None
    routes: dict[str, str] | None = None
    reference_only: bool = False

    @model_validator(mode="after")
    def validate_source(self):
        start = date.fromisoformat(self.effective_from)
        if self.effective_to and date.fromisoformat(self.effective_to) < start:
            raise ValueError("制度有效期倒置")
        required = {
            "TRAVEL": self.limits_cny,
            "RAIL": self.eligible_seat,
            "CLAIM": self.materials,
            "FLOW": self.routes,
            "FAQ": self.reference_only,
        }
        if not required[self.document_id]:
            raise ValueError("缺少制度字段")
        if self.materials and not all(
            self.materials.get(k) for k in ("hotel", "rail", "exception")
        ):
            raise ValueError("材料清单不完整")
        if self.routes and self.routes != {
            "standard": "pending_review",
            "exception": "pending_manual_review",
        }:
            raise ValueError("工单状态越界")
        return self


def parse_policies(path: Path) -> list[Source]:
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("制度 JSON 存在重复键")
        return obj

    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    sources = []
    for key, raw in data.items():
        source = Source.model_validate(raw)
        if (
            source.clause_id != key
            or source.source_path != f"knowledge/policies.json#/{key}"
            or source.content_hash != digest({k: v for k, v in raw.items() if k != "content_hash"})
        ):
            raise ValueError(f"请检查制度编号、路径或内容哈希 {key}")
        sources.append(source)
    return sources


def segments(text: str, length: int = 500, overlap: int = 70) -> list[str]:
    """长段按字滑窗。表格按行切，每块都保留表头。"""
    if not 0 <= overlap < length:
        raise ValueError("分块参数非法")
    output = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.splitlines()
        if len(lines) >= 3 and "|" in lines[0] and re.match(r"^[| \t:-]+$", lines[1]):
            header = "\n".join(lines[:2])
            table = header
            for line in lines[2:]:
                if len(table) + len(line) >= length and table != header:
                    output.append(table)
                    table = header
                table += "\n" + line
            output.append(table)
        elif block.strip():
            while len(block) > length:
                output.append(block[:length])
                block = block[length - overlap :]
            output.append(block)
    return output


class Note(Model):
    document_id: Id = Field(max_length=60)
    version: Id = Field(max_length=30)
    title: str = Field(min_length=1)
    effective_from: Day
    effective_to: Day | None = None
    visibility: Literal["admin", "employees"] = "employees"


def parse_markdown(path: Path) -> tuple[Note, list[tuple[str, list[str]]]]:
    text = path.read_text(encoding="utf-8-sig")
    match = re.fullmatch(r"---\n(.+?)\n---\n(.+)", text, re.S)
    if not match:
        raise ValueError("Markdown 缺少元数据或正文")
    note = Note.model_validate(yaml.load(match[1], Loader=yaml.BaseLoader))
    start = date.fromisoformat(note.effective_from)
    if note.effective_to and date.fromisoformat(note.effective_to) < start:
        raise ValueError("参考资料日期倒置")
    parts = re.split(r"^#{1,6}\s+(.+)$", match[2], flags=re.M)
    sections = [(note.title, parts[0]), *zip(parts[1::2], parts[2::2], strict=True)]
    parsed = [(header, segments(body)) for header, body in sections if body.strip()]
    if not parsed:
        raise ValueError("空参考资料")
    return note, parsed


def _add_document(conn: Connection, db: Database, values: dict) -> bool:
    docs = db.tables["documents"]
    existing = conn.execute(
        select(docs.c.content_hash).where(
            docs.c.document_id == values["document_id"], docs.c.version == values["version"]
        )
    ).scalar_one_or_none()
    if existing and existing != values["content_hash"]:
        raise ValueError("相同制度版本不能覆盖，请新增版本。")
    if existing or conn.scalar(
        select(docs.c.id).where(docs.c.content_hash == values["content_hash"])
    ):
        return False
    conn.execute(docs.insert().values(**values, status="active"))
    return True


def _clause(
    conn: Connection,
    db: Database,
    doc: str,
    clause: str,
    category: str,
    rule: dict,
    blocks: list[tuple[str, str]],
) -> None:
    conn.execute(
        db.tables["clauses"]
        .insert()
        .values(
            clause_id=clause,
            document_row_id=doc,
            category=category,
            scope=SCOPE,
            effective_from=rule["effective_from"],
            effective_to=rule.get("effective_to"),
            rule_json=encode(rule),
        )
    )
    for index, (key, body) in enumerate(blocks, 1):
        conn.execute(
            db.tables["chunks"]
            .insert()
            .values(
                chunk_id=key,
                clause_id=clause,
                ordinal=index,
                body=body,
                content_hash=hashlib.sha256(body.encode()).hexdigest(),
            )
        )


def seed(db: Database, knowledge: Path) -> None:
    sources = parse_policies(knowledge / "policies.json")
    with db.write() as conn:
        for key, alias, role in [
            ("emp_demo", "demo_employee", "employee"),
            ("admin_demo", "demo_admin", "knowledge_admin"),
        ]:
            conn.execute(
                upsert(conn, db.tables["users"])
                .values(id=key, alias=alias, role=role)
                .on_conflict_do_nothing()
            )
        for src in sources:
            doc = f"doc_{src.document_id}_{src.version}"
            if not _add_document(
                conn,
                db,
                dict(
                    id=doc,
                    document_id=src.document_id,
                    version=src.version,
                    title=src.title,
                    visibility="employees",
                    trust="reference" if src.reference_only else "policy",
                    source_path=src.source_path,
                    content_hash=src.content_hash,
                ),
            ):
                continue
            body = f"【模拟制度】{src.title}\n{src.text}"
            if src.limits_cny:
                body += "\n" + "，".join(
                    f"{city} {value} 元/晚" for city, value in src.limits_cny.items()
                )
            _clause(
                conn,
                db,
                doc,
                src.clause_id,
                CATEGORIES[src.document_id],
                src.model_dump(exclude_unset=True),
                [(src.chunk_id, body)],
            )
        for path in sorted((knowledge / "reference").glob("*.md")):
            if (
                path.is_symlink()
                or not path.resolve().is_relative_to(knowledge.resolve())
                or path.stat().st_size > 1024**2
            ):
                raise ValueError("资料文件超出本地导入范围")
            note, sections = parse_markdown(path)
            if note.document_id in CATEGORIES:
                raise ValueError("参考资料不得复用受控制度编号")
            doc = f"ref_{note.document_id}_{note.version}"
            if not _add_document(
                conn,
                db,
                dict(
                    id=doc,
                    document_id=note.document_id,
                    version=note.version,
                    title=note.title,
                    visibility=note.visibility,
                    trust="reference",
                    source_path=f"knowledge/reference/{path.name}",
                    content_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
                ),
            ):
                continue
            for i, (header, blocks) in enumerate(sections, 1):
                clause = f"{doc}-{i}"
                _clause(
                    conn,
                    db,
                    doc,
                    clause,
                    "faq",
                    note.model_dump(),
                    [
                        (f"{clause}-{j}", f"【模拟资料】{header}\n{b}")
                        for j, b in enumerate(blocks, 1)
                    ],
                )
