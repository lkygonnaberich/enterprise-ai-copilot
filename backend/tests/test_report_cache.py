"""控制故障走显式替身。真实 Redis 和权限试验见 evaluation.storage_probe。"""

from dataclasses import replace

import pytest

from .conftest import connect, log_in
from .flows import API, success
from .test_tenants import switch


def test_t38_bad_endpoint_never_sends(config):
    for url in ("redis://example.invalid", "redis://127.0.0.1/1?host=other", "file:///tmp/socket"):
        with pytest.raises(ValueError):
            with connect(replace(config, redis_url=url)):
                pass


def test_t38_poisoned_expired_unreachable_cache_must_fall_back(config, monkeypatch):
    from redis.exceptions import ConnectionError

    from backend.app.services import report_cache

    class Local:
        values = {}
        offline = False
        ttl = 0

        def get(self, key):
            if self.offline:
                raise ConnectionError()
            return self.values.get(key)

        def set(self, key, payload, ex):
            self.ttl = ex
            self.values[key] = payload

        def ping(self):
            if self.offline:
                raise ConnectionError()
            return True

        def close(self):
            pass

    client = Local()
    monkeypatch.setattr(report_cache, "connect", lambda url: client)
    with connect(replace(config, redis_url="fake")) as c:
        c.headers.update(log_in(c))
        db = c.app.state.db
        url = API + "/evaluations?limit=100"
        data = success(c.get(url))
        assert len(data["items"]) == 32 and client.ttl == 300
        key = db.reports.key
        before = client.values[key]
        client.values[key] = b"[]"
        assert success(c.get(url)) == data and client.values[key] == before
        client.values.clear()
        assert success(c.get(url)) == data and key in client.values
        switch(c, "branch")
        assert success(c.get(url)) == data and len(client.values) == 2
        assert c.app.state.tenants.get("branch").reports.key != key
        client.offline = True
        assert success(c.get(url)) == data
        assert success(c.get(API + "/review/workflow"))["cache"] == "unavailable"
        assert success(c.get(API + "/tickets"))["items"] == []
