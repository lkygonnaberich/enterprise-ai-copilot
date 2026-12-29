"""确定性预审。字段缺失、证据不足、制度冲突、人工判断有独立出口。"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from ..rag.search import Catalog, Evidence
from ..schemas.contracts import Citation, ExpenseSummary, Fields, Night
from .amounts import calculate_expense, cny, split_average, to_fen
from .registry import Tools
from .report import (
    ComplianceInput,
    MaterialInput,
    ReportInput,
    Review,
    check_compliance,
    check_materials,
    generate_report,
)


def application_day(kind: str, citations: list[Citation]) -> date | None:
    """原申请日只取流程和材料的共同适用日，不能借用住宿日或服务重启日。"""
    expected = {"FLOW"} if kind == "trip_application" else {"FLOW", "CLAIM"}
    refs = [c for c in citations if c.document_id in {"CLAIM", "FLOW"}]
    if len(refs) != len(expected) or {c.document_id for c in refs} != expected:
        return None
    days = {c.as_of for c in refs}
    if len(days) != 1:
        return None
    try:
        return date.fromisoformat(days.pop())
    except ValueError:
        return None


@dataclass
class References:
    catalog: Catalog
    citations: dict[tuple[str, str], Citation] = field(default_factory=dict)
    errors: set[str] = field(default_factory=set)

    def pick(self, category: str, day: str, city: str | None = None) -> Evidence | None:
        if category == "hotel" and not city:
            return None
        matches = self.catalog.exact(category, day, city)
        for entry in matches:
            self.citations[(entry.meta["chunk_id"], day)] = entry.cite(day)
        if len(matches) != 1:
            self.errors.add("conflict" if matches else "no_evidence")
            return None
        return matches[0]


@dataclass
class Charges:
    prices: list[int] = field(default_factory=list)
    caps: list[int | None] = field(default_factory=list)
    rows: list[tuple[str | None, str, str | None]] = field(default_factory=list)
    unallocated: int | None = None
    rail: int | None = None
    eligible: str | None = None


def prepare_hotel(
    fields: Fields,
    today: str,
    refs: References,
    charges: Charges,
    missing: list[str],
    issues: list[str],
) -> None:
    check_in = date.fromisoformat(fields.check_in) if fields.check_in else None
    check_out = date.fromisoformat(fields.check_out) if fields.check_out else None
    count = fields.hotel_nights
    if check_in and check_out:
        diff = (check_out - check_in).days
        if diff <= 0:
            issues.append("travel_dates")
            return
        if diff > 366 or (count is not None and count != diff):
            issues.append("hotel_nights")
            return
        count = diff
    if count is None and fields.hotel_rates_cny:
        count = len(fields.hotel_rates_cny)
    if count is None:
        missing.append("hotel_nights")
    if count == 0:
        issues.append("hotel_nights")
        return
    if (fields.check_in and fields.start_date and fields.check_in < fields.start_date) or (
        fields.check_out and fields.end_date and fields.check_out > fields.end_date
    ):
        issues.append("travel_dates")
    rates = fields.hotel_rates_cny
    if sum(v is not None for v in (rates, fields.hotel_rate_cny, fields.hotel_total_cny)) > 1:
        issues.append("hotel_rates_cny")
        return
    if rates:
        if len(rates) != count:
            issues.append("hotel_nights")
            return
        charges.prices = [to_fen(p) for p in rates]
    elif fields.hotel_rate_cny is not None and count:
        charges.prices = [to_fen(fields.hotel_rate_cny)] * count
    elif fields.hotel_total_cny is not None:
        total = to_fen(fields.hotel_total_cny)
        if count and (count == 1 or fields.average_confirmed):
            charges.prices = split_average(total, count)
        else:
            charges.unallocated = total
            missing.append("hotel_rates_cny")
    elif fields.hotel_rate_cny is None:
        missing.append("hotel_rates_cny")
    for i in range(len(charges.prices)):
        try:
            actual = (check_in + timedelta(days=i)).isoformat() if check_in else None
        except OverflowError:
            actual = None
            issues.append("travel_dates")
        day = actual or today
        rule = refs.pick("hotel", day, fields.city)
        cap = to_fen(rule.data["limits_cny"][fields.city]) if rule else None
        charges.caps.append(cap)
        charges.rows.append((actual, day, rule.meta["clause_id"] if rule else None))
    if not charges.prices and fields.city:
        refs.pick("hotel", fields.check_in or today, fields.city)
    if not check_in:
        missing.append("check_in")
    if not check_out:
        missing.append("check_out")


def prepare_rail(
    fields: Fields,
    today: str,
    refs: References,
    charges: Charges,
    missing: list[str],
    issues: list[str],
) -> None:
    if fields.train_round_trip_total_cny is None:
        missing.append("train_round_trip_total_cny")
    else:
        charges.rail = to_fen(fields.train_round_trip_total_cny)
    if not fields.train_seat:
        missing.append("train_seat")
    if not fields.rail_dates:
        missing.append("rail_dates")
    dates = fields.rail_dates or [today]
    if fields.rail_dates and (
        dates != sorted(dates)
        or (fields.start_date and dates[0] < fields.start_date)
        or (fields.end_date and dates[-1] > fields.end_date)
    ):
        issues.append("rail_dates")
    rules = [refs.pick("rail", d) for d in dates]
    if all(rules):
        if len({r.meta["clause_id"] for r in rules}) > 1:
            issues.append("rail_dates")
        else:
            charges.eligible = rules[0].data["eligible_seat"]


def make_summary(f: Fields, charges: Charges, rail_scope: bool, tools: Tools) -> ExpenseSummary:
    seat = {"second": "二等座", "other": "其他席别"}.get(f.train_seat, "未说明席别")
    lodging = (
        "逐晚明细"
        if f.hotel_rates_cny
        else "每晚单价"
        if f.hotel_rate_cny
        else "住宿合计"
        if f.hotel_total_cny
        else "未填住宿"
    )
    inputs = f"{lodging} · {seat}" if rail_scope else lodging
    with tools.step("calculate_expense", label=f"{len(charges.prices)} 晚", inputs=inputs) as log:
        q = calculate_expense(
            charges.prices,
            charges.caps,
            unallocated=charges.unallocated,
            rail=charges.rail,
            seat=f.train_seat,
            declared=f.receipt_status == "declared_complete",
            eligible=charges.eligible,
        )
        unknown = []
        if (
            not charges.prices
            and charges.unallocated is None
            and f.expense_scope != "rail"
            and f.hotel_total_cny != "0.00"
        ):
            unknown.append("hotel")
        if charges.rail is None and rail_scope:
            unknown.append("rail")
        any_known = bool(q.lines) or charges.rail is not None or charges.unallocated is not None
        nights = [
            Night(
                night_index=i,
                stay_date=info[0],
                as_of=info[1],
                paid_cny=cny(line.paid),
                cap_cny=cny(line.cap),
                within_cny=cny(line.within),
                excess_cny=cny(line.excess),
                clause_id=info[2],
                formula=f"min({cny(line.paid)}, {cny(line.cap)})"
                if line.cap is not None
                else "缺少适用标准",
            )
            for i, (line, info) in enumerate(zip(q.lines, charges.rows, strict=True), 1)
        ]
        summary = ExpenseSummary(
            known_cny=cny(q.known) if any_known else None,
            within_cny=cny(q.within) if any_known else None,
            excess_cny=cny(q.excess) if any_known else None,
            pending_cny=cny(q.pending) if any_known else None,
            conditional_cny=cny(q.conditional),
            condition="高铁为二等座且票据有效" if q.conditional is not None else None,
            estimated=any(n.stay_date is None for n in nights)
            or (bool(charges.rail) and not f.rail_dates),
            unknown_items=unknown,
            nights=nights,
            rail_cny=cny(q.rail),
            rail_status=q.rail_status if rail_scope or charges.rail == 0 else "not_in_scope",
        )
        log.update(
            known_cny=summary.known_cny,
            within_cny=summary.within_cny,
            excess_cny=summary.excess_cny,
            pending_cny=summary.pending_cny,
            detail=f"超标 {summary.excess_cny} 元" if any_known else "待补金额",
        )
        return summary


def review(
    fields: Fields,
    kind: str,
    catalog: Catalog,
    today: date,
    *,
    tools: Tools | None = None,
    issues: list[str] | None = None,
    uncertain: list[str] | None = None,
) -> Review:
    tools = tools or Tools()
    f = fields
    issues = list(issues or [])
    missing = list(uncertain or [])
    refs = References(catalog)
    trip = kind == "trip_application"
    day = today.isoformat()
    hotel = f.expense_scope != "rail" and not (
        f.hotel_nights == 0
        and f.hotel_total_cny == "0.00"
        and not f.hotel_rate_cny
        and not f.hotel_rates_cny
    )
    rail = f.expense_scope != "hotel" and f.train_round_trip_total_cny != "0.00"
    has_hotel = any(
        v is not None
        for v in (
            f.hotel_nights,
            f.hotel_rate_cny,
            f.hotel_rates_cny,
            f.hotel_total_cny,
            f.check_in,
            f.check_out,
        )
    )
    has_rail = "train_round_trip_total_cny" in missing or any(
        v is not None for v in (f.train_seat, f.train_round_trip_total_cny, f.rail_dates)
    )
    if not f.city:
        missing.append("city")
    if f.start_date and f.end_date:
        actual = (date.fromisoformat(f.end_date) - date.fromisoformat(f.start_date)).days + 1
        if actual < 1 or (f.travel_days is not None and f.travel_days != actual):
            issues.append("travel_dates")
    if "unsupported_scope" in missing:
        refs.errors.add("no_evidence")
    if f.city and f.city not in catalog.cities:
        refs.errors.add("no_evidence")
    charges = Charges(rail=0 if f.train_round_trip_total_cny == "0.00" else None)
    categories = []
    with tools.step(
        "search_policy",
        label=f.city if f.city in catalog.cities else "按适用范围",
        inputs="按实际住宿日" if f.check_in else f"参考日 {day}",
    ) as log:
        flow = refs.pick("flow", day)
        claim = None
        if trip:
            for key in ("origin", "budget"):
                if not getattr(f, key):
                    missing.append(key)
        else:
            claim = refs.pick("claim", day)
            if not hotel and not rail:
                missing.append("charges")
            if hotel and (has_hotel or f.expense_scope or not has_rail):
                prepare_hotel(f, day, refs, charges, missing, issues)
                categories.append("hotel")
            if rail and (has_rail or f.expense_scope):
                prepare_rail(f, day, refs, charges, missing, issues)
                categories.append("rail")
            # 列举实付项目是预审输入，正式申请还需要本人明确申报范围。
            if not f.expense_scope:
                missing.append("expense_scope")
            # 境外、外币或非适用人员不能借用同名城市或境内高铁规则。
            if "unsupported_scope" in missing or f.city and f.city not in catalog.cities:
                charges.caps = [None] * len(charges.prices)
                charges.rows = [(actual, as_of, None) for actual, as_of, _ in charges.rows]
                charges.eligible = None
                refs.citations.clear()
            if (
                f.average_confirmed
                and f.hotel_total_cny
                and len({row[2] for row in charges.rows}) > 1
                and not f.allocation_confirmed
            ):
                missing.append("allocation_confirmed")
        log["detail"] = f"{len(refs.citations)} 条适用记录"
        log["clause_ids"] = list(dict.fromkeys(c.clause_id for c in refs.citations.values()))
    summary = None if trip else make_summary(f, charges, rail, tools)

    with tools.step("check_compliance", inputs=f"已核对 {len(refs.citations)} 条依据") as log:
        compliance = check_compliance(ComplianceInput(summary, frozenset(refs.errors)))
        log["detail"] = compliance.detail
    with tools.step(
        "check_materials",
        inputs="已声明票据齐全" if f.receipt_status == "declared_complete" else "票据待核",
    ) as log:
        rules = claim.data["materials"] if claim else {}
        materials = check_materials(MaterialInput(rules, f, tuple(categories), compliance.excess))
        log["detail"] = f"尚缺 {len(materials.missing)} 项材料"
    with tools.step("generate_report", inputs="出差申请" if trip else "费用预审") as log:
        result = generate_report(
            ReportInput(
                kind=kind,
                fields=f,
                day=day,
                summary=summary,
                materials=materials,
                compliance=compliance,
                missing=missing,
                issues=issues,
                citations=list(refs.citations.values()),
                routes=flow.data["routes"] if flow else {},
                unallocated=charges.unallocated is not None,
            )
        )
        log["detail"] = {
            "blocked": "保存待补草稿",
            "standard": "可预览普通申请",
            "exception": "仅可申请例外复核",
        }[result.route]
        return result
