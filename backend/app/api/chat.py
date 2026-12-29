import asyncio
import json
from typing import Annotated

from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..core import encode, stamp, uid
from ..models.database import upsert
from ..schemas.contracts import (
    Feedback,
    FeedbackInput,
    Id,
    Message,
    MessageInput,
    NewSession,
    Page,
    Run,
    SessionDetail,
    SessionHeader,
    TaskState,
)
from ..services.auth import User
from ..services.runs import begin, execute, owned_run, run_detail, stream, terminate
from ..services.state import header, owned, snapshot
from .knowledge import Params

router = APIRouter()


@router.post("/sessions", status_code=201, operation_id="createSession", tags=["chat"])
def create(body: NewSession, request: Request, user: User) -> SessionHeader:
    db = request.state.db
    row = dict(
        id=uid("chat"),
        owner_id=user.id,
        title=body.title.strip(),
        revision=0,
        state_json=encode(TaskState().snapshot()),
        updated_at=stamp(),
    )
    with db.write() as conn:
        conn.execute(db.tables["sessions"].insert().values(**row))
    return header(row)


@router.get("/sessions", operation_id="listSessions", tags=["chat"])
def sessions(request: Request, user: User, params: Params) -> Page[SessionHeader]:
    db = request.state.db
    table = db.tables["sessions"]
    with db.read() as conn:
        items = [
            header(row)
            for row in conn.execute(
                select(table)
                .where(table.c.owner_id == user.id)
                .order_by(table.c.updated_at.desc(), table.c.id)
            ).mappings()
        ]
    return Page[SessionHeader](**params.page(user.id, items))


@router.get(
    "/sessions/{id}", operation_id="getSession", tags=["chat"], response_model_exclude_unset=True
)
def session(id: Id, request: Request, user: User, params: Params) -> SessionDetail:
    db = request.state.db
    messages, runs, citations = (db.tables[t] for t in ("messages", "runs", "citations"))
    with db.read() as conn:
        record = owned(conn, db, "sessions", id, user.id)
        feedback = db.tables["feedback"]
        stmt = (
            select(messages, runs.c.summary_json, runs.c.mode, feedback.c.helpful)
            .join_from(messages, runs)
            .outerjoin(feedback, feedback.c.run_id == runs.c.id)
            .where(runs.c.session_id == id)
            .order_by(messages.c.created_at.desc(), messages.c.id)
        )
        recent = params.page(user.id, list(conn.execute(stmt).mappings()))
        # 分页后只取本页助手回复的依据和版本，表单修改不能覆盖原回答。
        run_ids = [row["run_id"] for row in recent["items"] if row["role"] == "assistant"]
        refs_by_run: dict[str, list[dict]] = {}
        origins = {}
        if run_ids:
            for rid, raw in conn.execute(
                select(citations.c.run_id, citations.c.snapshot_json)
                .where(citations.c.run_id.in_(run_ids))
                .order_by(citations.c.run_id, citations.c.rank)
            ):
                refs_by_run.setdefault(rid, []).append(json.loads(raw))
            events = db.tables["run_events"]
            for rid, raw in conn.execute(
                select(events.c.run_id, events.c.data_json).where(
                    events.c.run_id.in_(run_ids), events.c.event == "draft_ready"
                )
            ):
                data = json.loads(raw)
                origins[rid] = {"draft_id": data["draft_id"], "version": data["version"]}
        items = []
        for row in reversed(recent["items"]):
            refs = []
            extra = {}
            if row["role"] == "assistant":
                refs = refs_by_run.get(row["run_id"], [])
                if row["run_id"] in origins:
                    extra["draft_origin"] = origins[row["run_id"]]
                details = json.loads(row["summary_json"])
                extra["actual_mode"] = row["mode"]
                if row["helpful"] is not None:
                    extra["feedback_helpful"] = bool(row["helpful"])
                if details.get("degraded_reason"):
                    extra["degraded_reason"] = details["degraded_reason"]
                summary = details.get("summary")
                if summary:
                    extra["summary"] = summary
            items.append(
                Message(
                    message_id=row["id"],
                    run_id=row["run_id"],
                    role=row["role"],
                    body=row["body"],
                    created_at=row["created_at"],
                    citations=refs,
                    **extra,
                )
            )
        return SessionDetail(
            session=header(record),
            state=snapshot(record),
            messages=items,
            next_cursor=recent["next_cursor"],
        )


@router.post(
    "/sessions/{id}/messages",
    operation_id="sendMessage",
    tags=["chat"],
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def messages(
    id: Id,
    body: MessageInput,
    request: Request,
    user: User,
    after: Annotated[int, Header(alias="Last-Event-ID", ge=0)] = 0,
):
    state = request.app.state
    run_id, job = await asyncio.to_thread(
        begin,
        request.state.db,
        user,
        id,
        body,
        after,
        request.state.request_id,
        state.config.actual_mode,
    )
    if job is not None:
        task = asyncio.create_task(execute(request.state.db, job, state.config))
        state.jobs.add(task)
        task.add_done_callback(state.jobs.discard)
    return StreamingResponse(
        stream(request.state.db, run_id, after),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},
    )


@router.get("/runs/{id}", operation_id="getRun", tags=["audit"], response_model_exclude_unset=True)
def run(id: Id, request: Request, user: User) -> Run:
    db = request.state.db
    with db.read() as conn:
        return run_detail(conn, db, owned_run(conn, db, id, user.id))


@router.post(
    "/runs/{id}/cancel", operation_id="cancelRun", tags=["audit"], response_model_exclude_unset=True
)
def cancel(id: Id, request: Request, user: User) -> Run:
    db = request.state.db
    with db.write() as conn:
        terminate(conn, db, owned_run(conn, db, id, user.id), "cancelled")
        return run_detail(conn, db, owned_run(conn, db, id, user.id))


@router.post(
    "/feedback", operation_id="saveFeedback", tags=["audit"], response_model_exclude_unset=True
)
def feedback(body: FeedbackInput, request: Request, user: User) -> Feedback:
    db = request.state.db
    table = db.tables["feedback"]
    values = {
        "helpful": int(body.helpful),
        "issue_type": body.issue_type,
        "comment": body.comment,
        "source": "demo",
        "updated_at": stamp(),
    }
    with db.write() as conn:
        owned_run(conn, db, body.run_id, user.id)
        conn.execute(
            upsert(conn, table)
            .values(run_id=body.run_id, **values)
            .on_conflict_do_update(index_elements=[table.c.run_id], set_=values)
        )
    return Feedback(input=body, source="demo", updated_at=values["updated_at"])
