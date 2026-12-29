"""持久化事件日志。执行者独立于 SSE 订阅，断流不会再次运行已接收的消息。"""

import asyncio
import json
import logging
from dataclasses import dataclass

from sqlalchemy import Connection, func, select

from ..core import Config, Problem, digest, encode, not_found, stale, stamp, uid
from ..models import Database
from ..rag.search import visible_catalog
from ..schemas.contracts import MessageInput, Run, Ticket, TicketQuery
from ..schemas.events import EVENT_MODELS
from ..skills.registry import Tools
from ..workflows.dialog import PolicyQuery, Reply, is_policy_followup, respond
from .auth import Actor
from .drafts import close_draft, save_revision
from .state import owned, require_idle, save_state, snapshot
from .tickets import list_tickets


@dataclass
class Job:
    run_id: str
    message_id: str
    request_id: str
    user: Actor
    session: dict
    body: MessageInput


class Stopped(Exception):
    """取消或重启已抢先提交终态。"""


def owned_run(conn: Connection, db: Database, run_id: str, owner: str) -> dict:
    runs, sessions = db.tables["runs"], db.tables["sessions"]
    row = (
        conn.execute(
            select(runs).join(sessions).where(runs.c.id == run_id, sessions.c.owner_id == owner)
        )
        .mappings()
        .first()
    )
    if not row:
        raise not_found()
    return dict(row)


def last_seq(conn: Connection, db: Database, run_id: str) -> int:
    events = db.tables["run_events"]
    return conn.scalar(select(func.max(events.c.seq)).where(events.c.run_id == run_id)) or 0


def append(conn: Connection, db: Database, run_id: str, event: str, **data) -> None:
    seq = last_seq(conn, db, run_id) + 1
    payload = EVENT_MODELS[event](run_id=run_id, seq=seq, **data).model_dump_json(
        exclude_unset=True
    )
    conn.execute(
        db.tables["run_events"]
        .insert()
        .values(run_id=run_id, seq=seq, event=event, data_json=payload)
    )


def begin(
    db: Database,
    user: Actor,
    sid: str,
    body: MessageInput,
    after: int,
    request_id: str,
    mode: str = "demo",
) -> tuple[str, Job | None]:
    runs = db.tables["runs"]
    signature = digest(body.model_dump())
    with db.write() as conn:
        session = owned(conn, db, "sessions", sid, user.id)
        old = (
            conn.execute(
                select(runs).where(
                    runs.c.session_id == sid, runs.c.client_request_id == body.client_request_id
                )
            )
            .mappings()
            .first()
        )
        if old and old["request_hash"] != signature:
            raise Problem(409, "REQUEST_ID_CONFLICT", "此请求编号已用于其他消息。")
        if after and (not old or after > last_seq(conn, db, old["id"])):
            raise Problem(409, "CURSOR_CONFLICT", "续读序号不属于这次执行。")
        if old:
            return old["id"], None
        require_idle(conn, db, sid)
        if session["revision"] != body.expected_revision:
            raise stale()
        run_id, message_id, now = uid("run"), uid("msg"), stamp()
        conn.execute(
            runs.insert().values(
                id=run_id,
                session_id=sid,
                client_request_id=body.client_request_id,
                request_hash=signature,
                mode=mode,
                status="running",
                started_at=now,
            )
        )
        conn.execute(
            db.tables["messages"]
            .insert()
            .values(id=message_id, run_id=run_id, role="user", body=body.text, created_at=now)
        )
        append(conn, db, run_id, "run_started", actual_mode=mode)
        return run_id, Job(run_id, message_id, request_id, user, session, body)


def _active(conn: Connection, db: Database, run_id: str):
    runs = db.tables["runs"]
    if conn.scalar(select(runs.c.status).where(runs.c.id == run_id)) != "running":
        raise Stopped()


def save_tool(db: Database, run_id: str, name: str, entry: dict):
    with db.write() as conn:
        _active(conn, db, run_id)
        if name == "tool_finished":
            detail = {k: entry.pop(k) for k in ("summary", "started_at", "ended_at", "parameters")}
            conn.execute(
                db.tables["tool_calls"]
                .insert()
                .values(
                    run_id=run_id,
                    step=entry["step"],
                    tool=entry["tool"],
                    status=entry["status"],
                    duration_ms=entry["duration_ms"],
                    summary_json=encode(detail),
                )
            )
        append(conn, db, run_id, name, **entry)


def finish(conn: Connection, db: Database, job: Job, reply: Reply, config: Config) -> None:
    rid = job.run_id
    _active(conn, db, rid)
    if reply.citations:
        # 模型和重排都在事务外运行。落库前只重读本次引用，避免刚被停用的资料进入新消息。
        ids = {c.chunk_id for c in reply.citations}
        current = visible_catalog(conn, db, job.user.role, chunk_ids=ids)
        chunks = {e.meta["chunk_id"]: e for e in current.entries}
        for citation in reply.citations:
            evidence = chunks.get(citation.chunk_id)
            if (
                evidence is None
                or not evidence.applies(citation.as_of, None)
                or evidence.cite(citation.as_of) != citation
            ):
                raise Problem(
                    409, "POLICY_CHANGED", "引用资料已变化，请重新提问或预审。", retryable=True
                )
    state = reply.state
    state.last_run_id = rid
    if reply.replace_task:
        old = snapshot(job.session)
        if old.draft_id:
            close_draft(conn, db, old.draft_id, "cancelled")
    draft = save_revision(conn, db, job.session, state, reply.review) if reply.review else None
    title = (
        job.body.text.strip()[:32]
        if job.session["revision"] == 0 and job.session["title"] == "新对话"
        else None
    )
    revision = save_state(conn, db, job.session, state, title)
    conn.execute(
        db.tables["messages"]
        .insert()
        .values(id=uid("msg"), run_id=rid, role="assistant", body=reply.text, created_at=stamp())
    )
    for i, c in enumerate(reply.citations, 1):
        conn.execute(
            db.tables["citations"]
            .insert()
            .values(
                run_id=rid,
                chunk_id=c.chunk_id,
                as_of=c.as_of,
                rank=i,
                snapshot_json=c.model_dump_json(),
            )
        )
        append(conn, db, rid, "citation", citation=c)
    append(conn, db, rid, "answer_delta", text=reply.text)
    if reply.question:
        append(conn, db, rid, "needs_input", question=reply.question, missing=reply.missing)
    if draft:
        append(
            conn,
            db,
            rid,
            "draft_ready",
            draft_id=draft.draft_id,
            version=draft.version,
            can_confirm=draft.can_confirm,
            route=draft.route,
        )
    summary = {"intent": reply.intent, "missing": reply.missing}
    if reply.policy_query:
        summary["policy_query"] = reply.policy_query.model_dump()
        summary["policy_revision"] = revision
    if reply.model_calls:
        summary["model_calls"] = reply.model_calls
    if reply.nodes:
        summary["nodes"] = reply.nodes
    if reply.retrieval:
        summary["retrieval"] = reply.retrieval
    if draft and draft.summary:
        summary["summary"] = draft.summary.model_dump()
    warning = reply.degraded_reason or config.model_warning
    mode = {"degraded_reason": warning} if warning else {}
    runs = db.tables["runs"]
    conn.execute(
        runs.update()
        .where(runs.c.id == rid)
        .values(
            status=reply.status,
            mode=reply.actual_mode,
            ended_at=stamp(),
            summary_json=encode({**summary, **mode}),
        )
    )
    append(
        conn,
        db,
        rid,
        "done",
        status=reply.status,
        revision=revision,
        actual_mode=reply.actual_mode,
        missing=reply.missing,
        **mode,
    )


def terminate(
    conn: Connection, db: Database, row: dict, status: str, error: dict | None = None
) -> None:
    if row["status"] != "running":
        return
    session = dict(
        conn.execute(
            select(db.tables["sessions"]).where(db.tables["sessions"].c.id == row["session_id"])
        )
        .mappings()
        .one()
    )
    state = snapshot(session)
    state.last_run_id = row["id"]
    if state.draft_id:
        heads = db.tables["drafts"]
        conn.execute(heads.update().where(heads.c.id == state.draft_id).values(needs_recheck=1))
        state.pending_action = "clarify"
    revision = save_state(conn, db, session, state)
    runs = db.tables["runs"]
    conn.execute(
        runs.update()
        .where(runs.c.id == row["id"])
        .values(
            status=status, ended_at=stamp(), summary_json=encode({"error": error} if error else {})
        )
    )
    if error:
        append(conn, db, row["id"], "error", error=error)
    append(
        conn,
        db,
        row["id"],
        "done",
        status=status,
        revision=revision,
        actual_mode=row["mode"],
        missing=state.missing,
    )


def recover(db: Database):
    runs = db.tables["runs"]
    with db.write() as conn:
        for row in conn.execute(select(runs).where(runs.c.status == "running")).mappings().all():
            terminate(
                conn,
                db,
                row,
                "interrupted",
                Problem(503, "INTERRUPTED", "服务重启，上次执行已中断。", retryable=True).payload(
                    uid("req")
                ),
            )


def _previous_policy(
    conn: Connection, db: Database, job: Job, last_run_id: str | None, cities: set[str]
) -> PolicyQuery | None:
    if not last_run_id or job.body.start_new_task or not is_policy_followup(job.body.text, cities):
        return None
    # 会话已在 begin 校验本人。只接续同一会话、同一版本紧邻的制度查询。
    runs = db.tables["runs"]
    raw = conn.scalar(
        select(runs.c.summary_json).where(
            runs.c.id == last_run_id,
            runs.c.session_id == job.session["id"],
            runs.c.status.in_(("completed", "needs_info")),
        )
    )
    summary = json.loads(raw) if raw else {}
    if (
        summary.get("intent") != "policy_qa"
        or summary.get("policy_revision") != job.session["revision"]
        or "policy_query" not in summary
    ):
        return None
    return PolicyQuery.model_validate(summary["policy_query"])


def _compute(db: Database, job: Job, config: Config) -> Reply:
    state = snapshot(job.session)
    with db.read() as conn:
        catalog = visible_catalog(conn, db, job.user.role)
        previous = _previous_policy(conn, db, job, state.last_run_id, catalog.cities)

    def find(query: TicketQuery) -> list[Ticket]:
        with db.read() as conn:
            return list_tickets(conn, db, job.user.id, query.ticket_id, query.limit)

    tools = Tools(lambda name, data: save_tool(db, job.run_id, name, data), config.timeout)
    today = config.today()

    def respond_once():
        return respond(
            job.body.text,
            state,
            catalog,
            today,
            tools,
            job.message_id,
            find,
            job.body.start_new_task,
            prior_policy=previous,
        )

    if config.actual_mode == "llm":
        from ..workflows.graph import execute_graph

        def ensure_active():
            with db.read() as conn:
                _active(conn, db, job.run_id)

        return execute_graph(
            job.body.text,
            state,
            job.body.start_new_task,
            tools,
            config,
            ensure_active,
            respond_once,
            policy_followup=previous is not None,
        )
    return respond_once()


async def execute(db: Database, job: Job, config: Config):
    try:
        reply = await asyncio.wait_for(
            asyncio.to_thread(_compute, db, job, config), timeout=config.timeout
        )
        with db.write() as conn:
            finish(conn, db, job, reply, config)
        return
    except Stopped:
        return
    except TimeoutError:
        error = Problem(504, "TIMEOUT", "执行超时，已停止本次请求。", retryable=True)
    except Problem as exc:
        error = exc
    except Exception as exc:
        logging.getLogger("copilot").error("run_id=%s error=%s", job.run_id, type(exc).__name__)
        error = Problem(500, "TOOL_FAILED", "执行失败，请检查输入或重新尝试。", retryable=True)
    with db.write() as conn:
        row = owned_run(conn, db, job.run_id, job.user.id)
        terminate(conn, db, row, "failed", error.payload(job.request_id))


async def stream(db: Database, run_id: str, after: int):
    """读取持久化帧。等待日志追加时释放连接，绝不通过定时器生成假进度。"""
    events, runs = db.tables["run_events"], db.tables["runs"]
    while True:
        with db.read() as conn:
            rows = (
                conn.execute(
                    select(events)
                    .where(events.c.run_id == run_id, events.c.seq > after)
                    .order_by(events.c.seq)
                )
                .mappings()
                .all()
            )
            done = conn.scalar(select(runs.c.status).where(runs.c.id == run_id)) != "running"
        for row in rows:
            after = row["seq"]
            yield f"id: {after}\nevent: {row['event']}\ndata: {row['data_json']}\n\n".encode()
        if done:
            break
        await asyncio.sleep(0.018)


def run_detail(conn: Connection, db: Database, row: dict) -> Run:
    tools, nodes = [], []
    calls = db.tables["tool_calls"]
    for call in conn.execute(
        select(calls).where(calls.c.run_id == row["id"]).order_by(calls.c.step)
    ).mappings():
        detail = json.loads(call["summary_json"])
        nodes.append(
            dict(
                node=call["tool"],
                status=call["status"],
                started_at=detail["started_at"],
                ended_at=detail["ended_at"],
            )
        )
        tools.append(
            dict(
                step=call["step"],
                tool=call["tool"],
                status=call["status"],
                duration_ms=call["duration_ms"],
                summary=detail["summary"],
                **({"parameters": detail["parameters"]} if "parameters" in detail else {}),
            )
        )
    cites = db.tables["citations"]
    refs = [
        json.loads(s)
        for s in conn.scalars(
            select(cites.c.snapshot_json).where(cites.c.run_id == row["id"]).order_by(cites.c.rank)
        )
    ]
    summary = json.loads(row["summary_json"])
    extra = {
        k: summary[k]
        for k in ("error", "degraded_reason", "model_calls", "intent", "missing", "retrieval")
        if k in summary
    }
    nodes = sorted([*nodes, *summary.get("nodes", [])], key=lambda n: n["started_at"])
    feedback = db.tables["feedback"]
    record = conn.execute(select(feedback).where(feedback.c.run_id == row["id"])).mappings().first()
    if record:
        extra["feedback"] = {
            "input": {
                "run_id": row["id"],
                "helpful": bool(record["helpful"]),
                **{k: record[k] for k in ("issue_type", "comment") if record[k] is not None},
            },
            "source": record["source"],
            "updated_at": record["updated_at"],
        }
    return Run(
        run_id=row["id"],
        session_id=row["session_id"],
        status=row["status"],
        actual_mode=row["mode"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
        last_seq=last_seq(conn, db, row["id"]),
        tools=tools,
        nodes=nodes,
        citations=refs,
        **extra,
    )
