"""只记录请求编号，限制浏览器来源及 JSON 请求大小。"""

import logging
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..core import Problem, uid

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
DEV_ORIGINS = {"http://127.0.0.1:5173", "http://localhost:5173"}
MAX_BYTES = 64 * 1024
MAX_UPLOAD = 10 * 1024 * 1024


def exception_response(problem: Problem, request_id: str) -> JSONResponse:
    return JSONResponse(
        problem.payload(request_id),
        status_code=problem.status,
        headers={"X-Request-ID": request_id},
    )


class RequestContext:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = uid("req")
        scope.setdefault("state", {})["request_id"] = request_id
        started = False

        async def traced(message: Message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Frame-Options"] = "DENY"
                headers["Content-Security-Policy"] = (
                    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
                )
                if scope["path"].startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        try:
            incoming = Headers(scope=scope)
            host = incoming.get("host", "")
            try:
                local = urlsplit("//" + host).hostname in LOCAL_HOSTS
            except ValueError:
                local = False
            origin = incoming.get("origin")
            if not local or (
                origin and origin not in DEV_ORIGINS and origin != f"{scope['scheme']}://{host}"
            ):
                raise Problem(403, "FORBIDDEN", "只允许本机受信来源访问。")
            if scope["method"] in ("POST", "PATCH", "PUT"):
                upload = scope["method"] == "POST" and scope["path"] == "/api/v1/documents"
                limit = MAX_BYTES + MAX_UPLOAD if upload else MAX_BYTES
                data = bytearray()
                while True:
                    event = await receive()
                    if event["type"] == "http.disconnect":
                        return
                    data.extend(event.get("body", b""))
                    if len(data) > limit:
                        raise Problem(
                            413,
                            "PAYLOAD_TOO_LARGE",
                            "文件不能超过 10 MiB。" if upload else "单次请求不能超过 64 KiB。",
                        )
                    if not event.get("more_body"):
                        break
                if (
                    data
                    and not upload
                    and incoming.get("content-type", "").split(";")[0].strip().lower()
                    != "application/json"
                ):
                    raise Problem(415, "UNSUPPORTED_MEDIA", "请发送 JSON 数据。")
                consumed = False

                async def limited() -> Message:
                    nonlocal consumed
                    if consumed:
                        return await receive()
                    consumed = True
                    return {"type": "http.request", "body": bytes(data), "more_body": False}

                await self.app(scope, limited, traced)
            else:
                await self.app(scope, receive, traced)
        except Problem as exc:
            await exception_response(exc, request_id)(scope, receive, traced)
        except Exception as exc:
            logging.getLogger("copilot").error(
                "request_id=%s error=%s", request_id, type(exc).__name__
            )
            if started:
                raise
            await exception_response(
                Problem(500, "INTERNAL_ERROR", "服务暂时无法处理，请根据请求编号排查。"), request_id
            )(scope, receive, traced)
