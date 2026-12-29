"""Redis 只缓存启动时核过的只读评测摘要，不参与身份、业务查询、投递和确认。"""

import hashlib
import json
from typing import Literal
from urllib.parse import urlsplit

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry
from sqlalchemy import select

from ..core import encode
from ..models import Database


def connect(url: str) -> Redis:
    u = urlsplit(url)
    if (
        u.scheme != "redis"
        or u.hostname not in {"127.0.0.1", "localhost", "::1"}
        or u.query
        or u.fragment
        or u.path not in ("", "/", "/0")
        or u.username != "reports"
        or not u.password
        or not u.port
    ):
        raise ValueError("仅支持本机的 reports 只读报告缓存账号。")
    return Redis(
        host=u.hostname,
        port=u.port,
        username=u.username,
        password=u.password,
        retry=Retry(NoBackoff(), 0),
        socket_connect_timeout=0.2,
        socket_timeout=0.2,
        socket_keepalive=True,
        protocol=2,
    )


def read_rows(db: Database) -> list[str]:
    t = db.tables["evaluations"]
    with db.read() as conn:
        return list(
            conn.scalars(select(t.c.report_json).order_by(t.c.created_at.desc(), t.c.id.desc()))
        )


class ReportCache:
    def __init__(self, db: Database, url: str):
        self.client = connect(url)
        self.db = db
        # 以已验证的 SQL 快照为锚。缓存不提供自己的信任依据，遭篡改时连反序列化也不做。
        payload = encode(read_rows(db)).encode()
        self.fingerprint = hashlib.sha256(payload).hexdigest()
        self.key = f"copilot:p2:{db.tenant}:{self.fingerprint}"

    def status(self) -> Literal["ready", "unavailable"]:
        try:
            return "ready" if self.client.ping() else "unavailable"
        except RedisError:
            return "unavailable"

    def rows(self) -> list[str]:
        try:
            cached = self.client.get(self.key)
            if isinstance(cached, bytes) and hashlib.sha256(cached).hexdigest() == self.fingerprint:
                return json.loads(cached)
        except RedisError:
            return read_rows(self.db)
        data = read_rows(self.db)
        payload = encode(data).encode()
        if hashlib.sha256(payload).hexdigest() == self.fingerprint:
            try:
                self.client.set(self.key, payload, ex=300)
            except RedisError:
                pass
        return data

    def close(self):
        self.client.close()
