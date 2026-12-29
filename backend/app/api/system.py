from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from ..schemas.contracts import Health, Login, LoginResult
from ..services.auth import current_actor, local_only, lookup_actor

router = APIRouter(tags=["system"])


@router.get("/health", operation_id="health", response_model_exclude_none=True)
def health(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(HTTPBearer(auto_error=False, scheme_name="LocalBearer")),
    ],
) -> Health:
    config = request.app.state.config
    if credentials:
        current_actor(request, credentials)
        db = request.state.db
    else:
        db = request.app.state.db
    docs = db.tables["documents"]
    try:
        with db.read() as conn:
            count = conn.scalar(
                select(func.count()).select_from(docs).where(docs.c.status == "active")
            )
        available = True
    except SQLAlchemyError:
        available, count = False, 0
    engine = db.retrieval
    reason = config.model_warning or engine.warning
    if engine.failed:
        reason = "部分索引构建失败，请管理员检查资料。"
    if not count:
        reason = "暂无可用的制度索引。"
    return Health(
        service="unavailable" if not available else "degraded" if reason else "ok",
        database="ok" if available else "unavailable",
        index="ready" if count else "unavailable",
        configured_mode=config.mode,
        actual_mode=config.actual_mode,
        model=config.llm_model if config.actual_mode == "llm" else None,
        retrieval=engine.actual_mode(),
        embedding=engine.embedding,
        rerank=engine.rerank,
        degraded_reason=reason,
    )


@router.post("/demo/login", operation_id="loginDemo")
def login(body: Login, request: Request) -> LoginResult:
    local_only(request)
    actor = lookup_actor(
        request,
        {"employee": "emp_demo", "knowledge_admin": "admin_demo"}[body.profile],
        body.tenant,
    )
    return request.app.state.tokens.issue(actor)
