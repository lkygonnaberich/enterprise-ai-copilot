"""由 scripts/start.py 在项目虚拟环境中调用。不会保存临时输入的密钥。"""

import argparse
import getpass
import os
import sys
import time
import warnings

from dotenv import dotenv_values

from backend.app.core import DEEPSEEK_BASE, ROOT, Config

from .cli_output import configure_output


def can_prompt() -> bool:
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return False
        if os.name != "nt":
            return True

        # Windows 的 NUL 也是字符设备，isatty() 为真时仍需确认有控制台。
        import ctypes
        import msvcrt
        from ctypes import wintypes

        handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdin.fileno()))
        mode = wintypes.DWORD()
        return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))
    except (OSError, ValueError):
        return False


def settings() -> Config:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        values = dotenv_values(ROOT / ".env", encoding="utf-8-sig", interpolate=False)
        key = (values.get("DEEPSEEK_API_KEY") or "").strip()
    if not key:
        if not can_prompt():
            raise SystemExit(
                "请在交互终端启动，或在根目录 .env 配置 DEEPSEEK_API_KEY。"
            )
        try:
            with warnings.catch_warnings():
                # 不支持隐藏输入时禁止 getpass 回退到明文回显。
                warnings.simplefilter("error", getpass.GetPassWarning)
                key = getpass.getpass(
                    "请输入 DeepSeek API Key（输入不显示，回车确认） "
                ).strip()
        except (EOFError, KeyboardInterrupt, OSError, getpass.GetPassWarning):
            raise SystemExit(
                "已取消或终端不支持隐藏输入。可在 .env 配置 DEEPSEEK_API_KEY。"
            ) from None
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise SystemExit("密钥为空或含有无效字符，请检查后重试。")
    # 快捷模式固定官方地址和独立库，避免沿用其他服务商的 URL、凭据或演示数据。
    return Config(
        mode="llm",
        llm_base_url=DEEPSEEK_BASE,
        llm_model="deepseek-flash",
        llm_api_key=key,
        llm_timeout=30,
        timeout=120,
        database_url="sqlite:///runtime/deepseek.sqlite3",
        demo_auth=True,
    )


def check(config: Config) -> None:
    """只测一轮意图识别，不建立业务数据库，也不触发工具。"""
    from backend.app.agents.advisor import Advisor
    from backend.app.schemas.contracts import TaskState

    advisor = Advisor(config, time.monotonic() + config.llm_timeout + 1, lambda: None)
    intent = advisor.route("深圳住宿上限是多少？", TaskState())
    if advisor.reason:
        reason = advisor.reason.removesuffix("，已使用本地流程。")
        raise SystemExit(f"连接检查未通过。{reason}。")
    if intent != "policy_qa":
        raise SystemExit("接口已响应，但虚构问题的意图识别偏离预期。")
    call = advisor.calls[0]
    source = "模拟测试" if call["source"] == "simulated" else "模型实测"
    print(
        f"{source}通过。{config.llm_model} 已返回制度问答意图，用时 {call['duration_ms']} 毫秒。"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument(
        "--check", action="store_true", help="只发一次模型请求，会产生用量"
    )
    args = parser.parse_args()
    print(
        "仅使用虚构数据。模型请求会发往 DeepSeek 官方服务并按账户用量计费。", flush=True
    )
    if args.check:
        print("即将发送一条虚构的深圳住宿上限问题。", flush=True)
    cfg = settings()
    if args.check:
        check(cfg)
        return

    import uvicorn

    from backend.app.main import create_app

    print(
        f"DeepSeek 模型版采用独立数据库。打开 http://127.0.0.1:{args.port} ，Ctrl+C 停止。"
    )
    uvicorn.run(
        create_app(cfg),
        host="127.0.0.1",
        port=args.port,
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    configure_output()
    main()
