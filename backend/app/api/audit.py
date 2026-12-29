"""授权目录、本人追踪与只读评测结果。"""

import json
import logging
from pathlib import Path

from fastapi import APIRouter, Request
from sqlalchemy import select

from ..models import Database
from ..models.database import upsert
from ..schemas.contracts import Evaluation, Page, Run, SkillList
from ..services.auth import User
from ..services.report_cache import read_rows
from ..services.runs import run_detail
from ..skills.directory import directory
from .knowledge import Params

router = APIRouter(tags=["audit"])


def import_reports(db: Database, folder: Path):
    """只导入指定报告目录的有限摘要，不导入模型上下文、工具原参或本地配置。"""
    if not folder.is_dir() or folder.is_symlink():
        return
    table = db.tables["evaluations"]
    for file in sorted(folder.glob("*.json")):
        try:
            if file.is_symlink() or not file.is_file() or file.stat().st_size > 2 * 1024 * 1024:
                continue
            data = json.loads(file.read_text(encoding="utf-8"))
            summary = Evaluation.model_validate(data["summary"])
            if summary.evaluation_id != file.stem or len(data["rows"]) != summary.sample_count:
                raise ValueError("报告编号或样本数不匹配")
        except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
            logging.getLogger("copilot").warning("evaluation_skip=%s", type(exc).__name__)
            continue
        with db.write() as conn:
            conn.execute(
                upsert(conn, table)
                .values(
                    id=summary.evaluation_id,
                    dataset_version=summary.dataset_version,
                    variant=summary.variant,
                    status=summary.status,
                    sample_count=summary.sample_count,
                    report_json=summary.model_dump_json(exclude_none=True),
                    created_at=summary.created_at,
                )
                .on_conflict_do_nothing()
            )


@router.get("/runs", operation_id="listRuns", response_model_exclude_unset=True)
def runs(request: Request, user: User, params: Params) -> Page[Run]:
    db = request.state.db
    runs, sessions = db.tables["runs"], db.tables["sessions"]
    stmt = (
        select(runs)
        .join(sessions)
        .where(sessions.c.owner_id == user.id)
        .order_by(runs.c.started_at.desc(), runs.c.id.desc())
    )
    with db.read() as conn:
        page = params.page(user.id, list(conn.execute(stmt).mappings()))
        return Page[Run](
            items=[run_detail(conn, db, row) for row in page["items"]],
            next_cursor=page["next_cursor"],
        )


@router.get("/skills", operation_id="listSkills")
def skills(user: User) -> SkillList:
    return directory()


@router.get("/evaluations", operation_id="listEvaluations", response_model_exclude_unset=True)
def evaluations(request: Request, user: User, params: Params) -> Page[Evaluation]:
    db = request.state.db
    rows=db.reports.rows() if db.reports else read_rows(db)
    page = params.page(user.id,rows)
    return Page[Evaluation](
        items=[Evaluation.model_validate_json(s) for s in page["items"]],
        next_cursor=page["next_cursor"],
    )