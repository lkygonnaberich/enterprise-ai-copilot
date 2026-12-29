"""只调用显式配置的 OpenAI 兼容 chat/completions，不跟随重定向或隐式代理。"""

import asyncio
import json
import time
from typing import Literal, Protocol

import httpx

from ..core import Config, encode, is_deepseek_base
from . import deepseek

MAX_RESPONSE = 128 * 1024
MAX_MESSAGES = 14000


class ProtocolError(Exception):
    """错误消息只能由服务端给出，禁止直接回显响应或 URL。"""


class Provider(Protocol):
    source: Literal["model", "simulated"]

    def complete(self, payload: dict, timeout: float) -> dict: ...


def decode(raw: str | bytes) -> dict:
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("重复键")
        return obj

    result = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(result, dict):
        raise ValueError("需要 JSON 对象")
    return result


class OpenAICompatible:
    source = "model"

    def __init__(self, config: Config, *, transport: httpx.AsyncBaseTransport | None = None):
        if config.actual_mode != "llm":
            raise ValueError("模型配置不完整")
        self.config = config
        self.transport = transport
        self.deepseek = is_deepseek_base(config.llm_base_url)

    async def _read(self, payload: dict, request_limit: float) -> dict:
        url = self.config.llm_base_url.rstrip("/") + "/chat/completions"
        if self.deepseek:
            payload = deepseek.prepare(payload)
            if len(encode(payload["messages"])) > MAX_MESSAGES:
                raise ProtocolError("模型上下文超过限制")
        headers = {"Accept-Encoding": "identity", "Content-Type": "application/json"}
        if self.config.llm_api_key:
            headers["Authorization"] = "Bearer " + self.config.llm_api_key
        async with httpx.AsyncClient(
            timeout=request_limit, trust_env=False, follow_redirects=False, transport=self.transport
        ) as client:
            async with client.stream(
                "POST", url, headers=headers, content=encode(payload).encode()
            ) as response:
                if self.deepseek and response.status_code != 200:
                    raise ProtocolError(deepseek.http_error(response.status_code))
                if (
                    response.status_code != 200
                    or response.headers.get("Content-Encoding", "identity") != "identity"
                ):
                    raise ProtocolError("模型服务未返回可用响应")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > MAX_RESPONSE:
                        raise ProtocolError("模型响应超出长度限制")
                    body.extend(chunk)
                result = decode(bytes(body))
                if self.deepseek:
                    issue = deepseek.response_error(result, tool="tools" in payload)
                    if issue:
                        raise ProtocolError(issue)
                return result

    def complete(self, payload: dict, timeout: float) -> dict:
        # 同步业务运行在工作线程。限制整次请求，可阻断持续低速发送字节的服务。
        started = time.monotonic()
        try:
            result = asyncio.run(asyncio.wait_for(self._read(payload, timeout), timeout))
        except (httpx.TimeoutException, TimeoutError):
            raise TimeoutError from None
        except (httpx.HTTPError, OSError):
            raise ProtocolError("模型服务连接失败") from None
        if time.monotonic() - started > timeout:
            raise TimeoutError
        return result


def make_provider(config: Config) -> Provider:
    return OpenAICompatible(config)
