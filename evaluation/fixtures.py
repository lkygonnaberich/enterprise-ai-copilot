"""在临时副本中生成重叠有效期，原始语料与用户数据库均只读。"""

import json
import shutil
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.app.core import ROOT, Config, digest
from backend.tests.conftest import connect

from .dataset import Case


def overlap(source: Path) -> dict:
    values = json.loads((source / "policies.json").read_text(encoding="utf-8"))
    old = values["TRAVEL-v2.0-12"]
    old["effective_to"] = "2026-12-31"
    old["content_hash"] = digest({k: v for k, v in old.items() if k != "content_hash"})
    return values


class Fixtures:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.clients = {}
        self.clocks = {}
        self.directory = TemporaryDirectory()
        self.root = Path(self.directory.name)

    def __enter__(self):
        return self

    def get(self, item: Case):
        key = item.snapshot
        self.clocks[key] = datetime.fromisoformat(item.reference_time)
        if key not in self.clients:
            source = ROOT / "knowledge"
            if key == "overlap":
                other = self.root / key
                shutil.copytree(source, other)
                (other / "policies.json").write_text(
                    json.dumps(overlap(source), ensure_ascii=False), encoding="utf-8"
                )
                source = other
            cfg = replace(
                self.cfg,
                branch_database_url="",
                redis_url="",
                database_url="sqlite:///" + str(self.root / (key + ".sqlite")),
                demo_auth=True,
                mode="demo",
                knowledge=source,
                clock=lambda: self.clocks[key],
            )
            self.clients[key] = connect(cfg).__enter__()
        return self.clients[key]

    def __exit__(self, *args):
        try:
            for client in self.clients.values():
                client.__exit__(*args)
        finally:
            self.directory.cleanup()
