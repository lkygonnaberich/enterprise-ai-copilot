"""用已有依赖复跑离线 P0 至 P2。测试只使用隔离数据库，不连接个人演示库。"""

import os
import subprocess

if __package__:
    from .cli_output import configure_output
    from .frontend import ROOT, npm
else:
    from cli_output import configure_output

    from frontend import ROOT, npm


def verify() -> None:
    python = (
        ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    if not python.is_file() or not (ROOT / "frontend/node_modules").is_dir():
        raise SystemExit("缺少依赖，请先运行 scripts/setup.py。")

    # 本流程不安装依赖、不下载浏览器、不更新生成文件。
    os.environ.update(
        PYTHONUTF8="1",
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        PIP_NO_INDEX="1",
        npm_config_offline="true",
        npm_config_update_notifier="false",
        PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD="1",
    )

    def check(*args: str) -> None:
        print("运行", " ".join(args), flush=True)
        subprocess.run([str(python), "-B", *args], cwd=ROOT, check=True)

    check("scripts/setup.py", "--check-runtime")
    check("-m", "pip", "check")
    check("-m", "ruff", "check", "backend", "scripts", "tests", "evaluation")
    check("-m", "openapi_spec_validator", "docs/openapi.yaml")
    check("tests/verify_contract.py")
    check("-m", "evaluation.summary")
    check("scripts/package_source.py")
    check("-m", "pytest", "-q", "-ra", "backend/tests", "tests")
    npm(["run", "api:types", "--", "--check"])
    npm(["test"])
    npm(["run", "build"])
    npm(["run", "test:e2e"])
    print("离线检查完成。验收范围与运行条件请参阅 docs/acceptance.md。")


if __name__ == "__main__":
    configure_output()
    try:
        verify()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
