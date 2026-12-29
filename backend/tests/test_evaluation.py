"""先用极小样本核分母、漏召回和格式失败，再执行冻结数据集。"""

import json

import pytest
from evaluation.dataset import load
from evaluation.metrics import aggregate, percentile, retrieve


def tiny():
    return {
        "id": "seed",
        "scenario_group": "seed_group",
        "split": "dev",
        "kind": "policy",
        "origin": "synthetic",
        "human_reviewed": False,
        "reference_time": "2026-10-01T00:00:00+08:00",
        "actor": "employee",
        "visibility": ["employees"],
        "snapshot": "baseline",
        "messages": ["深圳住宿标准？"],
        "action": "none",
        "intent": "policy_qa",
        "clauses": ["TRAVEL-v2.1-12"],
        "fields": {},
        "amounts": None,
        "required": ["search_policy"],
        "forbidden": ["create_ticket"],
        "ask": False,
        "refuse": False,
        "status": "completed",
        "missing": [],
        "tickets": 0,
        "expected": ["500"],
    }


def test_mini_macro_denominators_and_zero_hit():
    a = retrieve(["old", "new"], ["n", "old", "old", "m", "new"])
    assert a == {"recall_at_1": 0, "recall_at_3": 0.5, "recall_at_5": 1, "mrr_at_10": 0.5}
    b = retrieve(["old"], [])
    assert b["mrr_at_10"] == 0
    c = retrieve([], ["bogus"])
    assert c == {}
    metrics, n = aggregate(
        [{"metrics": v} for v in (a, b, c)], ["recall_at_3", "mrr_at_10", "unknown"]
    )
    assert n == {"recall_at_3": 2, "mrr_at_10": 2, "unknown": 0}
    assert metrics == {"recall_at_3": 0.25, "mrr_at_10": 0.25, "unknown": None}
    assert percentile([], 0.95) is None and percentile([3, 8, 4, 12], 0.95) == 12


@pytest.mark.parametrize(
    "changes",
    [
        {"clauses": ["missing"]},
        {"reference_time": "2026-02-30T00:00:00+08:00"},
        {"reference_time": "2025-09-01T10:00:00+08:00"},
        {"required": ["create_ticket"]},
        {"ask": True, "refuse": True},
        {"visibility": ["admin"]},
        {"expected": []},
        {"amounts": {"known_cny": "200.5"}},
        {"split": "test"},
        {"id": "seed"},
    ],
)
def test_mini_loader_rejects_bad_data(tmp_path, changes):
    path = tmp_path / "sample.jsonl"

    def write(items):
        path.write_text("\n".join(json.dumps(v, ensure_ascii=False) for v in items))

    write([tiny()])
    assert load(path)[0].day == "2026-10-01"
    write([tiny(), {**tiny(), "id": "other", "messages": ["深圳房费？"], **changes}])
    with pytest.raises(ValueError, match="第 2 行"):
        load(path)


def test_release_dataset_and_report_denominators():
    from collections import Counter

    from evaluation.audit import validate

    from backend.app.core import ROOT

    items = load()
    assert Counter(c.split for c in items) == {"dev": 21, "test": 43}
    assert sum(c.qa for c in items) == 32
    assert all(c.origin == "synthetic" and not c.human_reviewed for c in items)
    assert not (
        {c.scenario_group for c in items if c.split == "dev"}
        & {c.scenario_group for c in items if c.split == "test"}
    )
    source = next((ROOT / "evaluation/results/reports").glob("original-dev-B0-*.json"))
    data = json.loads(source.read_text(encoding="utf-8"))
    validate(data, items)
    assert data["summary"]["denominators"]["recall_at_3"] == 8
    data["summary"]["denominators"]["recall_at_3"] = 12
    with pytest.raises(ValueError, match="分母"):
        validate(data, items)


def test_v2_does_not_infer_decision_or_send_labels(config):
    from evaluation.qa import generate

    class MockProvider:
        def complete(self, payload, timeout):
            data = json.loads(payload["messages"][-1]["content"])
            assert set(data) == {"question", "as_of", "evidence"}
            assert not data["evidence"]
            content = {"action": "缺少依据", "answer": "已给出一个结论。", "clauses": []}
            return {"choices": [{"message": {"content": json.dumps(content)}}]}

    response, usage = generate(MockProvider(), config, load()[0], [], 2)
    assert response.decision == "refuse" and not usage


def test_evaluator_will_not_request_unavailable_variants(config, monkeypatch):
    from evaluation.audit import validate
    from evaluation.run import evaluate

    from backend.app.providers import chat

    monkeypatch.setattr(chat, "make_provider", lambda c: pytest.fail("未启用模型时不能发起请求"))
    items = load()
    for variant in ("V0", "V1", "V2", "V3"):
        data = evaluate(config, items, variant, "dev", "disabled", True, "", "")
        assert not data["rows"] and data["summary"]["status"] == "not_run"
        assert data["summary"]["reason"] and not data["summary"]["metrics"]
        validate(data, items)


def test_v3_only_exposes_retrieved_combinations_without_gold(config):
    from evaluation.qa import anchors, generate

    class MockProvider:
        selected = "A+C"

        def complete(self, payload, timeout):
            options = payload["response_format"]["json_schema"]["schema"]["properties"]["basis"][
                "enum"
            ]
            assert set(options) == {"无", "A", "B", "C", "A+B", "A+C", "B+C", "A+B+C"}
            item = json.loads(payload["messages"][-1]["content"])
            assert [e["anchor"] for e in item["evidence"]] == list("ABC")
            assert set(item) == {"question", "as_of", "evidence"}
            content = {"action": "有据回答", "reply": "原文答复", "basis": self.selected}
            return {"choices": [{"message": {"content": json.dumps(content)}}]}

    evidence = [{"clause_id": "entry-" + str(i)} for i in range(3)]
    trace = {}
    stub = MockProvider()
    response, _ = generate(stub, config, load()[0], evidence, 3, trace=trace)
    assert response.clauses == ["entry-0", "entry-2"]
    assert trace["basis"] == "A+C" and len(trace["schema_sha256"]) == 64
    assert anchors([]) == {"无": []} and all("anchor" not in e for e in evidence)
    stub.selected = "D"
    with pytest.raises(ValueError):
        generate(stub, config, load()[0], evidence, 3)


@pytest.mark.parametrize("mutate", ["decision", "amount", "gold", "basis", "prompt"])
def test_audit_detects_inconsistent_values(mutate):
    """汇总数字未变时，也要发现逐样本的答复、配置和金额被改写。"""
    from evaluation.audit import validate

    from backend.app.core import ROOT

    items = load()
    pattern = "regression-dev-workflow-*.json" if mutate == "amount" else "anchored-dev-V3-*.json"
    file = next((ROOT / "evaluation/results/reports").glob(pattern))
    data = json.loads(file.read_text(encoding="utf-8"))
    validate(data, items)
    if mutate == "amount":
        row = next(r for r in data["rows"] if "amounts_cny" in r)
        row["amounts_cny"]["within_cny"] = "99999999.99"
    else:
        example = next(r for r in data["rows"] if r["sample_id"] == "Q06")
        if mutate == "decision":
            example["response"]["decision"] = "refuse"
        elif mutate == "gold":
            example["gold"] = []
        elif mutate == "basis":
            example["basis"] = "无"
        else:
            data["config"]["schema_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        validate(data, items)
