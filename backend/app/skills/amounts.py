"""无数据库、时钟或模型依赖。只有在输入和规则都明确时才把待核转为标准内。"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal


def to_fen(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,2})?", value):
        raise ValueError("INVALID_MONEY")
    return int(Decimal(value) * 100)


def _check_fen(value: int) -> None:
    # Python 的 bool 是 int 的子类，不能用 isinstance(value, int) 接受它。
    if type(value) is not int or value < 0:
        raise ValueError("INVALID_MONEY")


def cny(fen: int | None) -> str | None:
    if fen is None:
        return None
    _check_fen(fen)
    return f"{fen // 100}.{fen % 100:02d}"


def split_average(total: int, nights: int) -> list[int]:
    _check_fen(total)
    if type(nights) is not int or nights < 1:
        raise ValueError("INVALID_NIGHTS")
    quotient, remainder = divmod(total, nights)
    return [quotient + (i < remainder) for i in range(nights)]


@dataclass(frozen=True)
class Line:
    paid: int
    cap: int | None
    within: int | None
    excess: int | None


@dataclass(frozen=True)
class Quote:
    lines: tuple[Line, ...]
    rail: int | None
    known: int
    within: int
    excess: int
    pending: int
    conditional: int | None
    rail_status: str


def calculate_expense(
    prices: Sequence[int],
    limits: Sequence[int | None],
    *,
    unallocated: int | None = None,
    rail: int | None = None,
    seat: str | None = None,
    declared: bool = False,
    eligible: str | None = None,
) -> Quote:
    """住宿未拆分的合计仅记待核，严禁与逐晚实付同时记账。"""
    if len(prices) != len(limits) or (prices and unallocated is not None):
        raise ValueError("NEED_NIGHTLY_RATES")
    for value in prices:
        _check_fen(value)
    for value in (*limits, rail, unallocated):
        if value is not None:
            _check_fen(value)
    lines = []
    within = excess = 0
    pending = unallocated or 0
    for paid, cap in zip(prices, limits, strict=True):
        if cap is None:
            pending += paid
            lines.append(Line(paid, None, None, None))
        else:
            accepted = min(paid, cap)
            within += accepted
            excess += paid - accepted
            lines.append(Line(paid, cap, accepted, paid - accepted))
    conditional = None
    status = "unknown"
    if rail is not None:
        if rail == 0:
            status = "none"
        elif eligible and seat == eligible and declared:
            within += rail
            status = "estimated_within"
        else:
            pending += rail
            if eligible and seat in (None, eligible):
                status = "pending"
                if pending == rail:
                    conditional = within + rail
            else:
                status = "manual"
    return Quote(
        tuple(lines), rail, within + excess + pending, within, excess, pending, conditional, status
    )
