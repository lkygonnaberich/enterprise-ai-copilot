"""独立评测入口。只在明确点选 V 系列时调用配置的回答模型。"""

import argparse
import re
from dataclasses import replace
from pathlib import Path

from backend.app.core import ROOT, Config, stamp
from backend.app.providers import chat

from .dataset import load
from .fixtures import Fixtures
from .qa import VARIANTS, qa_case
from .reports import build_config, report, write


def evaluate(
    cfg, items, variant, split, tag, expanded, model_version, hardware, prompt_version=1
):
    cases = [
        c
        for c in items
        if (split == "all" or c.split == split) and (variant == "workflow" or c.qa)
    ]
    if variant in ("B0", "workflow", "V0"):
        cfg = replace(
            cfg, embedding_backend="none", rerank_enabled=False, retrieval_mode="bm25"
        )
    started = stamp()
    config = build_config(
        cfg, variant, split, tag, expanded, model_version, hardware, prompt_version
    )
    command = (
        f"python -m evaluation.run --variants {variant} --split {split} --tag {tag}"
    )
    if not expanded:
        command += " --plain"
    if prompt_version > 1:
        command += f" --prompt-v{prompt_version}"
    if model_version and variant.startswith("V"):
        command += f" --model-version {model_version}"
    if hardware:
        command += f" --hardware {hardware}"
    rows = []

    def finish(reason=None, failed=False):
        return report(
            variant, cases, config, rows, started, command, reason=reason, failed=failed
        )

    if variant.startswith("V") and cfg.actual_mode != "llm":
        return finish("未启用回答模型或未配置可用地址。")
    if variant in ("V1", "V2", "V3") and cfg.embedding_backend == "none":
        return finish("未启用独立向量模型。")
    if variant == "V3" and not cfg.rerank_enabled:
        return finish("未配置本地重排。")
    provider = chat.make_provider(cfg) if variant.startswith("V") else None
    with Fixtures(cfg) as clients:
        for item in cases:
            client = clients.get(item)
            engine = client.app.state.db.retrieval
            if variant in ("V1", "V2", "V3"):
                if not engine.version or engine.failed:
                    return finish("向量依赖、模型或索引未就绪。")
                config.update(
                    index_version=engine.version,
                    embedding=engine.encoder.name,
                    dimension=engine.encoder.dimension,
                    embedding_sha256=engine.encoder.model_sha,
                    embedding_tokenizer=engine.encoder.token_sha,
                )
            if variant == "V3":
                if engine.rerank != "ready":
                    return finish("重排模型不可用。")
                config.update(
                    reranker=engine.cross.name,
                    rerank_sha256=engine.cross.model_sha,
                    rerank_tokenizer=engine.cross.token_sha,
                )
        if variant == "workflow":
            from .workflow import warmup, workflow_case

            warmup(clients.get(cases[0]))
        else:
            qa_case(
                clients.get(cases[0]),
                cases[0],
                variant,
                cfg,
                provider,
                expanded,
                prompt_version,
            )
        for sample in cases:
            client = clients.get(sample)
            if variant == "workflow":
                row = workflow_case(client, sample)
            else:
                row = qa_case(
                    client, sample, variant, cfg, provider, expanded, prompt_version
                )
            rows.append(row)
            print(variant, split, sample.id, "检查项", len(row["failures"]), flush=True)
    if provider and all("error" in r for r in rows):
        return finish("所有回答均未取得有效输出。", True)
    return finish()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--variants",
        choices=[*VARIANTS, "workflow"],
        default=["B0", "workflow"],
        nargs="+",
    )
    parser.add_argument("--split", choices=["dev", "test", "all"], default="test")
    parser.add_argument("--model-version", default="")
    parser.add_argument("--hardware", default="")
    parser.add_argument(
        "--plain", action="store_true", help="关闭词汇扩展，复现原始检索"
    )
    parser.add_argument("--tag", default="local")
    prompt = parser.add_mutually_exclusive_group()
    prompt.add_argument(
        "--prompt-v2",
        action="store_const",
        dest="prompt_version",
        const=2,
        default=1,
        help="中文动作优先",
    )
    prompt.add_argument(
        "--prompt-v3",
        action="store_const",
        dest="prompt_version",
        const=3,
        help="中文动作加可见证据标签",
    )
    parser.add_argument("--out", type=Path, default=ROOT / "runtime/evaluations")
    args = parser.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_.-]{1,40}", args.tag) or not all(
        re.fullmatch("[a-zA-Z0-9_./-]{0,120}", value)
        for value in (args.model_version, args.hardware)
    ):
        parser.error("标签和版本请使用简短的英文、数字、下划线、点或连字符。")
    if args.plain and "workflow" in args.variants:
        parser.error("工作流在应用内独立运行，不使用 --plain。")
    if args.prompt_version > 1 and any(not v.startswith("V") for v in args.variants):
        parser.error("选用提示词版本只适用于 V0–V3。")
    items = load()
    config = (
        Config.load() if any(v.startswith("V") for v in args.variants) else Config()
    )
    failed = False
    for variant in args.variants:
        data = evaluate(
            config,
            items,
            variant,
            args.split,
            args.tag,
            not args.plain,
            args.model_version,
            args.hardware,
            args.prompt_version,
        )
        write(args.out, data)
        summary = data["summary"]
        print(
            summary["evaluation_id"], summary["status"], summary["metrics"], flush=True
        )
        failed |= summary["status"] == "failed"
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
