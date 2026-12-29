"""仅供端到端测试。独立文件库、固定业务日、回环监听和出站连接检测。"""

import asyncio
import socket
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

import uvicorn

from backend.app.core import Config
from backend.app.main import create_app
from backend.app.services import runs


def run(path: Path, port: int, fault: str = "", fixture: str = "baseline"):
    # Windows 的事件循环先用回环 socketpair 建立唤醒通道。该步骤完成后才安装
    # 进程级审计钩子，应用初始化、业务运行和停服期间仍禁止所有主动连接。
    with asyncio.Runner() as runner:
        _serve(runner, path, port, fault, fixture)


def _serve(runner: asyncio.Runner, path: Path, port: int, fault: str, fixture: str):
    blocked = []

    def outbound(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto"):
            blocked.append(event)
            raise RuntimeError("测试服务器不允许主动向外连接")

    sys.addaudithook(outbound)
    now = datetime.fromisoformat("2026-12-27T02:00:00+00:00")
    cfg = Config(
        database_url=f"sqlite:///{path}",
        demo_auth=True,
        clock=lambda: now,
    )
    if fixture == "overlap":
        import json

        from evaluation.fixtures import overlap

        location = path.parent / "overlap"
        location.mkdir(parents=True, exist_ok=True)
        (location / "policies.json").write_text(
            json.dumps(overlap(cfg.knowledge), ensure_ascii=False), encoding="utf-8"
        )
        cfg = replace(cfg, knowledge=location)
    if fault in ("deepseek", "deepseek-401"):
        from backend.app.providers import chat
        from backend.tests.test_deepseek import BASE, DUMMY, SimulatedHTTP

        # 工作流在线程里运行。复用服务现有的循环，保持对主动网络连接的禁令。
        loop = runner.get_loop()

        class BrowserDeepSeek(SimulatedHTTP):
            def complete(self, payload: dict, timeout: float) -> dict:
                future = asyncio.run_coroutine_threadsafe(self._read(payload, timeout), loop)
                return future.result(timeout)

        cfg = replace(
            cfg, mode="llm", llm_base_url=BASE, llm_api_key=DUMMY,
            llm_model="simulated-deepseek-flash",
        )
        chat.make_provider = lambda conf: BrowserDeepSeek(
            conf, 401 if fault == "deepseek-401" else None
        )
    elif fault:
        if fault not in ("timeout", "json", "attack"):
            raise ValueError("不支持此模拟故障")
        from backend.app.providers import chat
        from backend.tests.test_model import Scripted

        cfg = replace(
            cfg, mode="llm", llm_base_url="http://127.0.0.1:1", llm_model="simulated-" + fault
        )
        chat.make_provider = lambda _cfg: Scripted(fault)
    if fixture == "lost-receipt":
        from backend.app.providers.sandbox import LocalSandbox

        original_send = LocalSandbox.send
        lost = False

        async def lose_once(self, channel, body):
            nonlocal lost
            reply = await original_send(self, channel, body)
            if not lost and channel == "finance":
                lost = True
                raise TimeoutError
            return reply

        # 仅当前测试进程。先真实收件，再模拟回执丢失。
        LocalSandbox.send = lose_once
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(cfg),
            access_log=False,
            log_level="warning",
            proxy_headers=False,
            ws="none",
            loop="asyncio",
        )
    )
    # 只在测试进程内暂停计算线程，保留真实的消息、SSE、取消接口和数据库事务。
    resume = Event()
    resume.set()
    compute = runs._compute

    def controlled_compute(*args):
        if not resume.wait(timeout=20):
            raise TimeoutError("等待测试解除暂停超时")
        return compute(*args)

    def control():
        nonlocal now
        for line in sys.stdin:
            if line.strip() == "hold":
                resume.clear()
            elif line.strip() == "release":
                resume.set()
            elif line.strip() == "next-day":
                now += timedelta(days=1)
            print("ok", flush=True)
        resume.set()
        server.should_exit = True

    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        sock.listen()
        print(sock.getsockname()[1], flush=True)
        Thread(target=control, daemon=True).start()
        with patch.object(runs, "_compute", controlled_compute):
            runner.run(server.serve(sockets=[sock]))
    if blocked or not server.started:
        raise SystemExit(f"无法完成离线验收，拦截出站请求 {len(blocked)} 次。")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), int(sys.argv[2]), *sys.argv[3:])
