"""应用配置、时钟与请求无关的基础类型。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
SHANGHAI = ZoneInfo("Asia/Shanghai")
DEEPSEEK_BASE = "https://api.deepseek.com"


def is_deepseek_base(base: str) -> bool:
    """专用密钥只允许发往官方端点，不能凭模型名、域名后缀或代理路径推断。"""
    return base.rstrip("/").lower() in {DEEPSEEK_BASE, DEEPSEEK_BASE + "/v1"}


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Config:
    database_url: str = field(default="sqlite:///runtime/copilot.sqlite3", repr=False)
    branch_database_url: str = field(default="", repr=False)
    pg_storage: Path | None = field(default=None, repr=False)
    redis_url: str = field(default="", repr=False)
    demo_auth: bool = False
    # 仅容器专用入口可指定一个宿主网桥地址。本地服务不从环境读取。
    local_bridge: str | None = None
    mode: str = "demo"
    timeout: int = 30
    knowledge: Path = ROOT / "knowledge"
    reports: Path = ROOT / "evaluation/results/reports"
    clock: Callable[[], datetime] = field(default=utcnow, repr=False)
    llm_base_url: str = field(default="", repr=False)
    llm_api_key: str = field(default="", repr=False)
    llm_model: str = ""
    llm_timeout: int = 8
    embedding_backend: str = "none"
    embedding_path: Path | None = None
    rerank_enabled: bool = False
    rerank_path: Path | None = None
    retrieval_mode: str = "bm25"

    @property
    def actual_mode(self) -> str:
        if self.mode != "llm" or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,120}", self.llm_model):
            return "demo"
        try:
            url = urlsplit(self.llm_base_url)
            if (
                not url.hostname
                or url.username is not None
                or url.query
                or url.fragment
                or url.port == 0
            ):
                return "demo"
        except ValueError:
            return "demo"
        if url.hostname in ("127.0.0.1", "localhost", "::1") and url.scheme in ("http", "https"):
            return "llm"
        return "llm" if url.scheme == "https" and self.llm_api_key.strip() else "demo"

    @property
    def model_warning(self) -> str | None:
        if self.mode != self.actual_mode:
            return "模型地址、名称或凭据未正确配置，已使用本地流程。"
        return None

    def today(self) -> date:
        return self.clock().astimezone(SHANGHAI).date()

    @classmethod
    def load(cls) -> Config:
        values = {**dotenv_values(ROOT / ".env", encoding="utf-8-sig"), **os.environ}
        mode = values.get("APP_MODE", "demo")
        if mode not in ("demo", "llm"):
            raise ValueError("APP_MODE 要设置为 demo 或 llm")
        retrieval = values.get("RETRIEVAL_MODE") or "bm25"
        if retrieval not in ("bm25", "vector", "hybrid", "rerank"):
            raise ValueError("RETRIEVAL_MODE 要设置为 bm25、vector、hybrid 或 rerank")

        def directory(key: str) -> Path | None:
            value = values.get(key)
            return (ROOT / Path(value).expanduser()).resolve() if value else None

        base = (values.get("LLM_BASE_URL") or "").strip().rstrip("/")
        key = (values.get("LLM_API_KEY") or "").strip()
        if mode == "llm" and is_deepseek_base(base):
            key = (values.get("DEEPSEEK_API_KEY") or "").strip() or key
        return cls(
            database_url=values.get("DATABASE_URL") or cls.database_url,
            branch_database_url=values.get("BRANCH_DATABASE_URL") or "",
            redis_url=values.get("COPILOT_REDIS_URL") or "",
            demo_auth=str(values.get("ENABLE_LOCAL_DEMO_AUTH", "")).lower() == "true",
            mode=mode,
            timeout=max(1, min(120, int(values.get("REQUEST_TIMEOUT_SECONDS") or 30))),
            llm_base_url=base,
            llm_api_key=key,
            llm_timeout=max(1, min(60, int(values.get("LLM_TIMEOUT_SECONDS") or 8))),
            llm_model=(values.get("LLM_MODEL") or "").strip(),
            embedding_backend=values.get("EMBEDDING_BACKEND") or "none",
            embedding_path=directory("EMBEDDING_PATH"),
            rerank_enabled=str(values.get("RERANK_ENABLED", "")).lower() == "true",
            rerank_path=directory("RERANK_PATH"),
            retrieval_mode=retrieval,
        )


def stamp() -> str:
    return utcnow().isoformat(timespec="microseconds").replace("+00:00", "Z")


def uid(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"


def encode(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def digest(value: Any) -> str:
    return hashlib.sha256(encode(value).encode("utf-8")).hexdigest()


class Problem(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        fields: list[str] | None = None,
    ):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.retryable, self.fields = retryable, fields

    def payload(self, request_id: str) -> dict:
        body = {
            "code": self.code,
            "message": self.message,
            "request_id": request_id,
            "retryable": self.retryable,
        }
        if self.fields:
            body["fields"] = self.fields
        return body


def not_found() -> Problem:
    return Problem(404, "NOT_FOUND", "记录不存在或不可访问。")


def stale() -> Problem:
    return Problem(409, "VERSION_CONFLICT", "内容已更新，请查看最新版本。")
