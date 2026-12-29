"""读出指定工单后释放数据库连接。完成时在同一写事务复核流程版本和工单快照。"""

from sqlalchemy import func, select

from ..core import digest, stale, stamp, uid
from ..models import Database
from ..models.database import upsert
from ..schemas.collaboration import (
    FlowHistory,
    ReviewList,
    ReviewRecord,
    Revision,
    RunReview,
    SaveFlow,
)
from ..schemas.contracts import Ticket
from .auth import Actor
from .state import owned
from .tickets import ticket_record


def initial() -> Revision:
    return Revision(
        version=0, saved_at=None, layout="parallel", nodes=["policy", "materials", "itinerary"]
    )


def _record(owner: str, revision: Revision):
    return dict(
        owner_id=owner,
        version=revision.version,
        saved_at=revision.saved_at,
        flow_json=revision.model_dump_json(),
    )


def ensure_initial(conn, db: Database, owner: str):
    conn.execute(
        upsert(conn, db.tables["review_flows"])
        .values(**_record(owner, initial()))
        .on_conflict_do_nothing()
    )


def versions(conn, db: Database, owner: str, limit: int = 20) -> list[Revision]:
    table = db.tables["review_flows"]
    rows = conn.scalars(
        select(table.c.flow_json)
        .where(table.c.owner_id == owner)
        .order_by(table.c.version.desc())
        .limit(limit)
    )
    return [Revision.model_validate_json(raw) for raw in rows] or [initial()]


def current(conn, db: Database, owner: str, expected: int) -> Revision:
    version = versions(conn, db, owner, 1)[0]
    if version.version != expected:
        raise stale()
    return version


def history(db: Database, user: Actor) -> FlowHistory:
    with db.read() as conn:
        data = versions(conn, db, user.id)
    return FlowHistory(
        tenant=user.tenant,
        database=db.dialect,
        cache=db.reports.status() if db.reports else "disabled",
        versions=data,
    )


def save(db: Database, user: Actor, body: SaveFlow) -> Revision:
    with db.write() as conn:
        ensure_initial(conn, db, user.id)
        current(conn, db, user.id, body.expected_version)
        revision = Revision(
            layout=body.layout,
            nodes=body.nodes,
            version=body.expected_version + 1,
            saved_at=stamp(),
        )
        conn.execute(db.tables["review_flows"].insert().values(**_record(user.id, revision)))
        return revision


def get_ticket(conn, db: Database, user: Actor, identifier: str) -> Ticket:
    return ticket_record(owned(conn, db, "tickets", identifier, user.id))


def begin(db: Database, user: Actor, identifier: str, body: RunReview) -> tuple[Ticket, Revision]:
    with db.read() as conn:
        return get_ticket(conn, db, user, identifier), current(
            conn, db, user.id, body.workflow_version
        )


def fingerprint(ticket: Ticket) -> str:
    return digest(ticket.model_dump(mode="json"))


def publish(db: Database, user: Actor, ticket: Ticket, review: ReviewRecord):
    table = db.tables["review_runs"]
    with db.write() as conn:
        ensure_initial(conn, db, user.id)
        current(conn, db, user.id, review.workflow_version)
        fresh = get_ticket(conn, db, user, ticket.ticket_id)
        if fresh != ticket or review.ticket_id != ticket.ticket_id:
            raise stale()
        previous = conn.scalar(
            select(func.max(table.c.sequence)).where(table.c.ticket_id == ticket.ticket_id)
        )
        conn.execute(
            table.insert().values(
                id=review.review_id,
                owner_id=user.id,
                ticket_id=ticket.ticket_id,
                sequence=(previous or 0) + 1,
                workflow_version=review.workflow_version,
                snapshot_hash=fingerprint(ticket),
                preview_ref=uid("mirror"),
                report_json=review.model_dump_json(),
                created_at=review.created_at,
            )
        )


def records(conn, db: Database, user: Actor, identifier: str, limit: int):
    table = db.tables["review_runs"]
    return (
        conn.execute(
            select(table)
            .where(table.c.ticket_id == identifier, table.c.owner_id == user.id)
            .order_by(table.c.sequence.desc())
            .limit(limit)
        )
        .mappings()
        .all()
    )


def past(db: Database, user: Actor, identifier: str) -> ReviewList:
    with db.read() as conn:
        get_ticket(conn, db, user, identifier)
        return ReviewList(
            items=[
                ReviewRecord.model_validate_json(r["report_json"])
                for r in records(conn, db, user, identifier, 20)
            ]
        )
