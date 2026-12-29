"""演示企业由服务端固定配置。只有本地登录会选择企业，后续请求不得指定库或路径。"""

from contextlib import ExitStack
from pathlib import Path
from threading import Lock

from sqlalchemy import select
from sqlalchemy.engine import make_url

from ..api.audit import import_reports
from ..core import ROOT, Config
from ..models import Database
from ..providers.sandbox import LocalSandbox
from ..rag.catalog import seed
from ..rag.index import Retrieval
from ..schemas.collaboration import Tenant
from .documents import index_document, recover_documents
from .mailbox import MailboxSignals
from .report_cache import ReportCache
from .runs import recover


def databases(cfg: Config) -> dict[str, str]:
    first = make_url(cfg.database_url)
    if first.drivername == "sqlite":
        if not first.database or first.database == ":memory:" or cfg.branch_database_url:
            raise ValueError("SQLite 模式自动分配第二个企业库，请勿单独配置。")
        primary = (ROOT / Path(first.database)).absolute()
        branch = primary.with_name(primary.name + ".branch.sqlite3")
        if branch.is_symlink() or (
            branch.exists() and primary.exists() and primary.samefile(branch)
        ):
            raise ValueError("两家企业不能共用同一数据库文件。")
        return {"demo": cfg.database_url, "branch": str(first.set(database=str(branch)))}
    if not cfg.branch_database_url:
        raise ValueError("需同时提供两个独立的 PostgreSQL 数据库。")
    second = make_url(cfg.branch_database_url)
    if (
        first.get_backend_name() != "postgresql"
        or second.get_backend_name() != "postgresql"
        or first.database == second.database
        or first.username == second.username
    ):
        raise ValueError("请为每家企业提供独立的 PostgreSQL 库和账号。")
    return {"demo": cfg.database_url, "branch": cfg.branch_database_url}


def bind_database(db: Database, tenant: Tenant):
    with db.write() as conn:
        identity = db.tables["tenant_identity"]
        bound = conn.scalar(select(identity.c.tenant))
        if bound is None:
            if tenant != "demo" and conn.scalar(select(db.tables["users"].c.id).limit(1)):
                raise ValueError("不能将已有的未归属数据绑定到第二家企业。")
            conn.execute(identity.insert().values(singleton=1, tenant=tenant))
        elif bound != tenant:
            raise ValueError("数据库的企业归属与配置不一致。")
    db.tenant = tenant


class Tenants:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.urls = databases(cfg)
        self._active: dict[str, Database] = {}
        self._resources = ExitStack()
        self._locks = {name: Lock() for name in self.urls}

    def get(self, tenant: Tenant) -> Database:
        with self._locks[tenant]:
            if tenant in self._active:
                return self._active[tenant]
            with ExitStack() as session:
                db = Database(self.urls[tenant], pg_storage=self.cfg.pg_storage)
                session.callback(db.close)
                db.migrate()
                bind_database(db, tenant)
                db.mailbox = MailboxSignals()
                db.sandbox = LocalSandbox(db)
                seed(db, self.cfg.knowledge)
                recover_documents(db)
                import_reports(db, self.cfg.reports)
                if self.cfg.redis_url:
                    db.reports = ReportCache(db, self.cfg.redis_url)
                    session.callback(db.reports.close)
                recover(db)
                engine = db.retrieval = Retrieval(self.cfg, db)
                session.callback(engine.close)
                if engine.version:
                    with db.read() as conn:
                        ids = (
                            conn.exec_driver_sql(
                                "SELECT id FROM documents WHERE status='active' ORDER BY id"
                            )
                            .scalars()
                            .all()
                        )
                    for identifier in ids:
                        index_document(db, identifier)
                self._resources.enter_context(session.pop_all())
                self._active[tenant] = db
                return db

    def close(self):
        self._resources.close()
        self._active.clear()
