"""唯一写工单入口。必须由 HTTP 确认路由在 BEGIN IMMEDIATE 事务内调用。"""
import secrets
from datetime import date

from sqlalchemy import Connection, select

from ..core import Problem, digest, stale, stamp
from ..models import Database
from ..rag.search import visible_catalog
from ..schemas.contracts import Confirmation, TaskState, Ticket, TicketSnapshot
from .auth import Actor
from .drafts import checked_report, close_draft, latest, read_draft
from .state import owned, require_idle, save_state, snapshot


def ticket_record(row) -> Ticket:
    return Ticket(ticket_id=row["id"],draft_id=row["draft_id"],draft_version=row["draft_version"],
                  status=row["status"],created_at=row["created_at"],
                  snapshot=TicketSnapshot.model_validate_json(row["snapshot_json"]))


def list_tickets(conn:Connection,db:Database,owner:str,ticket_id:str|None=None,limit:int|None=None) -> list[Ticket]:
    tickets=db.tables["tickets"]
    stmt=select(tickets).where(tickets.c.owner_id==owner)
    if ticket_id:
        stmt=stmt.where(tickets.c.id==ticket_id)
    return [ticket_record(row) for row in conn.execute(stmt.order_by(tickets.c.created_at.desc(),tickets.c.id).limit(limit)).mappings()]


def create_ticket(conn:Connection,db:Database,user:Actor,draft_id:str,
                  body:Confirmation,key:str,today:date) -> tuple[Ticket,bool]:
    heads=owned(conn,db,"drafts",draft_id,user.id)
    keys,tickets=db.tables["confirmation_keys"],db.tables["tickets"]
    signature=digest(["confirm",draft_id,body.model_dump()])
    previous=conn.execute(select(keys).where(keys.c.owner_id==user.id,
                                           keys.c.idempotency_key==key)).mappings().one_or_none()
    # 成功重放先于草稿“已提交”检查，否则返回包丢失时用户无法找回原单。
    if previous:
        if previous["request_hash"]!=signature:
            raise Problem(409,"IDEMPOTENCY_CONFLICT","此确认键已绑定其他内容，请核对申请。")
        return ticket_record(owned(conn,db,"tickets",previous["ticket_id"],user.id)), False
    version=latest(conn,db,draft_id)
    if version["version"]!=body.version:
        raise stale()
    if version["preview_ref"]!=body.preview_ref:
        raise Problem(409,"PREVIEW_STALE","预览引用已失效，请重新查看。")
    now=stamp()
    def bind(ticket_id:str):
        conn.execute(keys.insert().values(owner_id=user.id,idempotency_key=key,request_hash=signature,
                                          ticket_id=ticket_id,created_at=now))
    if heads["status"]=="submitted":
        original=conn.execute(select(tickets).where(tickets.c.draft_id==draft_id,
            tickets.c.draft_version==body.version,tickets.c.owner_id==user.id)).mappings().one()
        bind(original["id"])
        return ticket_record(original),False
    if heads["status"]!="active":
        raise Problem(409,"DRAFT_CLOSED","已取消的草稿不能提交。")
    require_idle(conn,db,heads["session_id"])
    session=owned(conn,db,"sessions",heads["session_id"],user.id)
    state=snapshot(session)
    draft=read_draft(heads,version)
    if state.draft_id!=draft_id or state.draft_version!=body.version:
        raise stale()
    if not draft.can_confirm or draft.missing:
        raise Problem(409,"DRAFT_BLOCKED","草稿尚有待补信息或待重新核对。")
    catalog = visible_catalog(conn, db, user.role, trusted_only=True)
    fresh = checked_report(draft, version["policy_hash"], catalog, today)
    if fresh is None:
        raise Problem(409,"POLICY_CHANGED","申请日期、适用制度或计算结果已变化，请重新计算并预览。")
    ticket_id="EC-"+secrets.token_hex(6).upper()
    snap=TicketSnapshot(kind=draft.kind,fields=draft.fields,materials=draft.materials,
        summary=draft.summary,citations=draft.citations,confirmed_at=now,simulation=True)
    conn.execute(tickets.insert().values(id=ticket_id,owner_id=user.id,draft_id=draft_id,
                 draft_version=body.version,status=fresh.ticket_status,
                 snapshot_json=snap.model_dump_json(exclude_unset=True),created_at=now))
    bind(ticket_id)
    close_draft(conn,db,draft_id,"submitted")
    save_state(conn,db,session,TaskState(last_run_id=state.last_run_id))
    return ticket_record(owned(conn,db,"tickets",ticket_id,user.id)),True
