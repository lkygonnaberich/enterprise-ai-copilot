"""检查本机首页与登录。仅 --exercise-empty 在空白演示库建模拟工单、复核、投递并撤回。"""

import argparse
import json
import re
from http.client import HTTPConnection
from uuid import uuid4

API = "/api/v1"


def require(ok: bool, message: str):
    if not ok:
        raise RuntimeError(message)


class Demo:
    def __init__(self, port: int):
        self.port = port
        self.bearer = ""
        self.withdrawn = None

    def request(self, path: str, data=None, status: int = 200, **extra):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=15)
        headers = {"Accept": "application/json", **extra}
        if self.bearer:
            headers["Authorization"] = self.bearer
        body = None
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode()
            headers["Content-Type"] = "application/json"
        try:
            conn.request(
                "GET" if data is None else "POST", path, body=body, headers=headers
            )
            response = conn.getresponse()
            require(
                response.status == status,
                f"{path} 预期 {status}，实际 {response.status}",
            )
            require(bool(response.getheader("X-Request-ID")), "缺少请求编号")
            raw = response.read()
            if "json" in response.getheader("Content-Type", ""):
                return json.loads(raw)
            return raw.decode("utf-8")
        finally:
            conn.close()

    def inspect(self):
        self.bearer = ""
        page = self.request("/")
        assets = re.findall(r"(?:/assets/)[-a-zA-Z0-9_.]+", page)
        require(
            bool(assets) and all(self.request(path) for path in assets), "首页资源缺失"
        )
        health = self.request(API + "/health")
        require(
            health["actual_mode"] == "demo"
            and health["service"] == "ok"
            and health["index"] == "ready"
            and health["retrieval"] == "bm25"
            and health["embedding"] == health["rerank"] == "disabled",
            "需要就绪的离线演示服务",
        )
        result = self.request(API + "/demo/login", {"profile": "employee"})
        self.bearer = "Bearer " + result["access_token"]
        require(len(self.request(API + "/skills")["items"]) == 8, "技能注册数量不一致")
        reports = self.request(API + "/evaluations")["items"]
        require(bool(reports), "未加载评测报告")
        print("首页、静态资源、离线服务、演示登录、技能与评测检查通过。")

    def chat(self, session_id: str, text: str):
        path = API + "/sessions/" + session_id
        revision = self.request(path)["session"]["revision"]
        stream = self.request(
            path + "/messages",
            {
                "text": text,
                "expected_revision": revision,
                "client_request_id": uuid4().hex,
            },
            Accept="text/event-stream",
        )
        events = [
            dict(line.split(": ", 1) for line in item.splitlines())
            for item in stream.strip().split("\n\n")
        ]
        require(
            events[0]["event"] == "run_started"
            and events[-1]["event"] == "done"
            and [int(e["id"]) for e in events] == list(range(1, len(events) + 1))
            and json.loads(events[-1]["data"])["status"]
            not in {"failed", "interrupted"},
            "SSE 顺序或执行状态异常",
        )
        return self.request(path)

    def exercise(self):
        require(
            all(
                not self.request(API + path)["items"]
                for path in ["/sessions", "/tickets", "/inbox"]
            ),
            "仅允许在空白演示账号上生成验证记录。请使用独立测试库。",
        )
        session_id = self.request(API + "/sessions", {}, 201)["session_id"]
        message = self.chat(session_id, "2026年12月27日深圳住宿上限是多少？")[
            "messages"
        ][-1]
        require(
            "500.00" in message["body"] and message["citations"], "制度咨询或引用不符"
        )
        self.chat(session_id, "深圳出差3天2晚，每晚650元，高铁往返共860元，能报多少？")
        self.chat(session_id, "酒店改为每晚480元。")
        self.chat(session_id, "高铁是二等座，普通票据齐了。")
        final = self.chat(
            session_id,
            "2026年12月20日去深圳做项目验收，当天入住，22日退房返回。去回当天坐高铁，只报这两项，帮我提交。",
        )
        path = API + "/drafts/" + final["state"]["draft_id"]
        preview = self.request(path)
        require(
            preview["draft"]["version"] == 4
            and preview["draft"]["summary"]["within_cny"] == "1820.00"
            and not self.request(API + "/tickets")["items"],
            "预览版本、金额或确认前工单数不符",
        )
        payload = {
            "version": 4,
            "preview_ref": preview["preview_ref"],
            "confirmed": True,
        }
        headers = {"Idempotency-Key": uuid4().hex}
        ticket = self.request(path + "/confirm", payload, 201, **headers)
        require(ticket["status"] == "pending_review", "工单状态不符")
        self.review(ticket)
        state = (path, payload, headers, ticket)
        self.replay(state)
        return state

    def review(self, ticket):
        path = API + "/tickets/" + ticket["ticket_id"]
        flow = self.request(API + "/review/workflow")
        require(flow["tenant"] == "demo", "企业不符")
        print("当前存储", flow["database"], "报告缓存", flow["cache"])
        for strategy in ("single", "team"):
            result = self.request(
                path + "/reviews",
                {
                    "workflow_version": flow["versions"][0]["version"],
                    "strategy": strategy,
                },
                201,
            )
            transport = "local" if strategy == "single" else "mcp"
            require(
                result["verdict"] == "clear"
                and all(t["transport"] == transport for t in result["traces"]),
                "复核执行异常",
            )
        url = path + "/sandbox"
        preview = self.request(url)["preview"]
        require(
            preview
            and preview["amount_cny"] == "1820.00"
            and preview["review_id"] == result["review_id"],
            "投递预览不符",
        )
        send = {
            "confirmed": True,
            "preview_ref": preview["preview_ref"],
            "review_id": preview["review_id"],
        }
        key = {"Idempotency-Key": uuid4().hex}
        delivery = self.request(url, send, 201, **key)
        require(
            delivery["status"] == "received"
            and delivery == self.request(url, send, **key),
            "模拟收件或重试失败",
        )
        require(self.request(API + "/inbox")["unread"] == 1, "投递通知异常")
        self.withdrawn = self.request(
            url + "/withdraw",
            {"confirmed": True, "delivery_id": delivery["delivery_id"]},
            **{"Idempotency-Key": uuid4().hex},
        )
        require(
            self.withdrawn["status"] == "withdrawn"
            and len(self.withdrawn["audit"]) == 8
            and len(
                {e["receipt_id"] for e in self.withdrawn["events"] if e["receipt_id"]}
            )
            == 4,
            "撤回回执不符",
        )
        original = self.bearer
        other = self.request(
            API + "/demo/login", {"profile": "employee", "tenant": "branch"}
        )
        try:
            self.bearer = "Bearer " + other["access_token"]
            require(
                self.request(API + "/review/workflow")["tenant"] == "branch", "分库不符"
            )
            self.request(url, status=404)
        finally:
            self.bearer = original
        print("单流程、MCP 复核、沙箱收件、撤回、4 份回执与跨企业隔离检查通过。")

    def replay(self, state):
        path, payload, headers, ticket = state
        again = self.request(path + "/confirm", payload, **headers)
        require(
            again == ticket and self.request(API + "/tickets")["items"] == [ticket],
            "重试异常",
        )
        if self.withdrawn:
            delivery = self.request(
                API + "/tickets/" + ticket["ticket_id"] + "/sandbox"
            )["delivery"]
            require(
                delivery == self.withdrawn
                and self.request(API + "/inbox")["unread"] == 2,
                "撤回及通知未恢复",
            )
        print("草稿 v4 标准内 1820.00 元，重复确认仍只有 1 张待审核模拟工单。")


if __name__ == "__main__":
    if __package__:
        from .cli_output import configure_output
    else:
        from cli_output import configure_output

    configure_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--exercise-empty",
        action="store_true",
        help="仅限空白演示库，模拟建单、复核、投递、撤回及两条站内通知",
    )
    args = parser.parse_args()
    app = Demo(args.port)
    app.inspect()
    if args.exercise_empty:
        app.exercise()
