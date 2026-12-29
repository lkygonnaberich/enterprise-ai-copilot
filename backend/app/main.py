"""单机应用入口。离线模式不注册模型客户端，也不从 CDN 加载文档资源。"""

import asyncio
import secrets
from contextlib import asynccontextmanager
from functools import cache

import yaml
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from .api import audit, business, chat, collaboration, knowledge, sandbox, system
from .core import ROOT, Config, Problem, not_found
from .middleware.requests import DEV_ORIGINS, RequestContext, exception_response
from .services.auth import Tokens
from .services.tenants import Tenants


@cache
def public_contract() -> dict:
    """从契约提取可用入口，保留流事件、错误体和幂等重试的完整说明。"""
    contract = yaml.safe_load((ROOT / "docs/openapi.yaml").read_text(encoding="utf-8"))
    return contract


def create_app(config: Config | None = None) -> FastAPI:
    cfg = config or Config.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tenants = app.state.tenants = Tenants(cfg)
        app.state.config = cfg
        app.state.tokens = Tokens()
        app.state.cursor_key = secrets.token_bytes(32)
        app.state.jobs = set()
        app.state.review_slots = asyncio.Semaphore(4)
        try:
            # 仅保留首库给公开健康检查和旧版维护脚本。每个业务请求都使用已鉴权的 request.state.db。
            app.state.db = tenants.get("demo")
            if cfg.branch_database_url:
                tenants.get("branch")
            yield
        finally:
            if app.state.jobs:
                await asyncio.gather(*app.state.jobs, return_exceptions=True)
            tenants.close()

    app = FastAPI(
        title="Enterprise Copilot",
        version="0.4.0",
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(DEV_ORIGINS),
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Last-Event-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestContext)

    @app.exception_handler(Problem)
    async def problem(request: Request, exc: Problem):
        return exception_response(exc, request.state.request_id)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        fields = [".".join(map(str, e["loc"]))[:100] for e in exc.errors()[:8]]
        return await problem(
            request,
            Problem(422, "VALIDATION_ERROR", "请检查输入字段、金额精度及日期。", fields=fields),
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return await problem(
            request,
            Problem(
                exc.status_code,
                "NOT_FOUND" if exc.status_code == 404 else "BAD_REQUEST",
                "请求地址或方法不可用。",
            ),
        )

    @app.exception_handler(OperationalError)
    async def db_error(request: Request, exc: OperationalError):
        return await problem(
            request, Problem(503, "DB_BUSY", "数据库暂不可用，请稍后重试。", retryable=True)
        )

    for router in (system.router, knowledge.router, audit.router, chat.router, business.router, collaboration.router, sandbox.router):
        app.include_router(router, prefix="/api/v1")

    app.get("/openapi.json", include_in_schema=False)(public_contract)

    @app.api_route(
        "/api/{path:path}",
        methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        include_in_schema=False,
    )
    def unknown_api():
        raise not_found()

    web = ROOT / "frontend/dist"
    if (web / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app


app = create_app()
