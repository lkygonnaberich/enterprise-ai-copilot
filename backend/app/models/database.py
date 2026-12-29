"""每个企业独立数据库。写事务保留原先的读改写语义，推理和外部调用均在事务外。"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import Connection, MetaData, create_engine, event
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import make_url

from ..core import ROOT


def upsert(conn: Connection, table):
    return (pg_insert if conn.dialect.name == "postgresql" else sqlite_insert)(table)


class Database:
    def __init__(self, database_url: str, *, pg_storage: Path | None = None):
        url = make_url(database_url)
        self.retrieval = None
        self.reports = None
        self.sandbox = None
        self.mailbox = None
        self.tenant = "demo"
        self.dialect = url.get_backend_name()
        if self.dialect == "postgresql":
            if (
                url.drivername not in {"postgresql", "postgresql+psycopg"}
                or url.host not in {"127.0.0.1", "localhost", "::1"}
                or not url.username
                or not url.password
                or url.query
                or not url.database
            ):
                raise ValueError(
                    "PostgreSQL 演示只连接本机独立数据库，需提供账号，不接受查询参数。"
                )
            import hashlib

            key = hashlib.sha256(str((url.host, url.port, url.database)).encode()).hexdigest()[:24]
            self.storage = (pg_storage or ROOT / "runtime") / ("pg-" + key + ".assets")
            self.engine = create_engine(
                url.set(drivername="postgresql+psycopg"),
                connect_args={
                    "connect_timeout": 5,
                    "options": "-c lock_timeout=5000 -c statement_timeout=15000",
                },
                pool_pre_ping=True,
                hide_parameters=True,
            )
            return
        if (
            url.drivername != "sqlite"
            or not url.database
            or url.database == ":memory:"
            or url.query
        ):
            raise ValueError("需要本地 SQLite 文件库，或独立的本机 PostgreSQL 演示库。")
        path = Path(url.database)
        if not path.is_absolute():
            path = ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.storage = path.parent / (path.name + ".assets")
        self.engine = create_engine(
            url.set(database=str(path)),
            connect_args={"check_same_thread": False, "timeout": 5},
            hide_parameters=True,
        )

        @event.listens_for(self.engine, "connect")
        def configure(dbapi_connection, _):
            dbapi_connection.isolation_level = None
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
            dbapi_connection.execute("PRAGMA busy_timeout=5000")

    def migrate(self, revision: str = "head", *, downgrade: bool = False) -> None:
        config = AlembicConfig()
        # Alembic 通过 ConfigParser 读取目录，路径里的百分号必须按字面量传入。
        location = str(ROOT / "backend" / "migrations")
        config.set_main_option("script_location", location.replace("%", "%%"))
        if self.dialect == "sqlite":
            with self.engine.connect() as conn:
                conn.exec_driver_sql("PRAGMA journal_mode=WAL")
                conn.commit()
        with self.write() as conn:
            if self.dialect == "postgresql" and conn.dialect.server_version_info < (16,):
                raise ValueError("PostgreSQL 需支持 IS JSON，请用 17 版。")
            config.attributes["connection"] = conn
            if revision == "base" or downgrade:
                command.downgrade(config, revision)
            else:
                command.upgrade(config, revision)
        self.reflect()

    def reflect(self) -> None:
        meta = MetaData()
        meta.reflect(self.engine)
        self.tables = meta.tables

    @contextmanager
    def read(self) -> Iterator[Connection]:
        with self.engine.connect() as conn:
            conn.exec_driver_sql(
                "BEGIN"
                if self.dialect == "sqlite"
                else "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
            )
            yield conn

    @contextmanager
    def write(self) -> Iterator[Connection]:
        with self.engine.connect() as conn:
            if self.dialect == "sqlite":
                conn.exec_driver_sql("BEGIN IMMEDIATE")
            else:
                # 按数据库串行化短写事务。锁随事务释放，允许快照读和其他企业并行。
                conn.exec_driver_sql("SELECT pg_advisory_xact_lock(842930521)")
            yield conn
            conn.commit()

    def close(self) -> None:
        self.engine.dispose()
