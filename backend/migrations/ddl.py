"""保留历史 SQLite 快照。在 PostgreSQL 17 上等价约束 JSON 文本和分币列。"""

import re
from pathlib import Path

from sqlalchemy import Connection


def run_ddl(conn: Connection, path: Path) -> None:
    sql = path.read_text(encoding="utf-8")
    if conn.dialect.name == "postgresql":
        sql = sql.replace(") STRICT;", ");")
        sql = re.sub(r"json_valid\((\w+)\)", r"\1 IS JSON", sql)
        sql = re.sub(r"(\w+_fen) INTEGER\b", r"\1 BIGINT", sql)
    for statement in sql.split(";"):
        if statement.strip():
            conn.exec_driver_sql(statement)
