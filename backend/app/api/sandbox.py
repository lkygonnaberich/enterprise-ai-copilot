"""P2 本地财务沙箱。对话、工具、页面加载和重启都不进入发送接口。"""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import StreamingResponse

from ..schemas.collaboration import (
    Delivery,
    Inbox,
    Notification,
    RecallSandbox,
    RetrySandbox,
    SandboxState,
    SendSandbox,
)
from ..schemas.contracts import Id
from ..services import delivery
from ..services.auth import User
from .knowledge import Params

router = APIRouter(tags=["collaboration"])
Key = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[a-zA-Z0-9_-]{16,128}$")]


@router.get("/tickets/{id}/sandbox", operation_id="sandboxState")
def status(id: Id, request: Request, user: User) -> SandboxState:
    return delivery.state(request.state.db, user, id, request.app.state.config.today())


async def send(id: Id, request: Request, user, body, key):
    db = request.state.db
    identifier, created = await asyncio.to_thread(
        delivery.authorize, db, user, id, body, key, request.app.state.config.today()
    )
    if created:
        return await delivery.dispatch(db, user, id, identifier), True
    return await asyncio.to_thread(delivery.existing, db, user, identifier), False


@router.post(
    "/tickets/{id}/sandbox",
    operation_id="sendSandbox",
    status_code=201,
    responses={200: {"model": Delivery, "description": "重复确认返回已有记录"}},
)
async def submit(
    id: Id, request: Request, response: Response, user: User, body: SendSandbox, key: Key
) -> Delivery:
    record, created = await send(id, request, user, body, key)
    response.status_code = 201 if created else 200
    return record


@router.post("/tickets/{id}/sandbox/withdraw", operation_id="recallSandbox")
async def recall(id: Id, request: Request, user: User, body: RecallSandbox, key: Key) -> Delivery:
    record, _ = await send(id, request, user, body, key)
    return record


@router.post("/tickets/{id}/sandbox/retry", operation_id="retrySandbox")
async def retry(id: Id, request: Request, user: User, body: RetrySandbox) -> Delivery:
    return await delivery.dispatch(request.state.db, user, id, body.delivery_id)


@router.get("/inbox", operation_id="listInbox")
def inbox(request: Request, user: User, params: Params) -> Inbox:
    return delivery.inbox(request.state.db, user, params)


@router.post("/inbox/{id}/read", operation_id="readNotification")
def read(id: Id, request: Request, user: User) -> Notification:
    return delivery.read(request.state.db, user, id)


async def listener(request: Request, user: User):
    with request.state.db.mailbox.listen(user.id) as signal:
        yield signal


@router.get("/inbox/events", operation_id="watchInbox", response_class=StreamingResponse)
async def watch(
    request: Request,
    user: User,
    signal: Annotated[asyncio.Event, Depends(listener)],
    seconds: Annotated[int, Query(ge=0, le=4)] = 4,
) -> StreamingResponse:
    # 只在已认证的连接上发提示，不将令牌带入 URL。每个连接限时，再次连接会完整鉴权。
    token = request.headers["authorization"].partition(" ")[2]

    def authorized() -> bool:
        return request.app.state.tokens.resolve(token) == user

    return StreamingResponse(
        request.state.db.mailbox.events(user.id, signal, seconds, authorized),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},
    )
