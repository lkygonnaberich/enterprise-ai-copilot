"""本地分页游标绑定会话主体和过滤条件，不接收查询表达式。"""
import hashlib
import hmac
from dataclasses import dataclass
from typing import Annotated

from fastapi import Query, Request

from ..core import Problem


@dataclass(frozen=True)
class Paging:
    request: Request
    cursor: Annotated[str | None, Query(max_length=512)] = None
    limit: Annotated[int, Query(ge=1, le=100)] = 20

    def _cursor(self, who: str, offset: int) -> str:
        req = self.request
        scope = f"{req.state.db.tenant}:{who}:{req.url.path}:{req.query_params.get('chunk_id', '')}:{offset}"
        signature = hmac.new(req.app.state.cursor_key, scope.encode(), hashlib.sha256).hexdigest()
        return f"{offset}.{signature}"

    def offset(self, who: str) -> int:
        if self.cursor is None:
            return 0
        num = self.cursor.split(".")[0]
        if num.isascii() and num.isdigit() and len(num) <= 9:
            if self.cursor.isascii() and hmac.compare_digest(self.cursor, self._cursor(who, int(num))):
                return int(num)
        raise Problem(409, "CURSOR_CONFLICT", "分页已过期，请刷新列表。")

    def page(self, who: str, items: list) -> dict:
        start = self.offset(who)
        end = start + self.limit
        return {"items": items[start:end], "next_cursor": self._cursor(who, end) if end < len(items) else None}
