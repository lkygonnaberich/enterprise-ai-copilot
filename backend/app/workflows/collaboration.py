"""复核图只有分发、受限检查和汇总。版本化的顺序确定显示顺序，完成先后不决定结论。"""

import asyncio
import time

from ..agents.reviewer import inspect_as, milliseconds
from ..core import Config, stamp, uid
from ..schemas.collaboration import ReviewRecord, Revision, RunReview
from ..schemas.contracts import Ticket
from ..skills.checks import RIGHTS, project


async def execute(
    ticket: Ticket, flow: Revision, request: RunReview, config: Config
) -> ReviewRecord:
    # 与角色计时和 HTTP 评测共用高精度单调时钟，避免 Windows 粗粒度计时跨刻度。
    started = time.perf_counter()
    deadline = started + config.timeout
    inputs = project(ticket)
    layout = "serial" if request.strategy == "single" else flow.layout

    async def one(role):
        return await inspect_as(
            role, {k: inputs[k] for k in RIGHTS[role]}, request.strategy, config, deadline
        )

    if layout == "parallel":
        traces = list(await asyncio.gather(*(one(role) for role in flow.nodes)))
    else:
        traces = [await one(role) for role in flow.nodes]
    levels = {c.level for trace in traces for c in trace.checks}
    if any(t.error for t in traces):
        verdict = "failed"
    elif "blocked" in levels:
        verdict = "blocked"
    elif "manual" in levels or ticket.status != "pending_review":
        verdict = "manual"
    else:
        verdict = "clear"
    return ReviewRecord(
        **request.model_dump(),
        layout=layout,
        ticket_id=ticket.ticket_id,
        review_id=uid("review"),
        draft_version=ticket.draft_version,
        traces=traces,
        verdict=verdict,
        elapsed_ms=milliseconds(started),
        created_at=stamp(),
    )
