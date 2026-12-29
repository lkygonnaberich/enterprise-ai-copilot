"""双通道本机收件端。独立 ASGI 应用只走内存 HTTP，不挂载到工作台，不接受可配置目的地址。"""

import secrets
from typing import Annotated, Literal

import httpx
from fastapi import FastAPI, Header, HTTPException
from sqlalchemy import select

from ..core import digest, stamp, uid
from ..models import Database
from ..schemas.collaboration import DispatchStep
from ..schemas.contracts import Id, Model
from ..skills.checks import Fen


class Envelope(Model):
    event_id: Id
    delivery_id: Id
    action: DispatchStep


class FinanceEnvelope(Envelope):
    amount_fen: Fen | None


class Receipt(Model):
    event_id: Id
    receipt_id: Id


class DeliveryFailure(Exception):
    """仅报告通道与是否可重试，不向前端或应用日志传播收件端错误正文。"""


def envelope(delivery, event) -> Envelope:
    values = dict(event_id=event["id"], delivery_id=delivery["id"], action=event["action"])
    if event["channel"] == "finance":
        return FinanceEnvelope(
            **values, amount_fen=delivery["amount_fen"] if event["action"] == "submit" else None
        )
    return Envelope(**values)


def receive(db: Database, channel: Literal["finance", "inbox"], body: Envelope) -> Receipt:
    """单独的接收事务。丢包时再次接收只返回既有回执，不再写站内信。"""
    deliveries, events, receipts, inbox = (
        db.tables[t]
        for t in ("deliveries", "delivery_events", "sandbox_receipts", "inbox_messages")
    )
    signature = digest([channel, body.model_dump()])
    with db.write() as conn:
        event = (
            conn.execute(
                select(events).where(
                    events.c.id == body.event_id,
                    events.c.channel == channel,
                    events.c.delivery_id == body.delivery_id,
                )
            )
            .mappings()
            .first()
        )
        if not event:
            raise HTTPException(404)
        delivery = (
            conn.execute(select(deliveries).where(deliveries.c.id == body.delivery_id))
            .mappings()
            .one()
        )
        if envelope(delivery, event) != body:
            raise HTTPException(409)
        previous = (
            conn.execute(select(receipts).where(receipts.c.event_id == body.event_id))
            .mappings()
            .first()
        )
        if previous:
            if previous["payload_hash"] != signature:
                raise HTTPException(409)
            return Receipt(event_id=body.event_id, receipt_id=previous["id"])
        if event["state"] == "received" or conn.scalar(
            select(events.c.id)
            .where(
                events.c.delivery_id == body.delivery_id,
                events.c.ordinal < event["ordinal"],
                events.c.state != "received",
            )
            .limit(1)
        ):
            raise HTTPException(409)
        identifier = uid("receipt")
        now = stamp()
        conn.execute(
            receipts.insert().values(
                id=identifier, event_id=body.event_id, payload_hash=signature, created_at=now
            )
        )
        if channel == "inbox":
            conn.execute(
                inbox.insert().values(
                    id=uid("notice"),
                    owner_id=delivery["owner_id"],
                    event_id=body.event_id,
                    delivery_id=body.delivery_id,
                    created_at=now,
                )
            )
    if channel == "inbox":
        db.mailbox.changed(delivery["owner_id"])
    return Receipt(event_id=body.event_id, receipt_id=identifier)


def receiver(db: Database, grants: dict[str, str]) -> FastAPI:
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    def authorize(name, credential):
        if not secrets.compare_digest(credential.encode(), grants[name].encode()):
            raise HTTPException(403)

    @app.post("/finance")
    def finance(body: FinanceEnvelope, authorization: Annotated[str, Header()] = "") -> Receipt:
        authorize("finance", authorization)
        return receive(db, "finance", body)

    @app.post("/inbox")
    def inbox(body: Envelope, authorization: Annotated[str, Header()] = "") -> Receipt:
        authorize("inbox", authorization)
        return receive(db, "inbox", body)

    return app


class LocalSandbox:
    def __init__(self, db: Database):
        self._grants = {k: "Bearer " + secrets.token_urlsafe(32) for k in ("finance", "inbox")}
        self._app = receiver(db, self._grants)

    async def send(self, channel: Literal["finance", "inbox"], payload: Envelope) -> Receipt:
        transport = httpx.ASGITransport(app=self._app, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://local.invalid",
            follow_redirects=False,
            trust_env=False,
        ) as client:
            try:
                response = await client.post(
                    "/" + channel,
                    json=payload.model_dump(),
                    headers={"Authorization": self._grants[channel]},
                )
                if response.status_code != 200:
                    raise DeliveryFailure
                result = Receipt.model_validate(response.json())
                if result.event_id != payload.event_id:
                    raise DeliveryFailure
                return result
            except (httpx.HTTPError, ValueError):
                raise DeliveryFailure from None
