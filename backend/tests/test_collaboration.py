"""从 P1 真实确认进入复核；没有通过模型或夹具直接建单。"""

from concurrent.futures import ThreadPoolExecutor

import pytest

from .flows import (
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

FLOW = f"{API}/review/workflow"
DEFAULT = {"layout": "parallel", "nodes": ["policy", "materials", "itinerary"]}


def ticket(c, *turns, key="review-test-key-00001"):
    sid = start(c, *(turns or (EXAMPLE, CORRECT, SEAT, FINISH)))
    return success(confirm(c, preview(c, sid), key=key), 201)


def run_review(c, t, strategy="team", version=0):
    return c.post(
        f"{API}/tickets/{t['ticket_id']}/reviews",
        json={"strategy": strategy, "workflow_version": version},
    )


def test_t31_graph_not_script_and_history_is_versioned(client):
    initial = success(client.get(FLOW))
    assert initial["tenant"] == "demo" and initial["database"] == "sqlite"
    assert initial["versions"] == [dict(DEFAULT, version=0, saved_at=None)]
    change = dict(nodes=["materials", "policy"], layout="serial", expected_version=0)
    for patch in [
        {"nodes": ["materials", "materials", "policy"]},
        {"nodes": ["itinerary", "policy"]},
        {"nodes": ["policy", "materials", "create_ticket"]},
        {"tenant": "branch"},
        {"nodes": []},
        {"expected_version": True},
        {"url": "file:///invalid"},
        {"layout": "loop"},
    ]:
        assert client.post(FLOW, json={**change, **patch}).status_code == 422
    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda _: client.post(FLOW, json=change).status_code, range(2)))
    assert sorted(codes) == [201, 409]
    assert success(client.post(FLOW, json=dict(DEFAULT, expected_version=1)), 201)["version"] == 2
    history = success(client.get(FLOW))["versions"]
    assert [x["version"] for x in history] == [2, 1, 0]
    assert history[1]["nodes"] == ["materials", "policy"]


def test_t32_compare_team_with_single(client):
    t = ticket(client)
    url = f"{API}/tickets/{t['ticket_id']}"
    items = []
    for strategy in ("single", "team"):
        rec = success(run_review(client, t, strategy), 201)
        assert rec["strategy"] == strategy and rec["draft_version"] == 4
        assert rec["verdict"] == "clear" and rec["elapsed_ms"] >= 0
        assert [node["node"] for node in rec["traces"]] == DEFAULT["nodes"]
        team = strategy == "team"
        assert rec["layout"] == ("parallel" if team else "serial")
        for node in rec["traces"]:
            assert node["planner"] == ("rules" if team else "direct")
            assert node["transport"] == ("mcp" if team else "local")
            assert node["model_requests"] == 0 and not node["error"]
        checks = [ch for node in rec["traces"] for ch in node["checks"]]
        assert {x["tool"] for x in checks} == {
            "evidence_window",
            "reconcile_amounts",
            "coverage",
            "receipt_scope",
            "travel_dates",
        }
        amount = next(x for x in checks if x["tool"] == "reconcile_amounts")
        assert "1820.00" in amount["detail"] and "860.00" in amount["detail"]
        assert all(
            s not in str(rec) for s in ("项目验收", "purpose", "snapshot_json", "access_token")
        )
        items.insert(0, rec)
    assert success(client.get(url + "/reviews"))["items"] == items
    assert success(client.get(url)) == t
    assert count(client, "tickets") == 1
    assert count(client, "deliveries") == 0


@pytest.mark.parametrize(
    ("turns", "verdict"), [((EXAMPLE, SEAT, FINISH), "manual"), ((TRIP, BUDGET), "manual")]
)
def test_t32_exception_or_pretrip_is_not_standard(client, turns, verdict):
    t = ticket(client, *turns)
    report = success(run_review(client, t), 201)
    assert report["verdict"] == verdict
    assert success(client.get(f"{API}/tickets/{t['ticket_id']}/sandbox"))["preview"] is None


def test_t34_review_uses_server_owned_revision(client):
    t = ticket(client)
    success(
        client.post(
            FLOW, json={"layout": "serial", "nodes": ["materials", "policy"], "expected_version": 0}
        ),
        201,
    )
    assert run_review(client, t).status_code == 409
    assert run_review(client, t, "agent", 1).status_code == 422
    rec = success(run_review(client, t, version=1), 201)
    assert rec["layout"] == "serial"
    assert [n["node"] for n in rec["traces"]] == ["materials", "policy"]
    assert run_review(client, {"ticket_id": "foreign"}, "single", 1).status_code == 404
    assert count(client, "review_runs") == 1
