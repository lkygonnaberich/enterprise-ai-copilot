"""为本机演示创建独立的 PostgreSQL 企业库及只读报告缓存。不会自动搬迁已有数据。"""

import argparse
import json
import os
import re
import secrets
import socket
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / "runtime" / "p2-services.json"
SECRET_KEYS = ("P2_INIT", "P2_DEMO", "P2_BRANCH", "P2_CACHE")


def settings(pg_port: int, cache_port: int) -> dict[str, str]:
    if pg_port == cache_port or not all(
        1024 <= p <= 65535 for p in (pg_port, cache_port)
    ):
        raise ValueError("请选择两个不同的本地空闲端口，范围 1024–65535。")
    return {
        "P2_DB_PORT": str(pg_port),
        "P2_CACHE_PORT": str(cache_port),
        "NAME": "copilotp2" + secrets.token_hex(6),
        **{k: secrets.token_hex(28) for k in SECRET_KEYS},
    }


def local_settings(create: bool, pg_port: int, cache_port: int) -> dict[str, str]:
    if SETTINGS.is_symlink() or SETTINGS.parent.is_symlink():
        raise SystemExit("本机组件配置不可使用软链接。")
    if not SETTINGS.exists():
        if not create:
            raise SystemExit("请先运行 scripts/services.py up。")
        # 在创建私有配置前校验首次输入，端口打错或已被占用时可以直接改参数重来。
        initial = settings(pg_port, cache_port)
        for port in (pg_port, cache_port):
            try:
                with socket.socket() as probe:
                    probe.bind(("127.0.0.1", port))
            except OSError:
                raise ValueError(
                    f"本机端口 {port} 不可用，请用 --db-port 和 --cache-port 选择空闲端口。"
                ) from None
        SETTINGS.parent.mkdir(exist_ok=True)
        with os.fdopen(
            os.open(SETTINGS, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
            "w",
            encoding="utf-8",
        ) as out:
            json.dump(initial, out)
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise SystemExit("本机配置无效，请核对原配置和备份。") from None
    if (
        not isinstance(data, dict)
        or set(data) != {*SECRET_KEYS, "NAME", "P2_DB_PORT", "P2_CACHE_PORT"}
        or any(not isinstance(v, str) for v in data.values())
        or not re.fullmatch(r"copilotp2[0-9a-f]{12}", data["NAME"])
        or not all(re.fullmatch("[0-9a-f]{56}", data[k]) for k in SECRET_KEYS)
        or not all(
            re.fullmatch("[1-9][0-9]{3,4}", data[k]) and 1024 <= int(data[k]) <= 65535
            for k in ("P2_DB_PORT", "P2_CACHE_PORT")
        )
        or data["P2_DB_PORT"] == data["P2_CACHE_PORT"]
    ):
        raise SystemExit("本机配置无效，未启动任何服务。")
    return data


def compose(cfg: dict[str, str], *args: str, sql: str | None = None) -> None:
    # Compose 只接收初始化角色和缓存口令。企业账号仅在数据库首次初始化时通过标准输入提交。
    env = {
        **os.environ,
        **{k: cfg[k] for k in ("P2_DB_PORT", "P2_CACHE_PORT", "P2_INIT", "P2_CACHE")},
    }
    cmd = ["docker", "compose", "-p", cfg["NAME"], "-f", "compose.services.yaml", *args]
    result = subprocess.run(
        cmd,
        cwd=ROOT,
        env=env,
        text=True,
        input=sql,
        check=False,
        capture_output=sql is not None,
    )
    if result.returncode:
        if sql is not None:
            raise RuntimeError(
                "企业库初始化失败。请检查端口、数据库卷和本机配置是否配套。"
            )
        raise SystemExit(result.returncode)


def up(cfg: dict[str, str]) -> None:
    compose(cfg, "up", "-d", "--wait", "--wait-timeout", "120")
    # 名称为固定白名单，密码只来自校验过的随机十六进制串。
    commands = ["REVOKE CONNECT ON DATABASE postgres, template1 FROM PUBLIC;"]
    for name in ("demo", "branch"):
        role = "travel_" + name
        commands.extend(
            (
                f"SELECT 'CREATE ROLE {role} LOGIN PASSWORD ''{cfg['P2_' + name.upper()]}''' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{role}') \\gexec",
                f"SELECT 'CREATE DATABASE {role} OWNER {role}' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='{role}') \\gexec",
                f"REVOKE ALL ON DATABASE {role} FROM PUBLIC;",
                f"GRANT CONNECT ON DATABASE {role} TO {role};",
            )
        )
    compose(
        cfg,
        "exec",
        "-T",
        "database",
        "psql",
        "-Xq",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "copilot_init",
        "-d",
        "postgres",
        sql="\n".join(commands) + "\n",
    )


def urls(cfg):
    pg = cfg["P2_DB_PORT"]

    def url(name):
        return f"postgresql+psycopg://travel_{name}:{cfg['P2_' + name.upper()]}@127.0.0.1:{pg}/travel_{name}"

    return {
        "DATABASE_URL": url("demo"),
        "BRANCH_DATABASE_URL": url("branch"),
        "COPILOT_REDIS_URL": f"redis://reports:{cfg['P2_CACHE']}@127.0.0.1:{cfg['P2_CACHE_PORT']}",
    }


def ephemeral():
    def listen():
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        return s

    with listen() as pg, listen() as redis:
        return settings(pg.getsockname()[1], redis.getsockname()[1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("up", "stop", "start"))
    parser.add_argument("--db-port", type=int, default=15432, help="首次创建时使用")
    parser.add_argument("--cache-port", type=int, default=16379, help="首次创建时使用")
    parser.add_argument("--port", type=int, default=8765, help="工作台端口")
    args = parser.parse_args()
    try:
        cfg = local_settings(args.action == "up", args.db_port, args.cache_port)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    if args.action == "up":
        up(cfg)
        print(
            f"模拟企业库与报告缓存已就绪，端口 {cfg['P2_DB_PORT']}、{cfg['P2_CACHE_PORT']}。使用 scripts/services.py start 启动工作台。"
        )
    elif args.action == "start":
        if __package__:
            from .start import main as start_workbench
        else:
            from start import main as start_workbench

        os.environ.update(urls(cfg))
        start_workbench(["--demo", "--port", str(args.port)])
    else:
        compose(cfg, "stop")
