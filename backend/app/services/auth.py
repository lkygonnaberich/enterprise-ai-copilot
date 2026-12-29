"""本地短期凭证只标识演示角色，所有业务记录按稳定的数据库用户隔离。"""
import secrets
import time
from dataclasses import dataclass
from threading import Lock
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from ..core import Problem, not_found
from ..middleware.requests import LOCAL_HOSTS
from ..schemas.collaboration import Tenant
from ..schemas.contracts import LoginResult, Role


@dataclass(frozen=True)
class Actor:
    id: str
    role: Role
    tenant: Tenant = "demo"


class Tokens:
    ttl = 3600

    def __init__(self):
        self._grants: dict[str, tuple[float, Actor]] = {}
        self._lock = Lock()

    def issue(self, actor: Actor) -> LoginResult:
        key = secrets.token_urlsafe(32)
        with self._lock:
            self._grants = {k:v for k,v in self._grants.items() if v[0] > time.monotonic()}
            while len(self._grants) >= 128:
                self._grants.pop(next(iter(self._grants)))
            self._grants[key] = (time.monotonic() + self.ttl, actor)
        return LoginResult(access_token=key, expires_in=self.ttl, role=actor.role,tenant=actor.tenant)

    def resolve(self, token: str) -> Actor | None:
        with self._lock:
            expires, user_id = self._grants.get(token, (0, None))
        return user_id if expires > time.monotonic() else None


def local_only(request: Request) -> None:
    if not request.app.state.config.demo_auth:
        raise not_found()
    if not request.client or (
        request.client.host not in LOCAL_HOSTS
        and request.client.host != request.app.state.config.local_bridge
    ):
        raise Problem(403, "FORBIDDEN", "演示身份仅限本机。")


def lookup_actor(request: Request, user_id: str, tenant: Tenant) -> Actor:
    db = request.app.state.tenants.get(tenant)
    users = db.tables["users"]
    if user_id:
        with db.read() as conn:
            row = conn.execute(select(users).where(users.c.id == user_id, users.c.enabled == 1)).mappings().first()
            if row:
                request.state.db = db
                return Actor(row["id"], row["role"], tenant)
    raise Problem(401, "UNAUTHENTICATED", "请重新登录本地演示账户。")


def current_actor(request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None,
                  Depends(HTTPBearer(auto_error=False, scheme_name="LocalBearer"))]) -> Actor:
    local_only(request)
    actor = request.app.state.tokens.resolve(credentials.credentials) if credentials else None
    if not actor:
        raise Problem(401, "UNAUTHENTICATED", "请重新登录本地演示账户。")
    return lookup_actor(request, actor.id, actor.tenant)


User = Annotated[Actor, Depends(current_actor)]
