"""用公开 HTTP 契约驱动测试，避免跳过身份校验、状态和数据库事务。"""
import json
from uuid import uuid4

from fastapi.testclient import TestClient

API = "/api/v1"
EXAMPLE = "我在深圳出差 3 天，住了 2 晚，每晚 650 元，往返高铁一共 860 元。能报多少？"
CORRECT = "酒店改成每晚480元。"
SEAT = "高铁是二等座，普通票据齐了。"
FINISH = "2026 年 12 月 20 日去深圳做项目验收，当天入住，22 日退房返回。去回当天坐高铁，只报这两项，帮我提交"
TRIP = "下周一从长沙到上海出差 3 天，做项目验收。"
BUDGET = "预算1800至2300元。"
KEY = "confirm-test-case-123"


def success(response, status=200):
    assert response.status_code == status, response.text
    assert response.headers["X-Request-ID"].startswith("req_")
    return response.json()


def events(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    result=[]
    for block in response.text.strip().split("\n\n"):
        if not block:
            continue
        frame=dict(line.split(": ",1) for line in block.splitlines())
        data=json.loads(frame["data"])
        assert int(frame["id"]) == data["seq"]
        result.append((frame["event"],data))
    return result


def talk(c:TestClient, sid:str, text:str, *, new_task=False):
    body={"text":text, "start_new_task":new_task, "client_request_id":uuid4().hex,
          "expected_revision":session(c,sid)["session"]["revision"]}
    frames=events(c.post(f"{API}/sessions/{sid}/messages",json=body))
    assert frames[0][0]=="run_started" and frames[-1][0]=="done"
    assert [f[1]["seq"] for f in frames]==list(range(1,len(frames)+1))
    assert {d["run_id"] for _,d in frames}=={frames[0][1]["run_id"]}
    assert frames[-1][1]["status"]!="failed",frames
    return frames[-1][1]


def start(c:TestClient, *messages:str) -> str:
    sid=success(c.post(API+"/sessions",json={}),201)["session_id"]
    for message in messages:
        talk(c,sid,message)
    return sid


def session(c:TestClient,sid:str):
    return success(c.get(f"{API}/sessions/{sid}"))


def preview(c:TestClient,sid:str):
    did=session(c,sid)["state"]["draft_id"]
    assert did, session(c,sid)
    return success(c.get(f"{API}/drafts/{did}"))


def patch(c:TestClient,proposal:dict,**values):
    draft=proposal["draft"]
    return c.patch(API+"/drafts/"+draft["draft_id"],json={"version":draft["version"],"patch":values})


def confirm(c:TestClient,proposal:dict,key=KEY,**overrides):
    draft=proposal["draft"]
    body={"version":draft["version"],"preview_ref":proposal["preview_ref"],"confirmed":True,**overrides}
    return c.post(API+"/drafts/"+draft["draft_id"]+"/confirm",json=body,headers={"Idempotency-Key":key})


def amounts(draft:dict):
    return tuple(draft["summary"][k+"_cny"] for k in ("known","within","excess","pending"))


def count(c:TestClient,table:str):
    db=c.app.state.db
    from sqlalchemy import func, select
    with db.read() as conn:
        return conn.scalar(select(func.count()).select_from(db.tables[table]))
