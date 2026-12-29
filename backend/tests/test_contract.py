"""对照设计文件检查原生 FastAPI 路由，并投递真实消息验证 JSON 与 SSE。"""

import json

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate

from backend.app.core import ROOT

from .conftest import log_in
from .flows import API, TRIP, confirm, events, start


def operations(schema):
    return {
        (m, path.removeprefix(API)): op["operationId"]
        for path, group in schema["paths"].items()
        for m, op in group.items()
        if m in {"get", "post", "patch", "put", "delete"}
    }


def test_all_routes_and_public_contract(client):
    design = yaml.safe_load((ROOT / "docs/openapi.yaml").read_text(encoding="utf-8"))
    live = client.get("/openapi.json").json()
    validate(live)
    assert len(operations(design)) == 36
    assert sum(op.get("x-stage") == "P2" for g in live["paths"].values() for op in g.values()) == 11
    assert operations(client.app.openapi()) == operations(live) == operations(design)
    assert live == design
    assert (
        sum(
            op.get("x-stage") == "P0"
            for group in live["paths"].values()
            for op in group.values()
            if isinstance(op, dict)
        )
        == 19
    )
    resp = client.get(API + "/unavailable")
    assert resp.status_code == 404 and resp.json()["code"] == "NOT_FOUND"


def test_all_success_payloads_follow_contract(client):
    c = client
    contract = yaml.safe_load((ROOT / "docs/openapi.yaml").read_text(encoding="utf-8"))
    covered = set()

    def check(schema, value):
        validator = Draft202012Validator(
            {"components": contract["components"], **schema}, format_checker=FormatChecker()
        )
        errors = list(validator.iter_errors(value))
        assert not errors, [(e.json_path, e.message) for e in errors]

    def call(method, path, identifier=None, status=200, **kwargs):
        op = contract["paths"][path][method]
        response = c.request(method, API + path.format(id=identifier), **kwargs)
        assert response.status_code == status, response.text
        assert response.headers.get("X-Request-ID")
        covered.add(op["operationId"])
        content = op["responses"][str(status)]["content"]
        if "text/event-stream" in content:
            if path == "/inbox/events":
                assert response.headers["content-type"].startswith("text/event-stream")
                event, data = response.text.strip().splitlines()
                assert event == "event: inbox_changed" and data.startswith("data: ")
                record = json.loads(data[6:])
                check(content["text/event-stream"]["x-event-schemas"]["inbox_changed"], record)
                return record
            frames = events(response)
            for event, data in frames:
                check(content["text/event-stream"]["x-event-schemas"][event], data)
            return frames[-1][1]["run_id"]
        check(content["application/json"]["schema"], response.json())
        return response.json()

    call("get", "/health")
    call("post", "/demo/login", json={"profile": "employee"})
    sid = call("post", "/sessions", status=201, json={})["session_id"]
    call("get", "/sessions")
    call("get", "/sessions/{id}", sid)
    docs = call("get", "/documents")
    call("get", "/documents/{id}/chunks", docs["items"][0]["document_row_id"])
    call("post", "/knowledge/search", json={"query": "深圳住宿上限"})
    rid = call(
        "post",
        "/sessions/{id}/messages",
        sid,
        json={
            "text": "深圳住宿两晚每晚520元",
            "client_request_id": "contract",
            "expected_revision": 0,
        },
    )
    call("get", "/runs/{id}", rid)
    call("post", "/runs/{id}/cancel", rid)
    call("post", "/feedback", json={"run_id": rid, "helpful": True})
    did = call("get", "/sessions/{id}", sid)["state"]["draft_id"]
    call("get", "/drafts")
    call("patch", "/drafts/{id}", did, json={"version": 1, "patch": {"hotel_rate_cny": "400.50"}})
    call("post", "/drafts/{id}/cancel", did, json={"version": 2})
    sid = start(c, TRIP, "预算2000元")
    did = call("get", "/sessions/{id}", sid)["state"]["draft_id"]
    p = call("get", "/drafts/{id}", did)
    kwargs = {
        "headers": {"Idempotency-Key": "contract-confirm-key"},
        "json": {
            "version": p["draft"]["version"],
            "confirmed": True,
            "preview_ref": p["preview_ref"],
        },
    }
    for status in (201, 200):
        ticket = call("post", "/drafts/{id}/confirm", did, status=status, **kwargs)
    call("get", "/tickets")
    call("get", "/tickets/{id}", ticket["ticket_id"])
    call("get", "/runs")
    call("get", "/skills")
    call("get", "/evaluations")
    from .test_collaboration import ticket as expense_ticket

    t = expense_ticket(c)
    identifier = t["ticket_id"]
    call("get", "/review/workflow")
    call(
        "post",
        "/review/workflow",
        status=201,
        json={"expected_version": 0, "nodes": ["policy", "materials"], "layout": "serial"},
    )
    call(
        "post",
        "/tickets/{id}/reviews",
        identifier,
        201,
        json={"workflow_version": 1, "strategy": "team"},
    )
    call("get", "/tickets/{id}/reviews", identifier)
    p2 = call("get", "/tickets/{id}/sandbox", identifier)["preview"]
    request = {"confirmed": True, "review_id": p2["review_id"], "preview_ref": p2["preview_ref"]}
    for status in (201, 200):
        entry = call(
            "post",
            "/tickets/{id}/sandbox",
            identifier,
            status,
            json=request,
            headers={"Idempotency-Key": "first-sandbox-request"},
        )
    call(
        "post",
        "/tickets/{id}/sandbox/retry",
        identifier,
        json={"delivery_id": entry["delivery_id"]},
    )
    call(
        "post",
        "/tickets/{id}/sandbox/withdraw",
        identifier,
        json={"confirmed": True, "delivery_id": entry["delivery_id"]},
        headers={"Idempotency-Key": "withdraw-sandbox-request"},
    )
    notification = call("get", "/inbox")["items"][0]
    call("post", "/inbox/{id}/read", notification["notification_id"])
    call("get", "/inbox/events", params={"seconds": 0})
    admin = log_in(c, "knowledge_admin")
    doc = call(
        "post",
        "/documents",
        status=201,
        headers=admin,
        data={
            "title": "示例",
            "version": "v1",
            "visibility": "admin",
            "effective_from": "2026-01-01",
        },
        files={"file": ("example.md", b"# Guide\nexample", "text/markdown")},
    )
    call("post", "/documents/{id}/reindex", doc["document_row_id"], status=202, headers=admin)
    call("post", "/documents/{id}/deactivate", doc["document_row_id"], headers=admin)
    assert covered == set(operations(contract).values())
    bad = confirm(c, p, confirmed=False)
    assert bad.status_code == 422
    check({"$ref": "#/components/schemas/Error"}, bad.json())
