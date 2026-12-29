"""让 Windows 重定向日志中的 Python 与 Node 输出使用相同编码。"""

import os
import sys
from io import TextIOWrapper


def configure_output() -> None:
    if os.name != "nt" or os.environ.get("PYTHONIOENCODING"):
        return
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    # pip 等 Python 子进程继承设置，无需更改终端代码页或用户环境。
    os.environ.setdefault("PYTHONUTF8", "1")
