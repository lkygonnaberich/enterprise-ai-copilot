"""C08、C09 的本人授权、来源和可核查分母。"""

from dataclasses import replace

from jsonschema import Draft202012Validator

from backend.app.skills.registry import SKILLS

from .conftest import connect, log_in
from .flows import API, EXAMPLE, session, start, success


def test_feedback_to_owned_run(client):
    c = client
    sid = start(c, EXAMPLE, "酒店改为每晚480元")
    rid = session(c, sid)["state"]["last_run_id"]
    vote = {"run_id": rid, "helpful": False, "issue_type": "workflow", "comment": "还需要确认席别"}
    success(c.post(API + "/feedback", json=vote))
    first = success(c.get(API + "/runs?limit=1"))
    (run,) = first["items"]
    assert run["feedback"]["source"] == "demo" and run["feedback"]["input"] == vote
    assert run["run_id"] == rid and run["session_id"] == sid
    assert run["citations"] and run["nodes"] and run["missing"][0] == "train_seat"
    assert all(t["parameters"] for t in run["tools"])
    other = success(c.get(API + "/runs", params={"cursor": first["next_cursor"]}))
    assert len(other["items"]) == 1 and other["items"][0]["run_id"] != rid
    admin = log_in(c, "knowledge_admin")
    assert success(c.get(API + "/runs", headers=admin))["items"] == []
    assert c.get(API + "/runs/" + rid, headers=admin).status_code == 404


def test_registered_contracts(client):
    skills = success(client.get(API + "/skills"))["items"]
    assert {s["name"] for s in skills} == set(SKILLS)
    for s in skills:
        assert s["model_callable"] == SKILLS[s["name"]].model_allowed
        assert s["precondition"] and s["errors"] and s["example"]
        for side in ["input_schema", "output_schema"]:
            Draft202012Validator.check_schema(s[side])
    assert not next(v for v in skills if v["name"] == "create_ticket")["model_callable"]


def test_read_only_empty_and_disabled_reports(config, tmp_path):
    from evaluation.dataset import load
    from evaluation.reports import write
    from evaluation.run import evaluate

    path = tmp_path / "reports"
    cfg = replace(config, reports=path)
    with connect(cfg) as c:
        assert c.get(API + "/skills").status_code == 401
        assert c.get(API + "/evaluations").status_code == 401
        c.headers.update(log_in(c))
        assert success(c.get(API + "/evaluations"))["items"] == []
    report = evaluate(cfg, load(), "V3", "dev", "offline", True, "", "")
    write(path, report)
    (path / "malformed.json").write_text("not-json")
    for _ in range(2):
        with connect(cfg) as c:
            c.headers.update(log_in(c))
            (summary,) = success(c.get(API + "/evaluations"))["items"]
            assert summary["status"] == "not_run" and summary["metrics"] == {} and summary["reason"]
            assert "rows" not in summary and "command" not in summary
