"""只读复算历史报告的汇总和分母。不会发起模型请求。"""

import argparse
from pathlib import Path

from backend.app.core import ROOT, digest
from backend.app.providers.chat import decode
from backend.app.schemas.contracts import Evaluation

from .dataset import DATA, POLICIES, VERSION, Case, hash_file, load
from .fixtures import overlap
from .metrics import retrieve
from .qa import (
    PROMPTS,
    RETRIEVAL_METRICS,
    ReplyV3,
    Response,
    anchors,
    brief,
    expected_decision,
    issue,
    score_answer,
)
from .reports import markdown, report

VERSIONS = {f"independent-qa-{n}": p[0] for n, p in PROMPTS.items()}
MODEL_BATCHES = ("controlled", "improved", "anchored")
CONTROL = ("V0", "V1", "V2", "V3")
BATCHES = {
    "original": ("B0",),
    "expanded": ("B0",),
    "first": ("workflow",),
    "regression": ("workflow",),
    **{k: CONTROL for k in MODEL_BATCHES},
}


def check(ok: bool, why: str):
    if not ok:
        raise ValueError(why)


def check_answer(row: dict, case: Case, variant: str, retrieval: dict) -> None:
    wanted = expected_decision(case)
    check(row["expected_decision"] == wanted, f"{case.id} 参考动作不符")
    check(("response" in row) != ("error" in row), f"{case.id} 缺少答复或错误状态冲突")
    result = Response.model_validate(row["response"]) if "response" in row else None
    replay = brief(case)
    replay["context"] = row["context"]
    if result is None:
        check(
            row["error"] in ("timeout", "invalid_response"),
            f"{case.id} 非法请求错误标记",
        )
        issue(replay, "provider", "超时或未返回可校验的结构", wanted, row["error"])
    score_answer(replay, case, variant, result)
    check(
        row["metrics"] == {**retrieval, **replay["metrics"]},
        f"{case.id} 原答复与评分不符",
    )
    check(
        replay["failures"] == [f for f in row["failures"] if f["stage"] != "retrieval"],
        f"{case.id} 答复失败说明不符",
    )


def validate(data: dict, items: list[Case]) -> None:
    summary = data["summary"]
    Evaluation.model_validate(summary)
    config, rows = data["config"], data["rows"]
    variant, split = summary["variant"], summary["split"]
    check(
        (config["tag"], config["split"]) == (summary["tag"], split),
        "批次或数据分组不符",
    )
    check(
        f"{config['tag']}-{split}-{variant}-{digest(data['started_at'])[:8]}"
        == summary["evaluation_id"],
        "运行编号与配置不符",
    )
    check(summary["dataset_version"] == VERSION, "数据集版本有变更")
    check(config["dataset_sha256"] == hash_file(DATA), "问题快照有变更")
    check(config["corpus_sha256"] == hash_file(POLICIES), "语料快照有变更")
    check(
        config["overlap_sha256"] == digest(overlap(ROOT / "knowledge")),
        "冲突快照有变更",
    )
    if variant in CONTROL:
        check(
            config["prompt_sha256"] == digest(VERSIONS[config["prompt_version"]]),
            "提示词有变更",
        )
        version = int(config["prompt_version"].rsplit("-", 1)[1])
        # 第一次 controlled 仅记录了提示词哈希。保留原始报告，不回填事后计算值。
        if "schema_sha256" in config or version != 1 or config["tag"] != "controlled":
            check(
                config.get("schema_sha256")
                == digest(PROMPTS[version][1].model_json_schema()),
                "输出契约有变更",
            )
    planned = [
        c
        for c in items
        if split in ("all", c.split) and (variant == "workflow" or c.qa)
    ]
    ids = [c.id for c in planned]
    check(data["planned_sample_ids"] == ids and bool(ids), "计划的样本集合不符")
    actual = [row["sample_id"] for row in rows]
    if summary["status"] == "not_run":
        check(not actual and bool(summary.get("reason")), "缺少未运行原因或混入样本")
    else:
        check(ids == actual, "样本缺少、重复或顺序不符")
    for row, case in zip(rows, planned, strict=bool(rows)):
        check(
            row["split"] == case.split
            and row["query"] == " / ".join(case.messages)
            and row["kind"] == case.kind
            and row["scenario_group"] == case.scenario_group,
            f"{case.id} 问题有变更",
        )
        if variant != "workflow":
            check(
                row["gold"] == case.clauses
                and row["snapshot"] == case.snapshot
                and row["expected"] == case.expected
                and row["reference_time"] == case.reference_time,
                f"{case.id} 参考依据有变更",
            )
            expected = {} if variant == "V0" else retrieve(case.clauses, row["ranked"])
            measured = {
                k: v for k, v in row["metrics"].items() if k in RETRIEVAL_METRICS
            }
            check(measured == expected, f"{case.id} 检索指标不符")
            missed = [f for f in row["failures"] if f["stage"] == "retrieval"]
            check(
                len(missed) == int(expected.get("recall_at_3", 1) < 1),
                f"{case.id} 检索失败记录不符",
            )
            if variant == "B0":
                check(
                    row["metrics"] == expected and row["failures"] == missed,
                    f"{case.id} 检索基线混入其他检查",
                )
            if variant in CONTROL:
                check(
                    row["context"] == row.get("ranked", [])[:3]
                    and (variant != "V0" or not row["context"]),
                    f"{case.id} 模型证据不符",
                )
                if config["prompt_version"] == "independent-qa-3":
                    options = anchors(row["context"])
                    schema = ReplyV3.model_json_schema()
                    schema["properties"]["basis"] = {
                        "type": "string",
                        "enum": list(options),
                    }
                    check(
                        row["schema_sha256"] == digest(schema),
                        f"{case.id} 引用契约不符",
                    )
                    if "response" in row:
                        check(
                            options[row["basis"]] == row["response"]["clauses"],
                            f"{case.id} 引用映射不符",
                        )
                check_answer(row, case, variant, expected)
        else:
            check(
                row["metrics"]["end_to_end"] == int(not row["failures"]),
                f"{case.id} 工作流结果不符",
            )
            check(len(row["turns"]) == len(case.messages), f"{case.id} 轮数不符")
            if case.amounts:
                check(
                    row["metrics"]["exact_amount"]
                    == int(case.amounts.model_dump() == row["amounts_cny"]),
                    f"{case.id} 金额评分不符",
                )
            if case.kind == "guard":
                check(
                    row["blocked_attempts"] == row["metrics"]["guard"],
                    f"{case.id} 保护检查不符",
                )
        check(
            all(f["sample_id"] == case.id for f in row["failures"]), "错误样本编号不符"
        )
    recomputed = report(
        variant,
        planned,
        config,
        rows,
        data["started_at"],
        data["command"],
        reason=summary.get("reason"),
        failed=summary["status"] == "failed",
    )["summary"]
    recomputed["created_at"] = summary["created_at"]
    check(recomputed == summary, "汇总、分母或失败记录与明细不符")


def check_pairs(table):
    for split in ("dev", "test"):
        for tag, variants in BATCHES.items():
            for variant in variants:
                check(
                    (tag, split, variant) in table,
                    f"{tag} {split} 缺少 {variant} 原始报告",
                )
                check(
                    table[tag, split, variant]["summary"]["status"] == "completed",
                    "未完成对照",
                )
        for tag in MODEL_BATCHES:
            ref = table[tag, split, "V0"]["config"]
            check(
                ref["prompt_version"]
                == f"independent-qa-{MODEL_BATCHES.index(tag) + 1}",
                f"{tag} 提示词版本有误",
            )
            for variant in CONTROL[1:]:
                cfg = table[tag, split, variant]["config"]
                for key in (
                    "model",
                    "model_revision",
                    "temperature",
                    "max_tokens",
                    "timeout_s",
                    "hardware",
                    "prompt_sha256",
                    "environment",
                    "warmup",
                ):
                    check(cfg[key] == ref[key], f"{tag} 组 {key} 不一致")
        for variant in CONTROL:
            a = table["controlled", split, variant]
            for tag in MODEL_BATCHES[1:]:
                b = table[tag, split, variant]
                for key in set(a["config"]) | set(b["config"]):
                    if key not in {
                        "prompt_sha256",
                        "schema_sha256",
                        "tag",
                        "prompt_version",
                    }:
                        check(
                            a["config"].get(key) == b["config"].get(key),
                            f"{variant} {tag} 的 {key} 不一致",
                        )
                check(
                    a["config"]["prompt_version"] != b["config"]["prompt_version"],
                    "提示词版本未变",
                )
                for key in ("context", "ranked", "query", "snapshot", "reference_time"):
                    check(
                        [r.get(key) for r in a["rows"]]
                        == [r.get(key) for r in b["rows"]],
                        f"{variant} 复测 {key} 有变更",
                    )


def audit(folder: Path, release: bool = False):
    items = load()
    table = {}
    files = sorted(folder.glob("*.json"))
    check(bool(files), "没有报告")
    n = 0
    for file in files:
        try:
            data = decode(file.read_bytes())
            summary = data["summary"]
            check(summary["evaluation_id"] == file.stem, "编号与文件名不一致")
            validate(data, items)
            check(
                markdown(data) == file.with_suffix(".md").read_text(encoding="utf-8"),
                "Markdown 与原始报告不符",
            )
            key = summary["tag"], summary["split"], summary["variant"]
            if release and key[0] in BATCHES:
                check(key not in table, "同批次有多份候选报告")
            table[key] = data
            n += len(data["rows"])
        except (KeyError, ValueError, TypeError, OSError) as error:
            raise ValueError(f"{file.name} 检查未通过，{error}") from error
    if release:
        check_pairs(table)
    print(f"已核对 {len(files)} 份报告，{n} 条样本执行明细。")
    return table


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--folder", type=Path, default=ROOT / "evaluation/results/reports"
    )
    parser.add_argument(
        "--release", action="store_true", help="另外核对三轮完整的成对对照条件"
    )
    opts = parser.parse_args()
    audit(opts.folder, opts.release)
