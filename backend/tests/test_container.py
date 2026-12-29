"""Compose 只允许宿主网桥单一来源，不信任转发头。"""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend.app.core import Config
from backend.app.main import create_app
from backend.container import block_outbound, demo_config

from .flows import API


def test_local_bridge_is_explicit_and_cannot_be_injected(config, monkeypatch):
    monkeypatch.setenv("LOCAL_BRIDGE_GATEWAY", "172.29.240.1")
    assert Config.load().local_bridge is None
    for value in ["0.0.0.0", "1.1.1.1", "127.0.0.1", "172.29.240.0/24", "*", ""]:
        with pytest.raises(ValueError):
            demo_config(value)
    cfg = replace(demo_config("172.29.240.1"), database_url=config.database_url)
    assert cfg.actual_mode == "demo" and cfg.embedding_backend == "none"
    for peer, code in [("172.29.240.1", 200), ("172.29.240.2", 403), ("10.0.0.1", 403)]:
        with TestClient(
            create_app(cfg), base_url="http://localhost:8000", client=(peer, 4444)
        ) as c:
            url = API + "/demo/login"
            payload = {"profile": "employee"}
            headers = {"X-Forwarded-For": "127.0.0.1"}
            assert c.post(url, json=payload, headers=headers).status_code == code
            for key in ["host", "origin"]:
                assert c.post(url, json=payload, headers={key: "other.invalid"}).status_code == 403
    with pytest.raises(PermissionError):
        block_outbound("socket.connect", ())
    block_outbound("socket.bind", ())
