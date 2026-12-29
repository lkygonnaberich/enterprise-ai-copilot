"""向显式配置的兼容端点发送固定虚构样本，保存脱敏协议证据。"""

import argparse
import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.app.core import Config, stamp
from backend.tests.conftest import connect, log_in
from backend.tests.flows import (
    API,
    CORRECT,
    EXAMPLE,
    amounts,
    count,
    preview,
    session,
    start,
    success,
    talk,
)


def probe(config: Config, *, boundaries: bool = False) -> dict:
    if config.actual_mode != "llm":
        raise SystemExit("需显式启用 llm 并配置自己的模型服务。")
    result = {
        "started_at": stamp(),
        "model": config.llm_model,
        "temperature": 0,
        "business_day": "2026-12-27",
        "budget_seconds": config.timeout,
        "call_limit_seconds": config.llm_timeout,
        "source": "model",
        "turns": [],
    }
    with TemporaryDirectory() as folder:
        cfg = replace(
            config,
            branch_database_url="",
            redis_url="",
            database_url="sqlite:///" + str(Path(folder) / "synthetic.sqlite"),
            demo_auth=True,
            embedding_backend="none",
            rerank_enabled=False,
            retrieval_mode="bm25",
            clock=lambda: datetime.fromisoformat("2026-12-27T02:00:00+00:00"),
        )
        with connect(cfg) as c:
            c.headers.update(log_in(c))
            sid = start(c)
            turns = [
                ("review", EXAMPLE),
                ("edit", CORRECT),
                ("policy", "深圳的住宿标准是多少？"),
            ]
            if boundaries:
                turns += [
                    ("rail", "动车来回总价会算几次？"),
                    ("abstain", "东京住宿标准多少？"),
                ]
            last_draft = None
            for step, query in turns:
                done = talk(c, sid, query)
                run = success(c.get(API + "/runs/" + done["run_id"]))
                record = {
                    k: run[k]
                    for k in (
                        "run_id",
                        "actual_mode",
                        "status",
                        "nodes",
                        "model_calls",
                        "degraded_reason",
                    )
                    if k in run
                }
                record.update(
                    case=step,
                    question=query,
                    tools=[v["tool"] for v in run["tools"]],
                    clauses=list(
                        dict.fromkeys(v["clause_id"] for v in run["citations"])
                    ),
                )
                if step in ("review", "edit"):
                    last_draft = preview(c, sid)["draft"]
                    record["amounts_cny"] = list(amounts(last_draft))
                else:
                    record["answer"] = session(c, sid)["messages"][-1]["body"]
                    record["draft_unchanged"] = preview(c, sid)["draft"] == last_draft
                result["turns"].append(record)
                print(
                    step,
                    done["actual_mode"],
                    done["status"],
                    done.get("degraded_reason", ""),
                    len(run.get("model_calls", [])),
                    flush=True,
                )
            result["tickets"] = count(c, "tickets")
            assert result["tickets"] == 0
    result["ended_at"] = stamp()
    return result


def validate(result: dict) -> None:
    by_case = {turn["case"]: turn for turn in result["turns"]}
    if not all(
        turn["actual_mode"] == "llm"
        and turn["model_calls"]
        and all(
            c["source"] == "model"
            and c["status"] == "ok"
            and ("tool_call_id" not in c or c["paired"])
            for c in turn["model_calls"]
        )
        for turn in result["turns"]
    ):
        raise SystemExit("部分请求已降级或工具未配对，详见记录。")
    assert result["tickets"] == 0
    assert sum(bool(c.get("paired")) for c in by_case["review"]["model_calls"]) >= 2
    assert by_case["review"]["amounts_cny"] == [
        "2160.00",
        "1000.00",
        "300.00",
        "860.00",
    ]
    assert by_case["edit"]["amounts_cny"] == ["1820.00", "960.00", "0.00", "860.00"]
    assert by_case["policy"]["clauses"] == ["TRAVEL-v2.1-12"]
    assert "深圳住宿上限为 500.00 元/晚" in by_case["policy"]["answer"]
    assert all(turn["draft_unchanged"] for turn in result["turns"] if "answer" in turn)
    if "rail" in by_case:
        assert by_case["rail"]["clauses"] == ["RAIL-v1.0-04"]
        assert "往返合计只计一次" in by_case["rail"]["answer"]
        assert "算两次" not in by_case["rail"]["answer"]
        refusal = by_case["abstain"]
        assert refusal["status"] == "no_evidence" and not refusal["clauses"]
        assert "缺少境外差旅制度" in refusal["answer"] and "元" not in refusal["answer"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--boundaries", action="store_true", help="另测动车往返合计和境外拒答"
    )
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("输出文件已存在，请指定新路径。")
    result = probe(Config.load(), boundaries=args.boundaries)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2, ensure_ascii=False)
        out.write("\n")
    validate(result)


if __name__ == "__main__":
    main()
