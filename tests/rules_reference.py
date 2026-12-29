"""兼容阶段 A 独立算例的适配器。计算与运行服务共用同一纯函数。"""
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.skills.amounts import calculate_expense, to_fen


def quote_stay(policies, city, check_in, nights, prices, *, rail=None, seat=None, declared=False):
    if type(nights) is not int or nights <= 0:
        raise ValueError("INVALID_NIGHTS")
    if isinstance(prices,(str,bytes)) or len(prices)!=nights:
        raise ValueError("NEED_NIGHTLY_RATES")
    rules=tuple(policies)

    def select(doc, day):
        matches=[r for r in rules if r["document_id"]==doc
                 and r["effective_from"]<=day.isoformat()<=(r["effective_to"] or "9999-12-31")
                 and (doc!="TRAVEL" or city in r["limits_cny"])]
        if len(matches)!=1:
            raise ValueError("POLICY_CONFLICT" if matches else "NO_POLICY")
        return matches[0]

    selected=[select("TRAVEL",check_in+timedelta(days=i)) for i in range(nights)]
    caps=[to_fen(rule["limits_cny"][city]) for rule in selected]
    q=calculate_expense([to_fen(p) for p in prices],caps,rail=to_fen(rail) if rail is not None else None,
                        seat=seat,declared=declared,eligible=select("RAIL",check_in)["eligible_seat"] if rail else None)
    return SimpleNamespace(**vars(q),nights=tuple((line.cap,rule["clause_id"]) for line,rule in zip(q.lines,selected,strict=True)))
