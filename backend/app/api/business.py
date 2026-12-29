from typing import Annotated

from fastapi import APIRouter, Header, Request, Response
from sqlalchemy import select

from ..rag.search import visible_catalog
from ..schemas.contracts import (
    Confirmation,
    Draft,
    DraftEdit,
    DraftPreview,
    Id,
    Page,
    Ticket,
    VersionInput,
)
from ..services.auth import User
from ..services.drafts import modify, preview
from ..services.state import owned
from ..services.tickets import create_ticket, list_tickets, ticket_record
from .knowledge import Params

router=APIRouter(tags=["business"])


@router.get("/drafts",operation_id="listDrafts",response_model_exclude_unset=True)
def drafts(request:Request,user:User,params:Params) -> Page[Draft]:
    db=request.state.db
    table=db.tables["drafts"]
    with db.read() as conn:
        stmt=select(table).where(table.c.owner_id==user.id).order_by(table.c.updated_at.desc(),table.c.id)
        page=params.page(user.id,list(conn.execute(stmt).mappings()))
        today = request.app.state.config.today()
        catalog = visible_catalog(conn, db, user.role, trusted_only=True)
        items = [preview(conn, db, row, catalog, today).draft for row in page["items"]]
    return Page[Draft](items=items,next_cursor=page["next_cursor"])


@router.get("/drafts/{id}",operation_id="getDraft",response_model_exclude_unset=True)
def detail(id:Id,request:Request,user:User) -> DraftPreview:
    db=request.state.db
    with db.read() as conn:
        row = owned(conn, db, "drafts", id, user.id)
        catalog = visible_catalog(conn, db, user.role, trusted_only=True)
        return preview(conn, db, row, catalog, request.app.state.config.today())


@router.patch("/drafts/{id}",operation_id="patchDraft",response_model_exclude_unset=True)
def edit(id:Id,body:DraftEdit,request:Request,user:User) -> Draft:
    state=request.app.state
    with request.state.db.write() as conn:
        return modify(conn,request.state.db,user,id,body.version,state.config.today(),body)


@router.post("/drafts/{id}/cancel",operation_id="cancelDraft",response_model_exclude_unset=True)
def cancel(id:Id,body:VersionInput,request:Request,user:User) -> Draft:
    state=request.app.state
    with request.state.db.write() as conn:
        return modify(conn,request.state.db,user,id,body.version,state.config.today())


@router.post("/drafts/{id}/confirm",operation_id="confirmDraft",response_model_exclude_unset=True,
             status_code=201,responses={200:{"model":Ticket,"description":"返回已提交的原工单"}})
def confirm(id:Id,body:Confirmation,request:Request,response:Response,user:User,
            key:Annotated[str,Header(alias="Idempotency-Key",pattern=r"^[a-zA-Z0-9_-]{16,128}$")]) -> Ticket:
    state=request.app.state
    with request.state.db.write() as conn:
        ticket,created=create_ticket(conn,request.state.db,user,id,body,key,state.config.today())
    response.status_code=201 if created else 200
    return ticket


@router.get("/tickets",operation_id="listTickets",response_model_exclude_unset=True)
def tickets(request:Request,user:User,params:Params) -> Page[Ticket]:
    db=request.state.db
    with db.read() as conn:
        return Page[Ticket](**params.page(user.id,list_tickets(conn,db,user.id)))


@router.get("/tickets/{id}",operation_id="getTicket",response_model_exclude_unset=True)
def ticket(id:Id,request:Request,user:User) -> Ticket:
    db=request.state.db
    with db.read() as conn:
        return ticket_record(owned(conn,db,"tickets",id,user.id))
