"""只读的工单快照核对。五个工具接收五种不同的投影，均不持有数据库或供应商凭证。"""

from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import Field

from ..schemas.collaboration import Check, Reviewer, Tool
from ..schemas.contracts import Day, Model, Ticket
from .amounts import cny

Fen = Annotated[int, Field(ge=0, le=99_999_999_999_999)]


class Window(Model):
    day: Day
    start: Day
    end: Day | None


class Windows(Model):
    evidence: list[Window] = Field(max_length=1500)
    linked: bool


class NightLine(Model):
    paid: Fen
    cap: Fen | None
    within: Fen | None
    excess: Fen | None


class CostLines(Model):
    application: bool
    nights: list[NightLine] = Field(max_length=366)
    rail: Fen | None
    rail_total: Fen | None
    rail_accepted: bool
    known: Fen | None
    within: Fen | None
    excess: Fen | None
    pending: Fen | None
    unknown: bool


class Coverage(Model):
    required: int = Field(ge=0, le=100)
    declared: int = Field(ge=0, le=100)
    missing: int = Field(ge=0, le=100)
    coherent: bool


class Proof(Model):
    expenses: bool
    complete: bool
    unverified: int = Field(ge=0, le=100)


class Journey(Model):
    start: Day | None
    end: Day | None
    days: int | None
    check_in: Day | None
    check_out: Day | None
    count: int = Field(ge=0, le=366)
    rides: list[Day] = Field(max_length=2)


def evidence_window(data: Windows) -> Check:
    good = (
        data.linked
        and data.evidence
        and all(e.start <= e.day and (not e.end or e.day <= e.end) for e in data.evidence)
    )
    return Check(
        tool="evidence_window",
        level="ok" if good else "blocked",
        detail=f"核对 {len(data.evidence)} 条引用，适用日均在当时的有效期内。"
        if good
        else "缺少当晚依据，或适用日超出快照所列有效期。",
    )


def reconcile_amounts(data: CostLines) -> Check:
    def result(level, text):
        return Check(tool="reconcile_amounts", level=level, detail=text)

    if data.application:
        return result("manual", "这是事前预算申请，未发生实际报销。")
    if data.unknown or data.rail != data.rail_total:
        return result("blocked", "有未分配项目，或往返合计与申报不一致。")
    within = excess = 0
    for row in data.nights:
        if row.cap is None:
            return result("blocked", "存在未确定标准的住宿费用。")
        allowed = min(row.paid, row.cap)
        if row.within != allowed or row.excess != row.paid - allowed:
            return result("blocked", "逐晚的实付、限额与预审拆分不一致。")
        within += allowed
        excess += row.paid - allowed
    rail = data.rail or 0
    pending = 0 if data.rail_accepted else rail
    within += rail - pending
    known = within + excess + pending
    if (known, within, excess, pending) != (data.known, data.within, data.excess, data.pending):
        return result("blocked", "逐晚住宿加一次交通合计与四项快照不一致。")
    transit = f"交通合计 {cny(rail)} 元计一次" if rail else "无交通支出"
    return result(
        "manual" if pending or excess else "ok",
        f"{len(data.nights)} 晚住宿，{transit}。实付 {cny(known)} 元，标准内 {cny(within)} 元，超标 {cny(excess)} 元，待核 {cny(pending)} 元。",
    )


def coverage(data: Coverage) -> Check:
    if not data.coherent or data.declared + data.missing != data.required:
        return Check(tool="coverage", level="blocked", detail="材料清单与声明范围不一致。")
    return Check(
        tool="coverage",
        level="manual" if data.missing else "ok",
        detail=f"需要 {data.required} 项，已声明 {data.declared} 项，仍缺 {data.missing} 项。",
    )


def receipt_scope(data: Proof) -> Check:
    if not data.expenses:
        return Check(tool="receipt_scope", level="note", detail="出差申请无需在此核对实付票据。")
    if not data.complete:
        return Check(tool="receipt_scope", level="blocked", detail="尚未声明普通票据齐全。")
    return Check(
        tool="receipt_scope", level="note", detail=f"{data.unverified} 项材料来自本人声明，未验真。"
    )


def travel_dates(data: Journey) -> Check:
    def days(a, b):
        return (date.fromisoformat(b) - date.fromisoformat(a)).days

    ok = bool(data.start and data.end and data.start <= data.end)
    if ok and data.days is not None:
        ok = data.days == days(data.start, data.end) + 1
    if ok and (data.count or data.check_in or data.check_out):
        ok = bool(
            data.check_in
            and data.check_out
            and data.start <= data.check_in < data.check_out <= data.end
            and days(data.check_in, data.check_out) == data.count
        )
    if ok:
        ok = all(data.start <= ride <= data.end for ride in data.rides)
    return Check(
        tool="travel_dates",
        level="ok" if ok else "blocked",
        detail="行程起止、住宿和已提供的乘车日期一致。"
        if ok
        else "缺少行程日期或费用时间与行程冲突。",
    )


RIGHTS: dict[Reviewer, tuple[Tool, ...]] = {
    "policy": ("evidence_window", "reconcile_amounts"),
    "materials": ("coverage", "receipt_scope"),
    "itinerary": ("travel_dates",),
}
CHECKS = {
    fn.__name__: fn
    for fn in (evidence_window, reconcile_amounts, coverage, receipt_scope, travel_dates)
}


def fen(value: str | None) -> int | None:
    return None if value is None else int(Decimal(value) * 100)


def project(ticket: Ticket) -> dict[Tool, Model]:
    s = ticket.snapshot
    f, q, m = s.fields, s.summary, s.materials
    cites = {(c.clause_id, c.as_of) for c in s.citations}
    nights = q.nights if q else []
    required, declared, missing = set(m.required), set(m.declared), set(m.missing)
    expenses = s.kind == "expense_review"
    return {
        "evidence_window": Windows(
            evidence=[
                Window(day=c.as_of, start=c.effective_from, end=c.effective_to) for c in s.citations
            ],
            linked=all((night.clause_id, night.as_of) in cites for night in nights),
        ),
        "reconcile_amounts": CostLines(
            application=not expenses,
            nights=[
                NightLine(
                    paid=fen(n.paid_cny),
                    cap=fen(n.cap_cny),
                    within=fen(n.within_cny),
                    excess=fen(n.excess_cny),
                )
                for n in nights
            ],
            rail=fen(q.rail_cny) if q else None,
            rail_total=fen(f.train_round_trip_total_cny),
            rail_accepted=bool(
                q
                and q.rail_status == "estimated_within"
                and f.train_seat == "second"
                and f.receipt_status == "declared_complete"
            ),
            known=fen(q.known_cny) if q else None,
            within=fen(q.within_cny) if q else None,
            excess=fen(q.excess_cny) if q else None,
            pending=fen(q.pending_cny) if q else None,
            unknown=not q or bool(q.unknown_items),
        ),
        "coverage": Coverage(
            required=len(required),
            declared=len(declared),
            missing=len(missing),
            coherent=(
                required == declared | missing
                and not declared & missing
                and set(m.unverified) == declared
            ),
        ),
        "receipt_scope": Proof(
            expenses=expenses,
            complete=f.receipt_status == "declared_complete",
            unverified=len(m.unverified),
        ),
        "travel_dates": Journey(
            start=f.start_date,
            end=f.end_date,
            days=f.travel_days,
            check_in=f.check_in,
            check_out=f.check_out,
            count=len(nights),
            rides=f.rail_dates or [],
        ),
    }
