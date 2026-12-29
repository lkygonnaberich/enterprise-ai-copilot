"""只读核对发布文件、链接和标识。仅显式指定 --out 时新建源码包。"""

import argparse
import hashlib
import re
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FIXED = [
    "README.md",
    "AGENTS.md",
    "Enterprise-Copilot-Codex.md",
    ".env.example",
    ".gitattributes",
    ".gitignore",
    ".node-version",
    ".dockerignore",
    "Dockerfile",
    "compose.yaml",
    "compose.ca.yaml",
    "compose.services.yaml",
    ".github/workflows/ci.yml",
    "backend/__init__.py",
    "backend/pyproject.toml",
    "backend/requirements.lock",
    "backend/retrieval.lock",
    "backend/container.py",
    "backend/tests/fixtures/guide.md",
    "docs/openapi.yaml",
    "docs/schema.sql",
    "docs/images/expense-review.png",
    "docs/images/nightly-mobile.png",
    "docs/images/policy-citation.png",
    "docs/images/feedback.png",
    "docs/images/evaluation.png",
    "docs/images/review-workflow.png",
    "docs/images/review-mobile.png",
    "docs/images/sandbox.png",
    "docs/images/inbox-mobile.png",
    "docs/images/draft-after-edit-mobile.png",
    "docs/images/draft-recheck-mobile.png",
    "docs/images/combined-policy-mobile.png",
    "docs/images/deepseek-simulated.png",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/tsconfig.json",
    "frontend/index.html",
    "frontend/public/mark.svg",
    "frontend/vite.config.ts",
    "frontend/playwright.config.ts",
    "knowledge/policies.json",
    "evaluation/data/cases.jsonl",
    "evaluation/results/probes/review.json",
    "evaluation/results/probes/storage-first.json",
    "evaluation/results/probes/storage.json",
    "evaluation/results/probes/storage-final.json",
    "evaluation/results/probes/tenant-index.json",
    "evaluation/results/probes/qwen-before.json",
    "evaluation/results/probes/qwen-tools.json",
    "evaluation/results/probes/qwen-final.json",
    "evaluation/results/probes/reference.json",
    "evaluation/results/probes/local-index.json",
]
PATTERNS = [
    "docs/*.md",
    "scripts/*.py",
    "tests/*.py",
    "backend/app/**/*.py",
    "backend/migrations/**/*.py",
    "backend/migrations/**/*.sql",
    "backend/tests/*.py",
    "frontend/src/**/*.ts",
    "frontend/src/**/*.vue",
    "frontend/src/**/*.css",
    "frontend/e2e/*.ts",
    "evaluation/*.py",
]
REPORTS = "evaluation/results/reports.sha256"
RELEASE_ROW = re.compile(
    r"([a-f0-9]{64})  ((?:original|expanded|first|regression|controlled|improved|anchored)"
    r"-(?:dev|test)-(?:workflow|B0|V[0-3])-[a-f0-9]{8}\.(?:md|json))"
)
LOCAL_DATA = re.compile(
    r"(?i)(?:[/]home[/][A-Za-z0-9._-]+[/]|[/]Users[/][^/\s]+[/]|[A-Z]:\\Users\\|[/]workspace[/]scratch|"
    r"icloud\.com/attachment|cvws\.icloud|-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-[A-Za-z0-9_-]{24,}|"
    r"gh[pousr]_[A-Za-z0-9]{30,}|AKIA[A-Z0-9]{16}|Bearer\s+[A-Za-z0-9._-]{32,}|"
    r"(?m:^\s*(?:LLM_API_KEY|DEEPSEEK_API_KEY|OPENAI_API_KEY|GITHUB_TOKEN)[ \t]*=[ \t]*[\"']?[A-Za-z0-9_-]{16,}))"
)


def reviewed_reports(root: Path) -> set[Path]:
    """仅选择已审查的历史文件，排除用户后来生成的同名批次。"""
    manifest = root / REPORTS
    if manifest.resolve() != manifest or manifest.stat().st_size > 32 * 1024:
        raise ValueError("报告清单路径或大小异常")
    files = set()
    for line in manifest.read_text(encoding="ascii").splitlines():
        row = RELEASE_ROW.fullmatch(line)
        if not row:
            raise ValueError("报告清单格式不符")
        checksum, name = row.groups()
        file = manifest.parent / "reports" / name
        if (
            file in files
            or file.resolve() != file
            or not file.is_file()
            or file.stat().st_size > 2 * 1024 * 1024
            or hashlib.sha256(file.read_bytes()).hexdigest() != checksum
        ):
            raise ValueError(f"报告重复、缺失或内容有变化，{name}")
        files.add(file)
    if not files or {f.stem for f in files if f.suffix == ".json"} != {
        f.stem for f in files if f.suffix == ".md"
    }:
        raise ValueError("报告需要 JSON 和 Markdown 成对提供")
    return {manifest, *files}


def select(root: Path) -> list[Path]:
    paths = {root / file for file in FIXED}
    for glob in PATTERNS:
        paths.update(root.glob(glob))
    paths.update(reviewed_reports(root))
    return sorted(paths)


def inspect_files(root: Path, paths: list[Path]) -> int:
    published = set(paths)
    links = 0
    for file in paths:
        name = file.relative_to(root)
        if (
            not file.is_file()
            or file.resolve() != file
            or file.stat().st_size > 2 * 1024 * 1024
        ):
            raise ValueError(f"文件缺失、软链或体积超限，{name}")
        if file.suffix == ".png":
            if not file.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError(f"图片类型不符，{name}")
            continue
        text = file.read_text(encoding="utf-8-sig")
        if LOCAL_DATA.search(text):
            raise ValueError(f"检测到疑似本机信息或凭据，需人工复核 {name}")
        if file.suffix != ".md":
            continue
        cleaned = re.sub(r"(?ms)^(\x60{3,}|~{3,})[^\n]*\n.*?^\1\s*$", "", text)
        for link in re.findall(r"!?\[[^\]\n]*\]\(([^)\n]+)\)", cleaned):
            if link.startswith(("https://", "http://", "mailto:", "#")):
                continue
            target = (file.parent / unquote(link.split("#")[0])).resolve()
            if target not in published and not any(
                target in p.parents and target.is_relative_to(root) for p in paths
            ):
                raise ValueError(f"{name} 的本地链接不在发布清单内，{link}")
            links += 1
    return links


def package(root: Path, dest: Path | None):
    files = select(root)
    links = inspect_files(root, files)
    print(
        f"核对 {len(files)} 个候选文件，{links} 个本地链接。仍需人工审查公开范围和截图。"
    )
    if not dest:
        return
    if dest.suffix.lower() != ".zip":
        raise ValueError("输出应为新建 .zip 文件")
    prefix = "enterprise-ai-copilot/"
    with ZipFile(dest, mode="x", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for file in files:
            name = prefix + file.relative_to(root).as_posix()
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            archive.writestr(
                info, file.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9
            )
    with ZipFile(dest) as archive:
        if archive.testzip() or any(
            archive.read(prefix + file.relative_to(root).as_posix())
            != file.read_bytes()
            for file in files
        ):
            raise ValueError("压缩包校验失败")
    print(
        f"已核对解压内容，{dest.stat().st_size} 字节，SHA-256 {hashlib.sha256(dest.read_bytes()).hexdigest()}"
    )


if __name__ == "__main__":
    if __package__:
        from .cli_output import configure_output
    else:
        from cli_output import configure_output

    configure_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="输出新 ZIP。不会覆盖已有文件")
    package(ROOT, parser.parse_args().out)
