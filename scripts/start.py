"""单进程启动。演示身份需要显式的本机启动选项或环境配置。"""

import argparse
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--demo", action="store_true", help="在本机启用模拟账户和离线模式"
    )
    mode.add_argument(
        "--deepseek",
        action="store_true",
        help="本机模拟账户，DeepSeek 官方 API，独立实验库",
    )
    parser.add_argument(
        "--check", action="store_true", help="限 --deepseek，发送一次计费测试请求后退出"
    )
    parser.add_argument("--port", type=int, help="默认 8000，--deepseek 默认 8001")
    args = parser.parse_args(argv)
    if args.check and not args.deepseek:
        parser.error("--check 仅可与 --deepseek 同用")
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("端口必须在 1 至 65535 之间")
    python = (
        ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    if not python.is_file():
        raise SystemExit("请先运行 scripts/setup.py。")
    if args.demo:
        os.environ.update(
            APP_MODE="demo",
            ENABLE_LOCAL_DEMO_AUTH="true",
            EMBEDDING_BACKEND="none",
            RERANK_ENABLED="false",
            RETRIEVAL_MODE="bm25",
        )
    os.environ["PYTHONUTF8"] = "1"
    cmd = [str(python), "-m"]
    if args.deepseek:
        cmd.extend(["scripts.deepseek", "--port", str(args.port or 8001)])
        if args.check:
            cmd.append("--check")
    else:
        cmd.extend(
            [
                "uvicorn",
                "backend.app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(args.port or 8000),
                "--no-proxy-headers",
                "--no-access-log",
            ]
        )
    try:
        raise SystemExit(subprocess.call(cmd, cwd=ROOT))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if __package__:
        from .cli_output import configure_output
    else:
        from cli_output import configure_output

    configure_output()
    main()
