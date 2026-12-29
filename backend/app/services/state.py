"""会话快照和所有权检查，仅在调用者的事务内工作。"""
import json

from sqlalchemy import Connection, select

from ..core import Problem, encode, not_found, stale, stamp
from ..models import Database
from ..schemas.contracts import SessionHeader, TaskState


def owned(conn:Connection, db:Database, table:str, resource_id:str, owner:str) -> dict:
    target=db.tables[table]
    row=conn.execute(select(target).where(target.c.id==resource_id, target.c.owner_id==owner)).mappings().one_or_none()
    if row is None:
        raise not_found()
    return dict(row)


def running(conn:Connection, db:Database, session_id:str) -> bool:
    runs=db.tables["runs"]
    return bool(conn.scalar(select(runs.c.id).where(runs.c.session_id==session_id,runs.c.status=="running")))


def require_idle(conn:Connection, db:Database, session_id:str):
    if running(conn,db,session_id):
        raise Problem(409,"SESSION_BUSY","会话正在处理新消息，请稍后刷新。",retryable=True)


def header(session:dict) -> SessionHeader:
    return SessionHeader(session_id=session["id"], title=session["title"],
                         revision=session["revision"],updated_at=session["updated_at"])


def snapshot(session:dict) -> TaskState:
    return TaskState.model_validate(json.loads(session["state_json"]))


def save_state(conn:Connection, db:Database, session:dict, state:TaskState, title:str|None=None) -> int:
    sessions=db.tables["sessions"]
    revision=session["revision"]+1
    changed=conn.execute(sessions.update().where(sessions.c.id==session["id"],
        sessions.c.owner_id==session["owner_id"],sessions.c.revision==session["revision"]).values(
        revision=revision,state_json=encode(state.snapshot()),updated_at=stamp(),title=title or session["title"]))
    if changed.rowcount!=1:
        raise stale()
    return revision
