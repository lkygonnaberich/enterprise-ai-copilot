"""所有均值显式保留分母。空组没有实测值。"""

import math
from collections.abc import Iterable


def mean(values: Iterable[float]) -> float | None:
    nums = list(values)
    return round(math.fsum(nums) / len(nums), 6) if nums else None


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    if not 0 < fraction <= 1:
        raise ValueError("分位点须大于 0 且不超过 1")
    return round(sorted(values)[math.ceil(len(values) * fraction) - 1], 3)


def retrieve(gold: list[str], ranked: list[str]) -> dict:
    target = set(gold)
    if not target:
        return {}
    order = list(dict.fromkeys(ranked))[:10]
    first = next((1 / i for i, key in enumerate(order, 1) if key in target), 0.0)
    return {
        "mrr_at_10": first,
        **{
            f"recall_at_{k}": len(target.intersection(order[:k])) / len(target)
            for k in (1, 3, 5)
        },
    }


def aggregate(rows: list[dict], keys: list[str]) -> tuple[dict, dict]:
    metrics, denominators = {}, {}
    for key in keys:
        values = [r["metrics"][key] for r in rows if r["metrics"].get(key) is not None]
        denominators[key] = len(values)
        metrics[key] = mean(values)
    for key in ("first_ms", "done_ms", "retrieval_ms", "rerank_ms"):
        times = [r[key] for r in rows if r.get(key) is not None]
        if times:
            for label, fraction in [("p50", 0.5), ("p95", 0.95)]:
                name = f"{key}_{label}"
                denominators[name] = len(times)
                metrics[name] = percentile(times, fraction)
    return metrics, denominators
