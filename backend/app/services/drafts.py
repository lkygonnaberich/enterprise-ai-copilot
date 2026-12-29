"""按草稿头和只追加版本保存申请。对话、表单、确认始终读取同一条版本链。"""

from datetime import date

from sqlalchemy import Connection, select

from ..agents.extract import PRICE_KEYS
from ..core import Problem, encode, stale, stamp, uid
from ..models import Database
from ..rag.search import Catalog, visible_catalog
from ..schemas.contracts import Draft, DraftEdit, DraftPreview, Fields, TaskState
from ..skills.report import Review
from ..skills.review import application_day, review
from ..workflows.dialog import apply_review, merge
from .auth import Actor
from .state import owned, require_idle, running, save_state, snapshot


def latest(conn: Connection, db: Database, draft_id: str) -> dict:
    versions = db.tables["draft_versions"]
    return dict(
        conn.execute(
            select(versions)
            .where(versions.c.draft_id == draft_id)
            .order_by(versions.c.version.desc())
            .limit(1)
        )
        .mappings()
        .one()
    )


def read_draft(row: dict, version: dict, *, busy: bool = False) -> Draft:
    report = Review.model_validate_json(version["report_json"])
    can_confirm = (
        row["status"] == "active"
        and not row["needs_recheck"]
        and not busy
        and version["route"] != "blocked"
    )
    return Draft(
        draft_id=row["id"],
        session_id=row["session_id"],
        task_id=row["task_id"],
        version=version["version"],
        kind=row["kind"],
        status=row["status"],
        route=version["route"],
        needs_recheck=bool(row["needs_recheck"]),
        fields=Fields.model_validate_json(version["fields_json"]),
        missing=report.missing,
        materials=report.materials,
        summary=report.summary,
        citations=report.citations,
        can_confirm=can_confirm,
        updated_at=row["updated_at"],
    )


def checked_report(draft: Draft, policy_hash: str, catalog: Catalog, today: date) -> Review | None:
    """只在内存中复算。预览和确认使用相同条件，确认仍在写事务中独立核对。"""
    if application_day(draft.kind, draft.citations) != today:
        return None
    fresh = review(draft.fields, draft.kind, catalog, today)
    if (
        fresh.policy_hash != policy_hash
        or fresh.route != draft.route
        or fresh.summary != draft.summary
        or fresh.materials != draft.materials
        or not fresh.ticket_status
    ):
        return None
    return fresh


def preview(
    conn: Connection, db: Database, row: dict, catalog: Catalog, today: date
) -> DraftPreview:
    """调用方先按本人筛选。只改变本次响应，保留原快照，明确重算后才增加版本。"""
    version = latest(conn, db, row["id"])
    draft = read_draft(row, version, busy=running(conn, db, row["session_id"]))
    if draft.status == "active" and draft.needs_recheck:
        draft.recheck_reason = "interrupted"
    elif draft.can_confirm:
        day = application_day(draft.kind, draft.citations)
        if day is not None and day != today:
            draft.recheck_reason = "application_day_changed"
        elif checked_report(draft, version["policy_hash"], catalog, today) is None:
            draft.recheck_reason = "policy_changed"
        if draft.recheck_reason:
            draft.needs_recheck = True
            draft.can_confirm = False
    return DraftPreview(
        draft=draft, preview_ref=version["preview_ref"] if draft.can_confirm else None
    )


def save_revision(
    conn: Connection, db: Database, session: dict, state: TaskState, report: Review
) -> Draft:
    heads = db.tables["drafts"]
    versions = db.tables["draft_versions"]
    now = stamp()
    if not state.draft_id:
        state.draft_id = uid("draft")
        state.draft_version = 1
        conn.execute(
            heads.insert().values(
                id=state.draft_id,
                session_id=session["id"],
                owner_id=session["owner_id"],
                task_id=state.task_id,
                kind=state.intent,
                status="active",
                needs_recheck=0,
                updated_at=now,
            )
        )
    else:
        active = owned(conn, db, "drafts", state.draft_id, session["owner_id"])
        if (
            active["status"] != "active"
            or latest(conn, db, state.draft_id)["version"] != state.draft_version
        ):
            raise stale()
        state.draft_version += 1
        conn.execute(
            heads.update()
            .where(heads.c.id == state.draft_id)
            .values(needs_recheck=0, updated_at=now)
        )
    amounts = {}
    for name in ("known", "within", "excess", "pending"):
        raw = getattr(report.summary, name + "_cny") if report.summary else None
        amounts[name + "_fen"] = int(raw.replace(".", "")) if raw is not None else None
    conn.execute(
        versions.insert().values(
            draft_id=state.draft_id,
            version=state.draft_version,
            created_at=now,
            preview_ref=uid("preview"),
            route=report.route,
            fields_json=encode(state.confirmed_fields.model_dump(exclude_none=True)),
            report_json=report.model_dump_json(),
            policy_hash=report.policy_hash,
            **amounts,
        )
    )
    return read_draft(
        owned(conn, db, "drafts", state.draft_id, session["owner_id"]),
        latest(conn, db, state.draft_id),
    )


def close_draft(conn: Connection, db: Database, draft_id: str, status: str):
    heads = db.tables["drafts"]
    result = conn.execute(
        heads.update()
        .where(heads.c.id == draft_id, heads.c.status == "active")
        .values(status=status, updated_at=stamp())
    )
    if result.rowcount != 1:
        raise Problem(409, "DRAFT_CLOSED", "草稿已经关闭。")


def modify(
    conn: Connection,
    db: Database,
    user: Actor,
    draft_id: str,
    version: int,
    today: date,
    change: DraftEdit | None = None,
) -> Draft:
    row = owned(conn, db, "drafts", draft_id, user.id)
    require_idle(conn, db, row["session_id"])
    session = owned(conn, db, "sessions", row["session_id"], user.id)
    current = latest(conn, db, draft_id)
    if current["version"] != version:
        raise stale()
    if row["status"] == "cancelled" and change is None:
        return read_draft(row, current)
    if row["status"] != "active":
        raise Problem(409, "DRAFT_CLOSED", "草稿已经关闭，请新建申请。")
    state = snapshot(session)
    if state.draft_id != draft_id or state.draft_version != version:
        raise stale()
    if change is None:
        close_draft(conn, db, draft_id, "cancelled")
        save_state(conn, db, session, TaskState(last_run_id=state.last_run_id))
        return read_draft(owned(conn, db, "drafts", draft_id, user.id), current)
    patch = change.patch.model_dump(exclude_unset=True) if change.patch else {}
    before = state.confirmed_fields.model_dump(exclude_none=True)
    fields = merge(state, patch, message_id=None, explicit_form=True)
    if sum(getattr(fields, key) is not None for key in PRICE_KEYS) > 1:
        raise Problem(
            422,
            "VALIDATION_ERROR",
            "计价方式只能选一种，请同时清空原计价字段。",
            fields=list(PRICE_KEYS),
        )
    if patch:
        resolved = set(patch)
        if before != fields.model_dump(exclude_none=True):
            resolved.add("correction")
        if resolved.intersection(PRICE_KEYS):
            resolved.update(PRICE_KEYS)
        state.uncertain = [k for k in state.uncertain if k not in resolved]
        if {
            "check_in",
            "check_out",
            "start_date",
            "end_date",
        } & patch.keys() and "travel_dates" in state.uncertain:
            state.uncertain.remove("travel_dates")
    report = review(
        fields,
        row["kind"],
        visible_catalog(conn, db, user.role, trusted_only=True),
        today,
        uncertain=state.uncertain,
    )
    if report.issues:
        raise Problem(
            422, "VALIDATION_ERROR", "输入相互矛盾，请核对日期、晚数和费用。", fields=report.issues
        )
    apply_review(state, report, today)
    draft = save_revision(conn, db, session, state, report)
    save_state(conn, db, session, state)
    return draft
