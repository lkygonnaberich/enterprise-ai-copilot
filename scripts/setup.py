"""一次性准备隔离环境并构建 Web 工作台。重复执行不重建数据库。"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

if __package__:
    from .cli_output import configure_output
    from .frontend import ROOT, npm
else:
    from cli_output import configure_output

    from frontend import ROOT, npm


def check_python() -> None:
    if sys.version_info[:2] not in {(3, 11), (3, 12)}:
        raise SystemExit("请使用 Python 3.11 或 3.12，例如 py -3.11 scripts/setup.py。")


def check_runtime() -> None:
    """在实际运行服务的解释器中验证能力，仅使用临时内存库。"""
    check_python()
    from zoneinfo import ZoneInfo

    with sqlite3.connect(":memory:") as db:
        db.execute(
            "CREATE TABLE probe (payload TEXT CHECK(json_valid(payload))) STRICT"
        )
        db.execute("INSERT INTO probe VALUES ('{}')")
    db.close()
    print(
        "Python",
        sys.version.split()[0],
        "SQLite",
        sqlite3.sqlite_version,
        ZoneInfo("Asia/Shanghai"),
    )


def setup(retrieval: bool = False) -> None:
    check_python()
    python = (
        ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    if not python.is_file():
        # 版本管理器的启动器可能在解释器目录之外，pyvenv.cfg 需要真实的标准库路径。
        subprocess.run(
            [str(Path(sys.executable).resolve()), "-m", "venv", str(ROOT / ".venv")],
            check=True,
        )
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--timeout",
            "100",
            "-r",
            str(
                ROOT
                / (
                    "backend/retrieval.lock"
                    if retrieval
                    else "backend/requirements.lock"
                )
            ),
        ],
        check=True,
    )
    subprocess.run([str(python), "-m", "pip", "check"], check=True)
    subprocess.run(
        [str(python), str(Path(__file__).resolve()), "--check-runtime"], check=True
    )
    npm(["ci", "--no-audit", "--no-fund", "--prefer-offline"], install_runtime=True)
    npm(["run", "build"])
    print(
        "准备完毕。用同一 Python 运行 scripts/start.py --demo，打开 http://127.0.0.1:8000"
    )


if __name__ == "__main__":
    configure_output()
    if sys.argv[1:] == ["--check-runtime"]:
        check_runtime()
    else:
        import argparse

        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument(
            "--retrieval",
            action="store_true",
            help="额外安装本地 ONNX 和 Chroma 依赖，模型另行提供",
        )
        setup(parser.parse_args().retrieval)
