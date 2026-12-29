"""脱离 HTTP 和数据库，直接验证按分计算、输入边界和白名单技能。"""

import pytest

from backend.app.skills.amounts import calculate_expense, cny, split_average, to_fen


@pytest.mark.parametrize("raw", ["-1", "1e2", "0.001", "100000000", "1,000", True, 499.5])
def test_t09_reject_unsafe_amounts(raw):
    with pytest.raises(ValueError):
        to_fen(raw)


def test_t03_t06_t07_t26_fen_conservation_and_mixed_limits():
    assert to_fen("499.5") == 49950
    assert cny(None) is None and cny(0) == "0.00"
    assert split_average(100001, 2) == [50001, 50000]
    for count in (1, 2, 3, 7, 31, 366):
        for total in (0, 1, 99, 100001, 9999999999):
            prices = split_average(total, count)
            assert len(prices) == count and sum(prices) == total
            assert prices == sorted(prices, reverse=True) and prices[0] - prices[-1] <= 1
            limits = [[45000, None, 50000][i % 3] for i in range(count)]
            quote = calculate_expense(prices, limits, rail=86000, eligible="second")
            assert quote.known == quote.within + quote.excess + quote.pending == total + 86000
            assert quote.pending == sum(prices[1::3]) + 86000
    unallocated = calculate_expense([], [], unallocated=100000)
    assert not unallocated.lines and unallocated.known == unallocated.pending == 100000
    assert calculate_expense([40000, 60000], [50000, 50000]).within == 90000
    with pytest.raises(ValueError):
        calculate_expense([40000], [50000], unallocated=40000)


@pytest.mark.parametrize(
    "amount,nights", [(-1, 2), (1.5, 2), (True, 1), (123, False), (1, 1.5), (1, 0)]
)
def test_t09_t26_average_only_accepts_nonnegative_integer_fen_and_whole_nights(amount, nights):
    with pytest.raises(ValueError):
        split_average(amount, nights)


def test_t09_invalid_price_is_not_an_unknown_limit():
    with pytest.raises(ValueError):
        calculate_expense([None], [50000])
    with pytest.raises(ValueError):
        cny(-1)
    with pytest.raises(ValueError):
        cny(True)


def test_t04_t25_t27_conditions_do_not_inflate_totals():
    def quote(**kw):
        return calculate_expense(
            [48000, 48000], [50000, 50000], rail=86000, eligible="second", **kw
        )

    assert quote().conditional == 182000 and quote().pending == 86000
    assert quote(seat="other").conditional is None
    assert quote(seat="second").pending == 86000
    assert quote(seat="second", declared=True).within == 182000
    assert quote(seat="second", declared=True).pending == 0
    assert calculate_expense([], [], rail=None).rail is None
    assert calculate_expense([], [], rail=0).rail_status == "none"


def test_t04_t10_t18_compliance_separates_manual_review_from_missing_policy():
    from backend.app.schemas.contracts import ExpenseSummary
    from backend.app.skills.report import ComplianceInput, check_compliance

    summary = ExpenseSummary(
        known_cny="2160.00",
        within_cny="1000.00",
        excess_cny="300.00",
        pending_cny="860.00",
        conditional_cny=None,
        condition=None,
        estimated=False,
        nights=[],
        rail_cny="860.00",
        rail_status="manual",
        unknown_items=[],
    )
    result = check_compliance(ComplianceInput(summary, frozenset()))
    assert result.excess and result.manual and result.evidence_issue is None
    for errors, issue in [
        ({"no_evidence"}, "no_evidence"),
        ({"no_evidence", "conflict"}, "conflict"),
    ]:
        assert check_compliance(ComplianceInput(summary, frozenset(errors))).evidence_issue == issue


def test_t22_attachment_and_unverified_receipts():
    from backend.app.schemas.contracts import Fields
    from backend.app.skills.report import MaterialInput, check_materials

    rules = {"hotel": ["invoice", "stay_details"], "exception": ["explanation", "manager_approval"]}
    fields = Fields(receipt_status="declared_complete", declared_materials=["explanation"])
    items = check_materials(MaterialInput(rules, fields, ("hotel",), True))
    assert items.missing == ["manager_approval"]
    assert items.declared == items.unverified == ["invoice", "stay_details", "explanation"]
    ordinary = check_materials(MaterialInput(rules, fields, ("hotel",), False))
    assert ordinary.required == ["invoice", "stay_details"] and not ordinary.missing


def test_t11_report_demands_budget_and_uses_no_estimated_fares():
    from backend.app.schemas.contracts import Fields, Materials
    from backend.app.skills.report import (
        ComplianceInput,
        ReportInput,
        check_compliance,
        generate_report,
    )

    args = ReportInput(
        kind="trip_application",
        fields=Fields(
            city="上海",
            origin="长沙",
            purpose="项目验收",
            start_date="2026-12-28",
            end_date="2026-12-30",
        ),
        day="2026-12-27",
        summary=None,
        materials=Materials(required=[], missing=[], declared=[], unverified=[]),
        compliance=check_compliance(ComplianceInput(None, frozenset())),
        missing=["budget"],
        issues=[],
        citations=[],
        routes={"standard": "pending_review"},
        unallocated=False,
    )
    result = generate_report(args)
    assert result.status == "needs_info" and "预算" in result.question
    assert result.route == "blocked" and result.summary is None and result.ticket_status is None
    assert "车票" not in result.message and "预算" in result.message


def test_t04_t25_extraction_is_a_delta_and_keeps_the_unit():
    from datetime import date

    from backend.app.agents.extract import ExtractionInput, extract_expense
    from backend.app.schemas.contracts import Fields

    old = Fields(
        city="深圳", hotel_nights=2, hotel_rate_cny="650.00", train_round_trip_total_cny="860.00"
    )
    data = ExtractionInput(text="酒店改为每晚 480 元。", fields=old, kind="expense_review")
    result = extract_expense(data, date(2026, 12, 27), {"深圳"})
    assert result.patch == {"hotel_rate_cny": "480.00"}
    assert result.units == {"hotel_rate_cny": "元/晚"}
    assert not result.issues and not result.uncertain
    assert old.hotel_rate_cny == "650.00"


def test_t15_ticket_query_cannot_inject_owner():
    from pydantic import ValidationError

    from backend.app.schemas.contracts import TicketQuery

    assert TicketQuery(ticket_id="EC-0123456789AB").limit == 5
    with pytest.raises(ValidationError):
        TicketQuery(owner_id="emp_b")
