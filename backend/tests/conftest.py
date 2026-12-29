from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core import Config
from backend.app.main import create_app


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(database_url=f"sqlite:///{tmp_path/'case.sqlite3'}", demo_auth=True,
                  clock=lambda: datetime.fromisoformat("2026-12-27T02:00:00+00:00"))


def connect(config: Config, **options) -> TestClient:
    return TestClient(create_app(config), base_url="http://127.0.0.1:8000", client=("127.0.0.1",34567), **options)


def log_in(client: TestClient, profile="employee") -> dict:
    response = client.post("/api/v1/demo/login",json={"profile":profile})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


@pytest.fixture
def client(config):
    with connect(config) as browser:
        browser.headers.update(log_in(browser))
        yield browser
