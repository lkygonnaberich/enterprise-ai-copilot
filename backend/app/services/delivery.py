"""本人授权与收件分两步。写事务提交后再投递；接收端和回执入库都按事件编号去重。"""

import asyncio
from datetime import date

from sqlalchemy import func, select

from ..core import Problem, digest, stamp, uid
from ..models import Database
from ..providers.sandbox import DeliveryFailure, Receipt, envelope
from ..rag.search import visible_catalog
from ..schemas.collaboration import (
    AuditEntry,
    Delivery,
    DeliveryEvent,
    Inbox,
    Notification,
    RecallSandbox,
    ReviewRecord,
    SandboxPreview,
    SandboxState,
    SendSandbox,
)
from ..schemas.contracts import Ticket
from ..skills.amounts import cny
from ..skills.checks import RIGHTS, fen
from ..skills.review import application_day, review
from . import reviews
from .auth import Actor
from .state import owned


def find(conn, db, user, ticket_id):
    table = db.tables["deliveries"]
    return (
        conn.execute(
            select(table).where(table.c.ticket_id == ticket_id, table.c.owner_id == user.id)
        )
        .mappings()
        .first()
    )


def inspection(conn, db: Database, user: Actor, ticket: Ticket, today: date) -> SandboxState:
    def stop(note):
        return SandboxState(preview=None, delivery=None, reason=note)

    s = ticket.snapshot
    if user.role != "employee":
        return stop("仅员工本人可以投递本地沙箱。")
    if s.kind != "expense_review" or ticket.status != "pending_review" or not s.summary:
        return stop("仅标准报销可投递。预算申请和人工复核工单只保留复核报告。")
    q = s.summary
    if (
        q.estimated
        or q.unknown_items
        or q.within_cny in {None, "0.00"}
        or q.known_cny != q.within_cny
        or q.pending_cny != "0.00"
        or q.excess_cny != "0.00"
        or s.materials.missing
    ):
        return stop("金额或材料仍需处理，不能投递。")
    rows = reviews.records(conn, db, user, ticket.ticket_id, 1)
    if not rows:
        return stop("请先复核这张工单。")
    latest = rows[0]
    result = ReviewRecord.model_validate_json(latest["report_json"])
    current = reviews.versions(conn, db, user.id, 1)[0]
    if latest["workflow_version"] != current.version or latest[
        "snapshot_hash"
    ] != reviews.fingerprint(ticket):
        return stop("工单或复核流程已变更，请重新复核。")
    if (
        result.verdict != "clear"
        or result.ticket_id != ticket.ticket_id
        or result.review_id != latest["id"]
        or result.workflow_version != current.version
        or result.draft_version != ticket.draft_version
        or [n.node for n in result.traces] != current.nodes
        or any(
            n.error
            or n.planner == "simulated"
            or {c.tool for c in n.checks} != set(RIGHTS[n.node])
            or any(c.level not in {"ok", "note"} for c in n.checks)
            for n in result.traces
        )
    ):
        return stop("最近一次复核未通过，或使用了模拟模型。")
    # 工单已经确认，投递日不会改变申请日。仍须从当前启用的制度中独立复算。
    submitted = application_day(s.kind, s.citations)
    if submitted is None or submitted > today:
        return stop("无法核对工单的原申请日期，请检查提交时的制度依据。")
    catalog = visible_catalog(conn, db, user.role, trusted_only=True)
    fresh = review(s.fields, s.kind, catalog, submitted)
    versions = db.tables["draft_versions"]
    original = conn.scalar(
        select(versions.c.policy_hash).where(
            versions.c.draft_id == ticket.draft_id, versions.c.version == ticket.draft_version
        )
    )
    if (
        fresh.route != "standard"
        or fresh.ticket_status != "pending_review"
        or fresh.policy_hash != original
        or fresh.summary != q
        or fresh.materials != s.materials
        or fresh.issues
        or fresh.missing
    ):
        return stop("适用制度或预审结果已变化，请重新核对。原工单快照仍可查看。")
    return SandboxState(
        preview=SandboxPreview(
            ticket_id=ticket.ticket_id,
            draft_version=ticket.draft_version,
            amount_cny=q.within_cny,
            review_id=result.review_id,
            preview_ref=latest["preview_ref"],
            workflow_version=current.version,
        ),
        delivery=None,
        reason=None,
    )


def detail(conn, db: Database, row) -> Delivery:
    events, audit = db.tables["delivery_events"], db.tables["delivery_audit"]
    data = conn.execute(
        select(events).where(events.c.delivery_id == row["id"]).order_by(events.c.ordinal)
    ).mappings()
    items = [
        DeliveryEvent(
            event_id=e["id"],
            channel=e["channel"],
            action=e["action"],
            state=e["state"],
            receipt_id=e["receipt_id"],
            updated_at=e["updated_at"],
            attempts=e["attempts"],
        )
        for e in data
    ]
    history = conn.execute(
        select(
            audit.c.sequence, events.c.action, events.c.channel, audit.c.state, audit.c.created_at
        )
        .join_from(audit, events)
        .where(audit.c.delivery_id == row["id"])
        .order_by(audit.c.sequence)
    ).mappings()
    return Delivery(
        delivery_id=row["id"],
        ticket_id=row["ticket_id"],
        review_id=row["review_id"],
        amount_cny=cny(row["amount_fen"]),
        status=row["status"],
        events=items,
        audit=[AuditEntry(**r) for r in history],
        created_at=row["created_at"],
    )


def state(db: Database, user: Actor, ticket_id: str, today: date) -> SandboxState:
    with db.read() as conn:
        ticket = reviews.get_ticket(conn, db, user, ticket_id)
        record = find(conn, db, user, ticket_id)
        if record:
            return SandboxState(delivery=detail(conn, db, record), preview=None, reason=None)
        return inspection(conn, db, user, ticket, today)


def log(conn, db, delivery_id, event_id, state, now):
    table = db.tables["delivery_audit"]
    latest = conn.scalar(
        select(func.max(table.c.sequence)).where(table.c.delivery_id == delivery_id)
    )
    conn.execute(
        table.insert().values(
            delivery_id=delivery_id,
            event_id=event_id,
            sequence=(latest or 0) + 1,
            state=state,
            created_at=now,
        )
    )


def enqueue(conn, db: Database, delivery_id, action, now):
    for ordinal, channel in enumerate(("finance", "inbox"), 1 if action == "submit" else 3):
        identifier = uid("event")
        conn.execute(
            db.tables["delivery_events"]
            .insert()
            .values(
                id=identifier,
                delivery_id=delivery_id,
                ordinal=ordinal,
                action=action,
                channel=channel,
                state="queued",
                attempts=0,
                updated_at=now,
            )
        )
        log(conn, db, delivery_id, identifier, "queued", now)


def authorize(
    db: Database,
    user: Actor,
    ticket_id: str,
    body: SendSandbox | RecallSandbox,
    key: str,
    today: date,
) -> tuple[str, bool]:
    keys, deliveries = db.tables["delivery_keys"], db.tables["deliveries"]
    action = "submit" if isinstance(body, SendSandbox) else "withdraw"
    signature = digest([ticket_id, action, body.model_dump()])
    with db.write() as conn:
        ticket = reviews.get_ticket(conn, db, user, ticket_id)
        if user.role != "employee":
            raise Problem(403, "FORBIDDEN", "本地投递仅限员工本人。")
        previous = (
            conn.execute(
                select(keys).where(keys.c.idempotency_key == key, keys.c.owner_id == user.id)
            )
            .mappings()
            .first()
        )
        if previous:
            if previous["request_hash"] != signature:
                raise Problem(409, "IDEMPOTENCY_CONFLICT", "该键用于其他确认内容。")
            return previous["delivery_id"], False
        record = find(conn, db, user, ticket_id)
        now = stamp()
        created = False
        if isinstance(body, SendSandbox):
            if record:
                stored = owned(conn, db, "review_runs", record["review_id"], user.id)
                if (stored["id"], stored["preview_ref"]) != (body.review_id, body.preview_ref):
                    raise Problem(409, "PREVIEW_STALE", "本单已有投递记录，请重新查看。")
                delivery_id = record["id"]
            else:
                info = inspection(conn, db, user, ticket, today)
                p = info.preview
                if not p or p.preview_ref != body.preview_ref or p.review_id != body.review_id:
                    raise Problem(
                        409, "PREVIEW_STALE", info.reason or "沙箱预览已更新，请重新核对。"
                    )
                delivery_id = uid("delivery")
                conn.execute(
                    deliveries.insert().values(
                        id=delivery_id,
                        ticket_id=ticket_id,
                        review_id=p.review_id,
                        owner_id=user.id,
                        amount_fen=fen(p.amount_cny),
                        status="sending",
                        created_at=now,
                    )
                )
                created = True
        else:
            if not record or record["id"] != body.delivery_id or record["status"] == "sending":
                raise Problem(409, "DELIVERY_NOT_READY", "请先核对已有回执。")
            delivery_id = record["id"]
            if record["status"] == "received":
                conn.execute(
                    deliveries.update()
                    .where(deliveries.c.id == delivery_id)
                    .values(status="withdrawing")
                )
                created = True
        if created:
            enqueue(conn, db, delivery_id, action, now)
        conn.execute(
            keys.insert().values(
                owner_id=user.id,
                idempotency_key=key,
                delivery_id=delivery_id,
                request_hash=signature,
            )
        )
        return delivery_id, created


def pending(db: Database, user: Actor, ticket_id: str, identifier: str):
    with db.read() as conn:
        record = owned(conn, db, "deliveries", identifier, user.id)
        if record["ticket_id"] != ticket_id:
            from ..core import not_found

            raise not_found()
        if user.role != "employee":
            raise Problem(403, "FORBIDDEN", "只有员工本人可以重试。")
        table = db.tables["delivery_events"]
        item = (
            conn.execute(
                select(table)
                .where(table.c.delivery_id == identifier, table.c.state != "received")
                .order_by(table.c.ordinal)
                .limit(1)
            )
            .mappings()
            .first()
        )
        if not item:
            return detail(conn, db, record)
        return item["channel"], envelope(record, item)


def finish(
    db: Database, user: Actor, delivery_id: str, event_id: str, receipt: Receipt | None
) -> bool:
    table, receipts, deliveries = (
        db.tables[t] for t in ("delivery_events", "sandbox_receipts", "deliveries")
    )
    with db.write() as conn:
        row = owned(conn, db, "deliveries", delivery_id, user.id)
        e = (
            conn.execute(
                select(table).where(table.c.id == event_id, table.c.delivery_id == delivery_id)
            )
            .mappings()
            .one()
        )
        if e["state"] == "received":
            return True
        ok = bool(
            receipt
            and receipt.event_id == event_id
            and conn.scalar(
                select(receipts.c.id).where(
                    receipts.c.event_id == event_id, receipts.c.id == receipt.receipt_id
                )
            )
        )
        state = "received" if ok else "retry"
        now = stamp()
        conn.execute(
            table.update()
            .where(table.c.id == event_id)
            .values(
                state=state,
                attempts=e["attempts"] + 1,
                receipt_id=receipt.receipt_id if ok else None,
                updated_at=now,
            )
        )
        log(conn, db, delivery_id, event_id, state, now)
        if ok and e["channel"] == "finance":
            status = "received" if e["action"] == "submit" else "withdrawn"
            conn.execute(
                deliveries.update().where(deliveries.c.id == row["id"]).values(status=status)
            )
        return ok


def existing(db: Database, user: Actor, identifier: str) -> Delivery:
    with db.read() as conn:
        return detail(conn, db, owned(conn, db, "deliveries", identifier, user.id))


async def dispatch(db: Database, user: Actor, ticket_id: str, identifier: str) -> Delivery:
    # 最多四个已授权事件。一次失败即返回重试状态，GET 和应用启动都不触发发送。
    for _ in range(4):
        current = await asyncio.to_thread(pending, db, user, ticket_id, identifier)
        if isinstance(current, Delivery):
            return current
        channel, payload = current
        try:
            async with asyncio.timeout(6):
                receipt = await db.sandbox.send(channel, payload)
        except (TimeoutError, DeliveryFailure, OSError):
            receipt = None
        if not await asyncio.to_thread(finish, db, user, identifier, payload.event_id, receipt):
            break
    return await asyncio.to_thread(existing, db, user, identifier)


def notices(conn, db, user):
    table, events, deliveries = (
        db.tables[t] for t in ("inbox_messages", "delivery_events", "deliveries")
    )
    return (
        select(
            table.c.id.label("notification_id"),
            deliveries.c.ticket_id,
            events.c.action,
            table.c.created_at,
            table.c.read_at,
        )
        .select_from(table.join(events).join(deliveries, table.c.delivery_id == deliveries.c.id))
        .where(table.c.owner_id == user.id, deliveries.c.owner_id == user.id)
    )


def inbox(db: Database, user: Actor, params) -> Inbox:
    with db.read() as conn:
        t = db.tables["inbox_messages"]
        query = notices(conn, db, user).order_by(t.c.created_at.desc(), t.c.id)
        rows = list(conn.execute(query).mappings())
        page = params.page(user.id, rows)
        return Inbox(
            items=[Notification(**r) for r in page["items"]],
            unread=sum(r["read_at"] is None for r in rows),
            next_cursor=page["next_cursor"],
        )


def read(db: Database, user: Actor, identifier: str) -> Notification:
    table = db.tables["inbox_messages"]
    with db.write() as conn:
        row = owned(conn, db, "inbox_messages", identifier, user.id)
        if not row["read_at"]:
            conn.execute(table.update().where(table.c.id == identifier).values(read_at=stamp()))
        result = Notification(
            **conn.execute(notices(conn, db, user).where(table.c.id == identifier)).mappings().one()
        )
    if not row["read_at"]:
        db.mailbox.changed(user.id)
    return result
