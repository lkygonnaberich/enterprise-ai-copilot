"""用兼容的 Node 执行 npm。Windows 下 npm.cmd 可能会优先选择其同目录的 node.exe。"""
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".venv" / "tools"
LOCAL = TOOLS / "node_modules" / "node-win-x64" / "bin" / "node.exe"


def npm(args: list[str], install_runtime: bool = False) -> None:
    command = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not command:
        raise SystemExit("请先安装带 npm 的 Node 24。")
    env = os.environ.copy()
    node = str(LOCAL) if LOCAL.is_file() else "node"
    version = subprocess.check_output([node, "-p", "process.versions.node"], text=True).strip()
    if tuple(map(int, version.split(".")[:2])) < (22, 12):
        if not (install_runtime and os.name == "nt" and platform.machine().upper() == "AMD64"):
            raise SystemExit("请安装 Node 24 或先运行 scripts/setup.py。")
        pinned = (ROOT / ".node-version").read_text().strip()
        subprocess.run([command, "install", "--prefix", str(TOOLS), "--no-fund", "--no-audit",
                        "--ignore-scripts", "--prefer-offline", f"node-win-x64@{pinned}"], check=True)
        node = str(LOCAL)
    if LOCAL.is_file():
        env["PATH"] = str(LOCAL.parent) + os.pathsep + env["PATH"]
    cli = Path(command).parent / "node_modules/npm/bin/npm-cli.js"
    prefix = [node, str(cli)] if cli.exists() else [command]
    subprocess.run([node, "--version"], check=True, env=env)
    subprocess.run([*prefix, *args], cwd=ROOT / "frontend", env=env, check=True)


if __name__ == "__main__":
    try:
        npm(sys.argv[1:])
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode if error.returncode >= 0 else 128 - error.returncode) from None
