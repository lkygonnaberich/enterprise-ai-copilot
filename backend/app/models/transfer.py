"""离线搬迁演示数据。只接受空目标，不清理旧库。读取一致快照，核对完成后提交。"""

import hashlib
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import select

from ..core import digest, encode
from ..schemas.collaboration import Tenant
from .database import Database


@contextmanager
def sqlite_copy(path: Path, tenant: Tenant):
    """通过 SQLite backup 包括已提交的 WAL 数据，旧结构仅在临时副本上升级。"""
    from ..services.tenants import bind_database

    if not path.is_file() or path.is_symlink():
        raise ValueError("原 SQLite 文件不存在或为软链接。")
    path = path.resolve()
    with TemporaryDirectory() as folder:
        shadow = Path(folder) / "copy.sqlite3"
        with (
            closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(shadow)) as dst,
        ):
            if (
                src.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                or src.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("原库未通过完整性检查。")
            if not src.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='alembic_version'"
            ).fetchone():
                raise ValueError("不是受支持的应用数据库。")
            src.backup(dst)
        copy = Database("sqlite:///" + str(shadow))
        try:
            copy.migrate()
            copy.storage = path.parent / (path.name + ".assets")
            bind_database(copy, tenant)
            yield copy
        finally:
            copy.close()


def _read(conn, db: Database) -> dict[str, list[dict]]:
    snapshot = {}
    for name, table in db.tables.items():
        if name == "alembic_version":
            continue
        stmt = select(table)
        if name == "index_builds":
            # Chroma 的数据目录和索引状态不能当作关系数据搬走。由目标环境重建。
            stmt = stmt.where(table.c.backend != "chroma")
        snapshot[name] = sorted((dict(r) for r in conn.execute(stmt).mappings()), key=encode)
    return snapshot


def _stage(files: Path, source: Path, data: dict) -> int:
    count = 0
    uploads = {row["document_row_id"] for row in data["uploads"]}
    for doc in data["documents"]:
        if doc["id"] not in uploads:
            continue
        name = doc["source_path"]
        if (
            not re.fullmatch(r"uploads/file_[0-9a-f]{24}\.(?:md|txt|pdf|docx)", name)
            or Path(name).stem != doc["id"]
        ):
            raise ValueError("上传原件路径异常。")
        path = source / name
        if any(p.is_symlink() for p in (source, path.parent, path)):
            raise ValueError("原件不可使用软链接。")
        if doc["status"] == "failed" and not path.exists():
            continue
        if not path.is_file() or path.stat().st_size > 10 * 1024 * 1024:
            raise ValueError("上传原件缺失或大小异常。")
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != doc["content_hash"]:
            raise ValueError("上传原件校验不通过。")
        target = files / name
        target.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        with target.open("xb") as f:
            f.write(content)
        count += 1
    return count


def copy_snapshot(source: Database, target: Database, tenant: Tenant) -> dict:
    """在已停服的两个独立数据库间搬迁，小规模演示数据整库逐表复核。"""
    if set(source.tables) != set(target.tables) or "tenant_identity" not in source.tables:
        raise ValueError("请核对两端的表和迁移版本。")
    with source.read() as conn:
        revision = conn.scalar(select(source.tables["alembic_version"].c.version_num))
        rows = _read(conn, source)
    if rows["tenant_identity"] != [{"singleton": 1, "tenant": tenant}]:
        raise ValueError("数据库企业归属不符。")
    if any(r["status"] == "running" for r in rows["runs"]) or any(
        r["status"] == "processing" for r in rows["documents"]
    ):
        raise ValueError("仍有未完成任务，请恢复并停止写入后再搬迁。")
    expected = digest(rows)
    if target.storage.is_symlink() or target.storage.exists():
        raise ValueError("需空的目标附件目录，不能覆盖旧数据。")
    target.storage.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=target.storage.parent, prefix=".p2-stage-") as staging:
        assets = Path(staging) / "files"
        copied = _stage(assets, source.storage, rows)
        published = False
        try:
            with target.write() as conn:
                if conn.scalar(select(target.tables["alembic_version"].c.version_num)) != revision:
                    raise ValueError("数据库结构版本不同。")
                for name, table in target.tables.items():
                    if name != "alembic_version" and conn.execute(select(table).limit(1)).first():
                        raise ValueError("迁移要求空目标，不会清空已有记录。")
                for table in target.tables["users"].metadata.sorted_tables:
                    data = rows.get(table.name, [])
                    if data:
                        conn.execute(table.insert(), data)
                if digest(_read(conn, target)) != expected:
                    raise ValueError("目标逐表复核失败。")
                if copied:
                    if target.storage.exists() or target.storage.is_symlink():
                        raise ValueError("目标附件目录已改变。")
                    assets.rename(target.storage)
                    published = True
        except Exception:
            if published:
                # 提交返回异常时可能已在服务器落库，保留现场以便人工复核。
                raise RuntimeError("提交结果未知。已保留目标附件，请先核对数据库再重试。") from None
            raise
    return {
        "revision": revision,
        "tables": {k: len(v) for k, v in rows.items()},
        "files": copied,
        "digest": expected,
    }
