"""E01 复核对照。以同一组已确认的虚构快照比较单流程、串行与并行，独立验证 stdio。"""

import argparse
import asyncio
import json
import platform
import sys
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from backend.app.agents.reviewer import PLAN
from backend.app.core import ROOT, Config, stamp
from backend.app.providers.review_mcp import check_directory, invoke
from backend.app.skills.checks import RIGHTS, Proof
from backend.tests.conftest import connect, log_in
from backend.tests.flows import (
    API,
    BUDGET,
    CORRECT,
    EXAMPLE,
    FINISH,
    SEAT,
    TRIP,
    confirm,
    count,
    preview,
    start,
    success,
)

CASES = [
    ("edit", (EXAMPLE, CORRECT, SEAT, FINISH), "clear", "1820.00"),
    ("over", (EXAMPLE, SEAT, FINISH), "manual", "2160.00"),
    (
        "boundary",
        (
            "深圳2026年9月30日出发当天入住，10月2日退房返回，每晚480元，只报住宿，项目验收，普通票据齐全。",
        ),
        "manual",
        "960.00",
    ),
    (
        "hotel",
        (
            "深圳2026年12月20日出发当天入住，22日退房返回，每晚499.50元，只报住宿，项目验收，普通票据齐全。",
        ),
        "clear",
        "999.00",
    ),
    (
        "rail",
        (
            "2026年12月20日去深圳做项目验收，22日返回，去回当天坐高铁二等座，往返共860元，只报交通，普通票据齐全。",
        ),
        "clear",
        "860.00",
    ),
    ("budget", (TRIP, BUDGET), "manual", None),
]
FLOW = API + "/review/workflow"


async def stdio_check() -> dict:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-B", "-m", "backend.app.providers.review_mcp", "materials"],
        cwd=ROOT,
    )
    async with (
        asyncio.timeout(30),
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        hello = await session.initialize()
        await check_directory(session, "materials")
        result = await invoke(
            session,
            "materials",
            "receipt_scope",
            Proof(expenses=True, complete=True, unverified=2),
        )
        denied = await session.call_tool("create_ticket", {})
        return {
            "protocol": hello.protocolVersion,
            "allowed": list(RIGHTS["materials"]),
            "result": result.level,
            "write_denied": denied.isError,
        }


def probe(model: Config | None = None) -> dict:
    data = {
        "started_at": stamp(),
        "python": platform.python_version(),
        "mcp": version("mcp"),
        "planner_version": PLAN.version,
        "model": model.llm_model if model else None,
        "source": "model" if model else "rules",
        "stdio": asyncio.run(stdio_check()),
        "rows": [],
    }
    if model and model.actual_mode != "llm":
        raise ValueError("请先显式配置回答模型。")
    with TemporaryDirectory() as folder:
        path = "sqlite:///" + str(Path(folder) / "review.sqlite3")
        options = {
            "database_url": path,
            "demo_auth": True,
            "clock": lambda: datetime.fromisoformat("2026-12-27T02:00:00+00:00"),
        }
        local = Config(**options)
        cases = []
        with connect(local) as client:
            client.headers.update(log_in(client))
            for name, turns, expected, total in CASES:
                sid = start(client, *turns)
                p = preview(client, sid)
                if not p["preview_ref"]:
                    raise ValueError((name, p["draft"]["missing"]))
                t = success(confirm(client, p, key="p2-probe-confirm-" + name), 201)
                actual = t["snapshot"]["summary"]
                if (actual and actual["known_cny"]) != total:
                    raise ValueError(name + " 工单初值异常")
                cases.append((name, t["ticket_id"], expected))
        variants = [("single", local), ("serial", local), ("parallel", local)]
        if model:
            variants.append(
                (
                    "model",
                    Config(
                        **options,
                        mode="llm",
                        llm_model=model.llm_model,
                        llm_api_key=model.llm_api_key,
                        llm_base_url=model.llm_base_url,
                        llm_timeout=model.llm_timeout,
                        timeout=model.timeout,
                    ),
                )
            )
        for mode, cfg in variants:
            with connect(cfg) as client:
                client.headers.update(log_in(client))
                flow = success(client.get(FLOW))["versions"][0]
                layout = "parallel" if mode in ("parallel", "model") else "serial"
                if flow["layout"] != layout:
                    flow = success(
                        client.post(
                            FLOW,
                            json={
                                "nodes": flow["nodes"],
                                "layout": layout,
                                "expected_version": flow["version"],
                            },
                        ),
                        201,
                    )
                for name, identifier, expected in cases:
                    started = perf_counter()
                    raw = success(
                        client.post(
                            API + "/tickets/" + identifier + "/reviews",
                            json={
                                "strategy": "single" if mode == "single" else "team",
                                "workflow_version": flow["version"],
                            },
                        ),
                        201,
                    )
                    row = {
                        "sample": name,
                        "variant": mode,
                        "expected": expected,
                        "record": raw,
                        "http_ms": round((perf_counter() - started) * 1000, 3),
                    }
                    data["rows"].append(row)
                    print(
                        mode, name, raw["verdict"], raw["elapsed_ms"], "ms", flush=True
                    )
                assert count(client, "tickets") == len(CASES)
                if "deliveries" in client.app.state.db.tables:
                    assert count(client, "deliveries") == 0
        data["finished_at"] = stamp()
    return data


def check(data: dict) -> dict:
    from backend.app.schemas.collaboration import ReviewRecord

    variants = ["single", "serial", "parallel"] + (["model"] if data["model"] else [])
    assert data["stdio"]["write_denied"] and data["stdio"]["result"] == "note"
    assert set(data["stdio"]["allowed"]) == set(RIGHTS["materials"])
    assert len(data["rows"]) == len(variants) * len(CASES)
    baseline = {}
    result = {}
    expected = {k: v for k, _, v, _ in CASES}
    for mode in variants:
        rows = [r for r in data["rows"] if r["variant"] == mode]
        assert {r["sample"] for r in rows} == set(expected)
        elapsed = []
        metrics = {
            "passed": 0,
            "tools": 0,
            "model_requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
        }
        for row in rows:
            record = ReviewRecord.model_validate(row["record"])
            assert record.layout == (
                "parallel" if mode in ("parallel", "model") else "serial"
            )
            assert record.strategy == ("single" if mode == "single" else "team")
            assert [r.node for r in record.traces] == list(RIGHTS)
            evidence = {}
            for node in record.traces:
                assert len(node.checks) == len(RIGHTS[node.node]) and not node.error
                assert {ch.tool for ch in node.checks} == set(RIGHTS[node.node])
                assert node.transport == ("local" if mode == "single" else "mcp")
                assert node.planner == (
                    "direct"
                    if mode == "single"
                    else "model"
                    if mode == "model" and node.node != "itinerary"
                    else "rules"
                )
                metrics["tools"] += len(node.checks)
                for key in ("model_requests", "input_tokens", "output_tokens"):
                    metrics[key] += getattr(node, key) or 0
                evidence.update({x.tool: (x.level, x.detail) for x in node.checks})
            assert record.verdict == expected[row["sample"]] == row["expected"]
            signature = (record.ticket_id, record.draft_version, evidence)
            if mode == "single":
                baseline[row["sample"]] = signature
            else:
                assert baseline[row["sample"]] == signature
            metrics["passed"] += 1
            elapsed.append(record.elapsed_ms)
        assert metrics["model_requests"] == (2 * len(CASES) if mode == "model" else 0)
        assert all(
            r["http_ms"] > 0 and r["http_ms"] + 1 >= r["record"]["elapsed_ms"]
            for r in rows
        )
        result[mode] = dict(
            metrics, elapsed_ms=elapsed, http_ms=[r["http_ms"] for r in rows]
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model", action="store_true", help="额外调用已配置模型规划优先级"
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.check:
        data = json.loads(args.check.read_text(encoding="utf-8"))
    else:
        if not args.output or args.output.exists():
            parser.error("请用 --output 指定一个新文件。")
        data = probe(Config.load() if args.model else None)
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write("\n")
    print(json.dumps(check(data), ensure_ascii=False))
