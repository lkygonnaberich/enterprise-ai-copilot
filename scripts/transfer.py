"""停服迁移单个企业。连接参数取自本机 services.py 配置，命令行只输入方向、企业和文件。"""

import argparse
from pathlib import Path

from sqlalchemy import inspect

from backend.app.models import Database
from backend.app.models.transfer import copy_snapshot, sqlite_copy
from scripts.services import local_settings, urls


def transfer(config, direction, tenant, path):
    uri = urls(config)["DATABASE_URL" if tenant == "demo" else "BRANCH_DATABASE_URL"]
    pg = Database(uri)
    try:
        if direction == "to-postgres":
            if inspect(pg.engine).get_table_names():
                pg.reflect()
            else:
                pg.migrate()
            with sqlite_copy(path, tenant) as source:
                return copy_snapshot(source, pg, tenant)
        pg.reflect()
        if (
            path.exists()
            or path.is_symlink()
            or any(
                Path(str(path) + suffix).exists()
                for suffix in (".assets", "-shm", "-wal")
            )
        ):
            raise ValueError("请选择全新的 SQLite 文件名及附件目录。")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch(mode=0o600, exist_ok=False)
        db = Database("sqlite:///" + str(path.absolute()))
        try:
            db.migrate()
            return copy_snapshot(pg, db, tenant)
        finally:
            db.close()
    finally:
        pg.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("direction", choices=["to-postgres", "to-sqlite"])
    p.add_argument("--tenant", choices=["demo", "branch"], required=True)
    p.add_argument("--sqlite", type=Path, required=True)
    args = p.parse_args()
    try:
        result = transfer(
            local_settings(False, 15432, 16379),
            args.direction,
            args.tenant,
            args.sqlite,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print(
        f"已核对 {sum(result['tables'].values())} 行、{result['files']} 份原件。请从目标库复测，保持原库备份。"
    )
