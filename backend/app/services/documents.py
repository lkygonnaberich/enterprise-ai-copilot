"""参考资料版本切换。先准备新版本，最后在同一事务切换可见性。"""

import hashlib
from pathlib import Path

from sqlalchemy import func, select, update

from ..core import Problem, not_found, stamp, uid
from ..models import Database
from ..models.database import upsert
from ..rag.catalog import _clause
from ..rag.uploads import Metadata, ParseFailure, parse_sections
from ..schemas.contracts import Document

LEXICAL_VERSION = "zh-bigram-v1"


def conflict(message: str) -> Problem:
    return Problem(409, "VERSION_CONFLICT", message)


def documents(db: Database, admin: bool, identifier: str | None = None) -> list[Document]:
    docs, clauses, uploads, builds = (
        db.tables[t] for t in ("documents", "clauses", "uploads", "index_builds")
    )
    stmt = (
        select(
            docs,
            func.count(clauses.c.clause_id).label("clause_count"),
            func.coalesce(uploads.c.effective_from, func.min(clauses.c.effective_from)).label(
                "start"
            ),
            func.coalesce(uploads.c.effective_to, func.max(clauses.c.effective_to)).label("end"),
        )
        .select_from(
            docs.outerjoin(clauses).outerjoin(uploads, docs.c.id == uploads.c.document_row_id)
        )
        .group_by(docs.c.id, uploads.c.effective_from, uploads.c.effective_to, uploads.c.created_at)
        .order_by(uploads.c.created_at.desc().nulls_last(), docs.c.document_id.desc(), docs.c.version.desc())
    )
    if not admin:
        stmt = stmt.where(docs.c.visibility == "employees", docs.c.status == "active")
    if identifier:
        stmt = stmt.where(docs.c.id == identifier)
    items = []
    with db.read() as conn:
        version = db.retrieval.version if db.retrieval else None
        active = {}
        if version:
            active = {
                v["document_row_id"]: v
                for v in conn.execute(
                    select(builds).where(
                        builds.c.backend == "chroma", builds.c.index_version == version
                    )
                ).mappings()
            }
        for row in conn.execute(stmt).mappings():
            info = {
                key: row[key]
                for key in (
                    "document_id",
                    "title",
                    "version",
                    "trust",
                    "visibility",
                    "status",
                    "clause_count",
                )
            }
            status = {
                "processing": "building",
                "inactive": "disabled",
                "active": "ready",
                "failed": "failed",
            }[row["status"]]
            detail = {"index_version": LEXICAL_VERSION}
            if admin:
                detail["can_update"] = (
                    row["status"] == "active"
                    and row["trust"] == "reference"
                    and row["source_path"].startswith("uploads/")
                )
            error = row["last_error"]
            if row["start"]:
                detail.update(effective_from=row["start"], effective_to=row["end"])
            if version and row["status"] in ("active", "processing"):
                index = active.get(row["id"])
                if index and index["status"] != "retired":
                    status = index["status"]
                    error = error or index["last_error"]
                    detail.update(
                        index_version=version,
                        index_model=index["model"],
                        dimension=index["dimension"],
                    )
                else:
                    status = "building"
            if error and admin:
                detail["last_error"] = error
            items.append(Document(document_row_id=row["id"], index_status=status, **info, **detail))
    return items


def get_document(db: Database, identifier: str) -> Document:
    data = documents(db, True, identifier)
    if not data:
        raise not_found()
    return data[0]


def _retire(conn, db: Database, identifier: str):
    docs, builds = db.tables["documents"], db.tables["index_builds"]
    conn.execute(update(docs).where(docs.c.id == identifier).values(status="inactive"))
    conn.execute(
        update(builds).where(builds.c.document_row_id == identifier).values(status="retired")
    )


def deactivate(db: Database, identifier: str) -> Document:
    docs = db.tables["documents"]
    with db.write() as conn:
        status = conn.scalar(select(docs.c.status).where(docs.c.id == identifier))
        if status is None:
            raise not_found()
        if status == "processing":
            raise conflict("资料还在处理中，请稍后再试。")
        if status != "inactive":
            _retire(conn, db, identifier)
    if db.retrieval and db.retrieval.version:
        db.retrieval.release(identifier)
    return get_document(db, identifier)


def recover_documents(db: Database):
    docs, builds = db.tables["documents"], db.tables["index_builds"]
    with db.write() as conn:
        conn.execute(
            update(docs)
            .where(docs.c.status == "processing")
            .values(status="failed", last_error="处理时服务中断，请核实文件并上传新版本。")
        )
        conn.execute(
            update(builds)
            .where(builds.c.status == "building")
            .values(status="failed", last_error="索引构建中断，请重建。")
        )


def mark_lexical(conn, db: Database, identifier: str):
    table = db.tables["index_builds"]
    conn.execute(
        upsert(conn, table)
        .values(
            document_row_id=identifier,
            backend="bm25",
            index_version=LEXICAL_VERSION,
            status="ready",
        )
        .on_conflict_do_update(
            index_elements=["document_row_id", "backend", "index_version"],
            set_={"status": "ready", "last_error": None},
        )
    )


def index_document(db: Database, identifier: str, *, force: bool = False) -> bool:
    docs, clauses, chunks = (db.tables[t] for t in ("documents", "clauses", "chunks"))
    with db.read() as conn:
        status = conn.scalar(select(docs.c.status).where(docs.c.id == identifier))
        if status is None:
            raise not_found()
        if status != "active" and (force or status != "processing"):
            raise conflict("只能重建启用中的版本。")
        rows = (
            conn.execute(
                select(chunks)
                .join(clauses)
                .where(clauses.c.document_row_id == identifier)
                .order_by(chunks.c.chunk_id)
            )
            .mappings()
            .all()
        )
    if not rows or any(
        hashlib.sha256(r["body"].encode()).hexdigest() != r["content_hash"] for r in rows
    ):
        raise conflict("分块内容缺失或校验失败，请核查资料。")
    with db.write() as conn:
        if conn.scalar(select(docs.c.status).where(docs.c.id == identifier)) != status:
            raise conflict("版本已变化，请刷新。")
        mark_lexical(conn, db, identifier)
    if db.retrieval and db.retrieval.version:
        return db.retrieval.index(db, identifier, rows, force=force)
    return True


def _reserve(db: Database, meta: Metadata, checksum: str, ext: str) -> tuple[str, bool]:
    docs, uploads = db.tables["documents"], db.tables["uploads"]
    with db.write() as conn:
        old = (
            conn.execute(
                select(
                    docs, uploads.c.replaces_id, uploads.c.effective_from, uploads.c.effective_to
                )
                .outerjoin(uploads, docs.c.id == uploads.c.document_row_id)
                .where(docs.c.content_hash == checksum)
            )
            .mappings()
            .first()
        )
        if old:
            if old["trust"] != "reference" or any(
                old[k] != v for k, v in meta.model_dump().items()
            ):
                raise conflict("相同内容已有其他版本或权限，请核对已有记录。")
            return old["id"], False
        logical = uid("REF")
        if meta.replaces_id:
            previous = (
                conn.execute(select(docs).where(docs.c.id == meta.replaces_id)).mappings().first()
            )
            if not previous:
                raise not_found()
            if (
                previous["trust"] != "reference"
                or previous["status"] != "active"
                or not previous["source_path"].startswith("uploads/")
            ):
                raise conflict("只能更新当前启用的上传资料，受控规则须走独立审校。")
            logical = previous["document_id"]
            if conn.scalar(
                select(docs.c.id).where(
                    docs.c.document_id == logical, docs.c.version == meta.version
                )
            ):
                raise conflict("版本已存在，请指定新版本号。")
        doc = uid("file")
        conn.execute(
            docs.insert().values(
                id=doc,
                document_id=logical,
                version=meta.version,
                title=meta.title,
                visibility=meta.visibility,
                trust="reference",
                status="processing",
                source_path=f"uploads/{doc}{ext}",
                content_hash=checksum,
            )
        )
        conn.execute(
            uploads.insert().values(
                document_row_id=doc,
                replaces_id=meta.replaces_id,
                effective_from=meta.effective_from,
                effective_to=meta.effective_to,
                created_at=stamp(),
            )
        )
    return doc, True


def _save_original(root: Path, doc: str, ext: str, blob: bytes):
    directory = root / "uploads"
    if root.is_symlink() or directory.is_symlink():
        raise ParseFailure("存储目录不符合要求。")
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    with (directory / (doc + ext)).open("xb") as out:
        out.write(blob)


def publish(db: Database, meta: Metadata, blob: bytes, ext: str) -> tuple[Document, bool]:
    doc, created = _reserve(db, meta, hashlib.sha256(blob).hexdigest(), ext)
    if not created:
        return get_document(db, doc), False
    docs = db.tables["documents"]
    try:
        sections = parse_sections(blob, ext, meta.title)
        _save_original(db.storage, doc, ext, blob)
        with db.write() as conn:
            for i, (heading, blocks) in enumerate(sections, 1):
                clause = f"{doc}-{i}"
                _clause(
                    conn,
                    db,
                    doc,
                    clause,
                    "reference",
                    meta.model_dump(),
                    [
                        (f"{clause}-{j}", f"【参考资料】{heading}\n{text}")
                        for j, text in enumerate(blocks, 1)
                    ],
                )
        if not index_document(db, doc):
            raise ParseFailure("增强索引构建失败，旧版本仍可使用。")
        with db.write() as conn:
            if meta.replaces_id:
                if (
                    conn.scalar(select(docs.c.status).where(docs.c.id == meta.replaces_id))
                    != "active"
                ):
                    raise ParseFailure("原版本已变化，未切换到新资料。")
                _retire(conn, db, meta.replaces_id)
            conn.execute(update(docs).where(docs.c.id == doc).values(status="active"))
        if meta.replaces_id and db.retrieval and db.retrieval.version:
            db.retrieval.release(meta.replaces_id)
    except (ParseFailure, OSError, Problem) as exc:
        error = (
            str(exc) if isinstance(exc, ParseFailure) else "保存或建立索引失败，请检查本地存储。"
        )
        with db.write() as conn:
            conn.execute(
                update(docs).where(docs.c.id == doc).values(status="failed", last_error=error)
            )
        if db.retrieval and db.retrieval.version:
            db.retrieval.release(doc)
    return get_document(db, doc), True
