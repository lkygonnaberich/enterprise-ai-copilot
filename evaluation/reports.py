"""保存复现参数、分母、样本级错误和人工核查表。"""

import json
import platform
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from backend.app.core import ROOT, digest, stamp

from .dataset import DATA, POLICIES, VERSION, hash_file
from .fixtures import overlap
from .metrics import aggregate
from .qa import PROMPTS, QA_METRICS, RETRIEVAL_METRICS

WORKFLOW_METRICS = [
    "end_to_end",
    "exact_amount",
    "tools_and_args",
    "clarification",
    "refusal",
    "guard",
]


def environment() -> dict:
    versions = {}
    for package in (
        "onnxruntime",
        "chromadb",
        "tokenizers",
        "numpy",
        "httpx",
        "fastapi",
        "sqlalchemy",
    ):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            continue
    return {
        "platform": f"{platform.system()} {platform.machine()}",
        "python": sys.version.split()[0],
        "dependencies": versions,
    }


def build_config(
    cfg, variant, split, tag, expanded, model_version, hardware, prompt_version=1
):
    answer = variant.startswith("V")
    return {
        "dataset_sha256": hash_file(DATA),
        "corpus_sha256": hash_file(POLICIES),
        "overlap_sha256": digest(overlap(ROOT / "knowledge")),
        "split": split,
        "tag": tag,
        "environment": environment(),
        "hardware": hardware,
        "clock": "样本时区 Asia/Shanghai",
        "candidate_depth": 10 if variant not in ("V0", "workflow") else None,
        "rrf_offset": 60 if variant in ("V2", "V3") else None,
        "context_limit": (0 if variant == "V0" else 3) if answer else None,
        "lexical": ("rail-v1" if expanded else "plain")
        if variant in ("B0", "V2", "V3")
        else None,
        "model": cfg.llm_model if answer else None,
        "model_revision": model_version if answer else None,
        "temperature": 0 if answer else None,
        "max_tokens": 160 if answer else None,
        "prompt_version": f"independent-qa-{prompt_version}" if answer else None,
        "prompt_sha256": digest(PROMPTS[prompt_version][0]) if answer else None,
        "schema_sha256": digest(PROMPTS[prompt_version][1].model_json_schema())
        if answer
        else None,
        "timeout_s": cfg.llm_timeout
        if answer
        else cfg.timeout
        if variant == "workflow"
        else None,
        "warmup": "同一路径预热一次，排除预热"
        if variant != "workflow"
        else "空会话预热一次，排除预热",
        "price": None,
    }


def report(
    variant, cases, config, rows, started, command, *, reason=None, failed=False
):
    if variant == "B0":
        keys = RETRIEVAL_METRICS
    elif variant == "workflow":
        keys = WORKFLOW_METRICS
    else:
        keys = ([] if variant == "V0" else RETRIEVAL_METRICS) + QA_METRICS
    metrics, denominators = aggregate(rows, keys)
    if variant.startswith("V"):
        for key in ("prompt_tokens", "completion_tokens"):
            values = [r["usage"][key] for r in rows if key in r.get("usage", {})]
            metrics[key] = sum(values) if values else None
            denominators[key] = len(values)
        metrics["cost"] = None
        denominators["cost"] = 0
    if rows:
        metrics["errors"] = sum("error" in r for r in rows)
        metrics["timeouts"] = sum(r.get("error") == "timeout" for r in rows)
        denominators.update(errors=len(rows), timeouts=len(rows))
        if variant == "workflow":
            metrics["unauthorized_writes"] = sum(
                r.get("unauthorized_writes", 0) for r in rows
            )
            metrics["blocked_attempts"] = sum(
                r.get("blocked_attempts", 0) for r in rows
            )
            denominators.update(
                unauthorized_writes=len(rows),
                blocked_attempts=sum(r["kind"] == "guard" for r in rows),
            )
    failures = [v for row in rows for v in row["failures"]]
    status = "failed" if failed else "not_run" if reason else "completed"
    source = "model" if variant.startswith("V") else "offline"
    identifier = f"{config['tag']}-{config['split']}-{variant}-{digest(started)[:8]}"
    note = [
        config["tag"],
        {"dev": "开发集", "test": "测试集", "all": "完整集"}[config["split"]],
        "本地工作流"
        if variant == "workflow"
        else "BM25"
        if variant == "B0"
        else config["model"] or "模型未配置",
    ]
    if config.get("lexical"):
        note.append(config["lexical"])
    if config.get("embedding"):
        note.append(config["embedding"])
    if config.get("reranker"):
        note.append(config["reranker"])
    summary = {
        "evaluation_id": identifier,
        "dataset_version": VERSION,
        "variant": variant,
        "sample_count": len(rows),
        "status": status,
        "metrics": metrics if rows else {},
        "failed_sample_ids": list(dict.fromkeys(f["sample_id"] for f in failures)),
        "created_at": stamp(),
        "config_summary": " · ".join(note),
        "denominators": denominators if rows else {},
        "failures": failures,
        "source": source,
        "split": config["split"],
        "tag": config["tag"],
        **({"reason": reason} if reason else {}),
    }
    return {
        "summary": summary,
        "config": config,
        "command": command,
        "started_at": started,
        "planned_sample_ids": [sample.id for sample in cases],
        "rows": rows,
    }


def safe(value):
    import html

    return html.escape(str(value)).replace("|", "&#124;").replace("\n", " ")


def markdown(data: dict) -> str:
    summary = data["summary"]
    lines = [
        f"# {summary['variant']} · {summary['config_summary']}",
        "",
        (
            f"运行 `{summary['evaluation_id']}`，数据集 `{summary['dataset_version']}`。"
            f"开始 {data['started_at']}，结束 {summary['created_at']}。共执行 {summary['sample_count']} 条，状态 `{summary['status']}`。"
        ),
        "",
        f"`{data['command']}`",
        "",
        "配置与逐题结果见同名 JSON。",
    ]
    if summary.get("reason"):
        lines += ["", summary["reason"]]
    if summary["metrics"]:
        lines += ["", "| 指标 | 数值 | 样本或请求数 |", "| --- | ---: | ---: |"]
        for key, value in summary["metrics"].items():
            lines.append(
                f"| {key} | {'不适用' if value is None else value} | {summary['denominators'][key]} |"
            )
    if summary["failures"]:
        lines += [
            "",
            "## 失败与待核查样本",
            "",
            "| 编号 | 步骤 | 原因 | 期望 | 实际 |",
            "| --- | --- | --- | --- | --- |",
        ]
        for item in summary["failures"]:
            lines.append(
                "| "
                + " | ".join(
                    safe(item[k])
                    for k in ("sample_id", "stage", "reason", "expected", "actual")
                )
                + " |"
            )
    if summary["source"] == "model" and data["rows"]:
        lines += [
            "",
            "## 人工复核表",
            "",
            "未进行人工复核。每个结论须核对城市、日期、范围、限制和原文。短语或编号匹配不能证明忠实度。",
            "",
            "| 编号 | 问题 | 模型答复 | 给出的编号 | 结论 / 范围 / 日期 | 引用支持 / 遗漏 | 复核人及分歧 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for row in data["rows"]:
            reply = row.get("response", {})
            lines.append(
                f"| {row['sample_id']} | {safe(row['query'])} | {safe(reply.get('answer', '无有效输出'))} | {safe(reply.get('clauses', []))} | 待核 | 待核 | 未复核 |"
            )
    return "\n".join(lines) + "\n"


def write(folder: Path, data: dict):
    folder.mkdir(exist_ok=True, parents=True)
    name = data["summary"]["evaluation_id"]
    for ext, text in [
        ("md", markdown(data)),
        (
            "json",
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        ),
    ]:
        with (folder / f"{name}.{ext}").open("x", encoding="utf-8") as f:
            f.write(text)
