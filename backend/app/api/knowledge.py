import asyncio
import re
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import ValidationError
from sqlalchemy import select
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from ..agents.dates import dates_in
from ..agents.extract import UNSUPPORTED, ambiguous_city, city_in, compact, policy_topics
from ..core import Problem, not_found
from ..middleware.requests import MAX_UPLOAD
from ..rag.search import Catalog, visible_catalog
from ..rag.uploads import Metadata, extension
from ..schemas.contracts import Chunk, Document, Id, Page, SearchInput, SearchResult
from ..services import documents as management
from ..services.auth import User
from .paging import Paging

router = APIRouter(tags=["knowledge"])
Params = Annotated[Paging, Depends()]


@router.get("/documents", operation_id="listDocuments", response_model_exclude_unset=True)
def documents(request: Request, user: User, params: Params) -> Page[Document]:
    items = management.documents(request.state.db, user.role == "knowledge_admin")
    return Page[Document](**params.page(user.id, items))


@router.get("/documents/{id}/chunks", operation_id="getChunks")
def chunks(
    id: Id, request: Request, user: User, params: Params, chunk_id: Id | None = None
) -> Page[Chunk]:
    db = request.state.db
    docs, clauses, pieces = (db.tables[t] for t in ("documents", "clauses", "chunks"))
    stmt = (
        select(
            pieces.c.chunk_id,
            pieces.c.clause_id,
            clauses.c.document_row_id,
            pieces.c.body,
            pieces.c.ordinal,
            clauses.c.effective_from,
            clauses.c.effective_to,
        )
        .select_from(docs.join(clauses).join(pieces))
        .where(docs.c.id == id)
    )
    if user.role != "knowledge_admin":
        stmt = stmt.where(docs.c.visibility == "employees", docs.c.status == "active")
    if chunk_id:
        stmt = stmt.where(pieces.c.chunk_id == chunk_id)
    with db.read() as conn:
        items = [
            Chunk(**r)
            for r in conn.execute(stmt.order_by(clauses.c.clause_id, pieces.c.ordinal)).mappings()
        ]
    if not items:
        raise not_found()
    return Page[Chunk](**params.page(user.id, items))


@router.post("/knowledge/search", operation_id="searchKnowledge", response_model_exclude_unset=True)
def search(body: SearchInput, request: Request, user: User) -> SearchResult:
    db = request.state.db
    with db.read() as conn:
        catalog = visible_catalog(conn, db, user.role)
    today = request.app.state.config.today()
    text = compact(body.query)
    city = city_in(text, catalog.cities)
    try:
        dates = {d.isoformat() for d in dates_in(text, today)}
    except (ValueError, OverflowError) as exc:
        raise Problem(
            422, "VALIDATION_ERROR", "查询日期无效，请核对问题中的日期。", fields=["as_of"]
        ) from exc
    if len(dates) > 1 or (body.as_of and dates and body.as_of not in dates):
        raise Problem(422, "VALIDATION_ERROR", "请选定一个与问题一致的适用日期。", fields=["as_of"])
    if ambiguous_city(text, catalog.cities) or (body.city and city and body.city != city):
        raise Problem(422, "VALIDATION_ERROR", "查询城市与问题不一致。", fields=["city"])
    body.city = body.city or city
    body.as_of = body.as_of or next(iter(dates), None)
    if re.search(UNSUPPORTED, text):
        catalog = Catalog(())
    return catalog.search(body, today, inferred_topics=tuple(policy_topics(text)))


def require_admin(user: User):
    if user.role != "knowledge_admin":
        raise Problem(403, "FORBIDDEN", "当前身份没有知识库管理权限。")


@router.post(
    "/documents", operation_id="uploadDocument", status_code=201, response_model_exclude_unset=True
)
async def upload(request: Request, response: Response, user: User) -> Document:
    require_admin(user)
    if (
        request.headers.get("Content-Type", "").lower().split(";")[0].strip()
        != "multipart/form-data"
    ):
        raise Problem(415, "UNSUPPORTED_MEDIA", "请选择文件并填写资料信息。")
    try:
        async with request.form(max_files=1, max_fields=6, max_part_size=4096) as form:
            if len(form.multi_items()) != len(form):
                raise ValueError
            file = form.get("file")
            if not isinstance(file, UploadFile):
                raise ValueError
            meta = Metadata.model_validate({k: v for k, v in form.items() if k != "file"})
            blob = await file.read(MAX_UPLOAD + 1)
            if len(blob) > MAX_UPLOAD:
                raise Problem(413, "PAYLOAD_TOO_LARGE", "文件不能超过 10 MiB。")
            ext = extension(file.filename or "", file.content_type or "", blob)
    except (ValueError, ValidationError, HTTPException) as exc:
        raise Problem(
            422, "VALIDATION_ERROR", "请检查单个文件、名称、版本、可见范围和有效期。"
        ) from exc
    result, created = await asyncio.to_thread(
        management.publish, request.state.db, meta, blob, ext
    )
    response.status_code = 201 if created else 200
    return result


@router.post(
    "/documents/{id}/reindex",
    operation_id="reindexDocument",
    status_code=202,
    response_model_exclude_unset=True,
)
def reindex(id: Id, request: Request, user: User) -> Document:
    require_admin(user)
    db = request.state.db
    management.index_document(db, id, force=True)
    return management.get_document(db, id)


@router.post(
    "/documents/{id}/deactivate",
    operation_id="deactivateDocument",
    response_model_exclude_unset=True,
)
def deactivate(id: Id, request: Request, user: User) -> Document:
    require_admin(user)
    return management.deactivate(request.state.db, id)
