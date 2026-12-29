"""进程内收件箱变更提示。数据库负责持久化，每次连接只发当前标识，不保留用户正文。"""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager, suppress
from threading import Lock

from ..core import Problem, encode, uid


class MailboxSignals:
    def __init__(self) -> None:
        self._lock = Lock()
        self._revisions: dict[str, str] = {}
        self._watchers: dict[str, dict[asyncio.Event, asyncio.AbstractEventLoop]] = {}

    def changed(self, owner: str) -> None:
        # 收件、已读都在同步线程内提交，不能直接在此线程操作异步事件。
        with self._lock:
            self._revisions[owner] = uid("pulse")
            for signal, loop in self._watchers.get(owner, {}).items():
                with suppress(RuntimeError):  # 断开连接的事件循环可能已关闭
                    loop.call_soon_threadsafe(signal.set)

    @contextmanager
    def listen(self, owner: str) -> Iterator[asyncio.Event]:
        signal = asyncio.Event()
        loop = asyncio.get_running_loop()
        with self._lock:
            users = self._watchers.setdefault(owner, {})
            if len(users) >= 4:
                raise Problem(
                    429,
                    "TOO_MANY_STREAMS",
                    "实时提醒已达上限，请关闭其他窗口后重试。",
                    retryable=True,
                )
            users[signal] = loop
            if owner not in self._revisions:
                self._revisions[owner] = uid("pulse")
        try:
            yield signal
        finally:
            with self._lock:
                users.pop(signal)
                if not users:
                    del self._watchers[owner]

    async def events(
        self, owner: str, signal: asyncio.Event, seconds: int, authorized: Callable[[], bool]
    ) -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        until = loop.time() + seconds
        last = None
        while authorized():
            signal.clear()
            with self._lock:
                revision = self._revisions[owner]
            if last != revision:
                last = revision
                yield "event: inbox_changed\ndata: " + encode({"revision": revision}) + "\n\n"
            if loop.time() >= until:
                return
            try:
                async with asyncio.timeout_at(until):
                    await signal.wait()
            except TimeoutError:
                return
