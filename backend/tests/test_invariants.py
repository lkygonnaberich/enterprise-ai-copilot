"""按已确认的业务算例独立构造期望，不从生产计算结果反推出期望。"""

from datetime import date, timedelta
from itertools import product
from random import Random

from backend.app.rag.search import visible_catalog
from backend.app.schemas.contracts import Fields
from backend.app.skills.amounts import calculate_expense, split_average
from backend.app.skills.review import review


def money(fen: int) -> str:
    return f"{fen // 100}.{fen % 100:02d}"


def test_t06_t07_t26_t27_aggregate_conservation():
    rng = Random(20261227)
    for case in range(10_000):
        nights = rng.randint(1, 366)
        total = rng.randint(0, 9_999_999_999)
        paid = split_average(total, nights)
        assert len(paid) == nights and sum(paid) == total, case
        assert paid == sorted(paid, reverse=True) and paid[0] - paid[-1] <= 1, case
        caps = [rng.choice([None, 32000, 33000, 35000, 38000, 45000, 50000, 55000]) for _ in paid]
        rail = rng.choice([None, 0, 9101, 86000, 9_999_999_999])
        declared = bool(case % 2)
        seat = rng.choice([None, "second", "other"])
        quote = calculate_expense(
            paid, caps, rail=rail, seat=seat, declared=declared, eligible="second"
        )

        # 缺依据的当晚全额待核，超标与待核不能重叠，条件金额不能再次计入支出。
        excess = sum(max(0, p - c) for p, c in zip(paid, caps, strict=True) if c is not None)
        pending = sum(p for p, c in zip(paid, caps, strict=True) if c is None)
        if seat != "second" or not declared:
            pending += rail or 0
        assert quote.known == quote.within + quote.excess + quote.pending == total + (rail or 0), (
            case
        )
        assert (quote.excess, quote.pending) == (excess, pending), case


def test_t01_t02_t03_t22_t27_four_cities_and_version_switch(client):
    db = client.app.state.db
    with db.read() as conn:
        catalog = visible_catalog(conn, db, "employee")
    # 来自任务书的独立预期，单位为分。制度变更时先核对新旧边界。
    expected = {
        "深圳": (45000, 50000),
        "上海": (50000, 55000),
        "长沙": (32000, 35000),
        "武汉": (33000, 38000),
    }
    switch = date(2026, 10, 1)
    rng = Random(20261227)
    cases = product(
        expected,
        range(-4, 4),
        (1, 2, 3, 4, 6),
        (0, 86525),
        ("second", "other", None),
        (True, False),
    )
    for city, offset, nights, rail, seat, declared in cases:
        start = switch + timedelta(days=offset)
        end = start + timedelta(days=nights)
        days = [start + timedelta(days=i) for i in range(nights)]
        caps = [expected[city][day >= switch] for day in days]
        prices = [cap + rng.choice([-5000, -1, 0, 1, 5000, 12050]) for cap in caps]
        fields = Fields(
            city=city,
            start_date=str(start),
            end_date=str(end),
            check_in=str(start),
            check_out=str(end),
            hotel_rates_cny=[money(p) for p in prices],
            purpose="项目验收",
            expense_scope="hotel_and_rail" if rail else "hotel",
            train_round_trip_total_cny=money(rail),
            train_seat=seat,
            rail_dates=[str(start), str(end)] if rail else None,
            receipt_status="declared_complete" if declared else "incomplete",
        )
        result = review(fields, "expense_review", catalog, date(2026, 12, 27))
        summary = result.summary
        assert summary is not None
        known = sum(prices) + rail
        excess = sum(max(0, p - c) for p, c in zip(prices, caps, strict=True))
        pending = rail if seat != "second" or not declared else 0
        assert (summary.known_cny, summary.within_cny, summary.excess_cny, summary.pending_cny) == (
            money(known),
            money(known - excess - pending),
            money(excess),
            money(pending),
        ), fields
        assert [night.stay_date for night in summary.nights] == [str(day) for day in days]
        assert [night.cap_cny for night in summary.nights] == [money(cap) for cap in caps]
        assert [night.clause_id for night in summary.nights] == [
            "TRAVEL-v2.1-12" if day >= switch else "TRAVEL-v2.0-12" for day in days
        ]
        if not declared or (rail and seat != "second"):
            assert result.route == "blocked", fields
        else:
            assert result.route == ("exception" if excess else "standard"), fields
