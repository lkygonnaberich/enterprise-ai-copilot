import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from backend.app.agents import reviewer
from backend.app.providers import chat, review_mcp
from backend.app.skills.checks import RIGHTS, Proof
from backend.app.workflows import collaboration

from .flows import API, count, success
from .test_collaboration import FLOW, run_review, ticket


def test_t32_high_resolution_review_clock(client, monkeypatch):
    t = ticket(client)
    # 模拟 Windows 的一次粗时钟跳动之间，五项检查各耗时 2 毫秒。
    elapsed = 0
    clock = SimpleNamespace(monotonic=lambda: 100.0, perf_counter=lambda: 200.0 + elapsed / 1000)
    monkeypatch.setattr(collaboration, "time", clock)
    monkeypatch.setattr(reviewer, "time", clock)

    for name, check in list(reviewer.CHECKS.items()):

        def timed(value, original=check):
            nonlocal elapsed
            elapsed += 2
            return original(value)

        monkeypatch.setitem(reviewer.CHECKS, name, timed)

    record = success(run_review(client, t, "single"), 201)
    assert record["verdict"] == "clear"
    assert record["elapsed_ms"] == elapsed == 10
    assert [trace["elapsed_ms"] for trace in record["traces"]] == [4, 4, 2]


def test_t33_mcp_separates_tools_and_rejects_injected_fields():
    async def verify():
        for role in RIGHTS:
            async with review_mcp.connection(role) as client:
                await review_mcp.check_directory(client, role)
                for name in (
                    "create_ticket",
                    "sendSandbox",
                    *{n for skills in RIGHTS.values() for n in skills if n not in RIGHTS[role]},
                ):
                    assert (await client.call_tool(name, {})).isError
        async with review_mcp.connection("materials") as client:
            value = Proof(expenses=True, complete=True, unverified=2)
            assert (
                await review_mcp.invoke(client, "materials", "receipt_scope", value)
            ).level == "note"
            with pytest.raises(ValueError):
                await review_mcp.invoke(client, "materials", "evidence_window", value)
            bad = dict(value.model_dump(), user_id="wrong")
            assert (await client.call_tool("receipt_scope", {"data": bad})).isError

    asyncio.run(verify())


@pytest.mark.parametrize(
    "failure", ["wrong_role", "illegal", "timeout", "malformed", "extra", "none"]
)
def test_t33_model_order_only_role_scoped(client, monkeypatch, failure):
    t = ticket(client)
    calls = []

    class Provider:
        source = "simulated"

        def complete(self, payload, timeout):
            calls.append(payload)
            assert 0 < timeout <= 8
            msg = json.loads(payload["messages"][-1]["content"])
            allowed = msg["candidates"]
            if failure == "timeout":
                raise TimeoutError()
            first = {"wrong_role": "travel_dates", "illegal": "create_ticket"}.get(
                failure, allowed[1]
            )
            message = {
                "role": "assistant",
                "content": "bad" if failure == "malformed" else json.dumps({"first": first}),
            }
            if failure == "extra":
                message["tool_calls"] = [{"name": "create_ticket"}]
            return {
                "choices": [{"message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 75, "completion_tokens": 9},
            }

    monkeypatch.setattr(chat, "make_provider", lambda cfg: Provider())
    state = client.app.state
    monkeypatch.setattr(
        state,
        "config",
        replace(state.config, mode="llm", llm_base_url="http://127.0.0.1/v1", llm_model="local"),
    )
    r = success(run_review(client, t), 201)
    assert len(calls) == 2
    for payload in calls:
        msg = json.loads(payload["messages"][-1]["content"])
        assert msg["candidates"] == list(RIGHTS[msg["reviewer"]])
        assert set(msg) == {"risk", "reviewer", "candidates"} and all(
            type(v) is bool for v in msg["risk"].values()
        )
        assert not any(
            v in str(payload)
            for v in ("深圳", "项目验收", "emp_demo", t["ticket_id"], "1820", "860", "480.00")
        )
    assert r["verdict"] == ("clear" if failure == "none" else "failed")
    for tr in r["traces"][:2]:
        assert tr["planner"] == "simulated" and tr["model_requests"] == 1
        if failure == "none":
            assert not tr["error"] and tr["checks"][0]["tool"] == RIGHTS[tr["node"]][1]
            assert tr["input_tokens"] == 75 and tr["output_tokens"] == 9
        else:
            assert tr["error"] and not tr["checks"]
    assert count(client, "tickets") == 1
    assert success(client.get(f"{API}/tickets/{t['ticket_id']}")) == t


def test_t33_mcp_missing_cannot_forge_a_pass(client, monkeypatch):
    t = ticket(client)

    def fail(*_):
        raise OSError("private data")

    monkeypatch.setattr(review_mcp, "connection", fail)
    record = success(run_review(client, t), 201)
    assert record["verdict"] == "failed" and "private data" not in str(record)
    assert all(node["error"] for node in record["traces"])
    assert success(run_review(client, t, "single"), 201)["verdict"] == "clear"


def test_t34_graph_change_before_publish(client, monkeypatch):
    t = ticket(client)
    old = collaboration.execute

    async def change(*args):
        result = await old(*args)
        ok = await asyncio.to_thread(
            client.post,
            FLOW,
            json={"nodes": ["policy", "materials"], "layout": "serial", "expected_version": 0},
        )
        assert ok.status_code == 201
        return result

    monkeypatch.setattr(collaboration, "execute", change)
    assert run_review(client, t, "single").status_code == 409
    assert count(client, "review_runs") == 0
