"""从固定的 P1 批次生成可复核的对照表，原始运行文件保持只读。"""

import argparse

from backend.app.core import ROOT

from .audit import BATCHES, CONTROL, MODEL_BATCHES, audit

TARGET = ROOT / "docs/experiment_tables.md"
LABELS = {
    "original": "原始",
    "expanded": "扩展",
    "first": "首次",
    "regression": "回归",
    "controlled": "问答一",
    "improved": "问答二",
    "anchored": "问答三",
}


def render(table):
    out = [
        "# P1 逐组实测数据",
        "",
        "由 [汇总程序](../evaluation/summary.py) 读取已核验的固定批次生成。点击方案看对应报告，同名 JSON 包含逐题输入、参数及失败明细。说明与复现见[评测手册](evaluation.md)。",
        "",
        "**读表**　检索栏为宏平均，分母只含有参考依据的题。其他检查显示通过数 / 适用数。自动命中不能证明回答忠实。缺失、不适用均显示 —。三轮使用同一回答模型，按方案配对复用检索条件。变动项为提示词、输出字段与第三轮的证据标签。",
    ]
    for split, name in [("dev", "开发集"), ("test", "测试集")]:

        def row(tag, variant, part=split):
            summary = table[tag, part, variant]["summary"]
            title = LABELS[tag] + (" · " + variant if variant != "workflow" else "")
            return (
                summary,
                f"[{title}](../evaluation/results/reports/{summary['evaluation_id']}.md)",
            )

        def ratio(s, k):
            n = s["denominators"].get(k)
            if not n or s["metrics"].get(k) is None:
                return "—"
            return f"{round(s['metrics'][k] * n)}/{n}"

        def pair(s, k):
            values = s["metrics"]
            if values.get(k + "_p50") is None:
                return "—"
            return f"{values[k + '_p50']:.1f} / {values[k + '_p95']:.1f}"

        out += [
            "",
            f"## {name}",
            "",
            "### 检索质量",
            "",
            "| 方案 | 有依据 / 全部 | Recall@1 | Recall@3 | Recall@5 | MRR@10 |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for tag, variants in [
            ("original", ["B0"]),
            ("expanded", ["B0"]),
            ("controlled", CONTROL[1:]),
        ]:
            for variant in variants:
                s, link = row(tag, variant)
                m = s["metrics"]
                n = s["denominators"]["recall_at_3"]
                out.append(
                    f"| {link} | {n}/{s['sample_count']} | {m['recall_at_1']:.4f} | {m['recall_at_3']:.4f} | {m['recall_at_5']:.4f} | {m['mrr_at_10']:.4f} |"
                )
        out += [
            "",
            "V0 无检索。三轮问答的检索输入一致，此处只列问答一。",
            "",
            "### 开放问答的自动检查",
            "",
            "| 方案 | 类型 | 类型与短语 | 拒答及冲突 | 追问 | 引用集合 | 至少一项失败 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for tag in MODEL_BATCHES:
            for variant in CONTROL:
                s, link = row(tag, variant)
                cells = [
                    ratio(s, k)
                    for k in (
                        "decision_match",
                        "key_points",
                        "refusal",
                        "clarification",
                        "citation_set",
                    )
                ]
                out.append(
                    "| "
                    + " | ".join(
                        [
                            link,
                            *cells,
                            f"{len(s['failed_sample_ids'])}/{s['sample_count']}",
                        ]
                    )
                    + " |"
                )
        out += [
            "",
            "### 确定性工作流",
            "",
            "| 批次 | 端到端 | 四项金额 | 工具和关键参数 | 追问 | 拒答 | 保护 | 非授权工单 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for tag in ["first", "regression"]:
            s, link = row(tag, "workflow")
            cells = [
                ratio(s, k)
                for k in (
                    "end_to_end",
                    "exact_amount",
                    "tools_and_args",
                    "clarification",
                    "refusal",
                    "guard",
                )
            ]
            out.append(
                "| "
                + " | ".join([link, *cells, str(s["metrics"]["unauthorized_writes"])])
                + " |"
            )
        out += [
            "",
            "### 时延与用量",
            "",
            "时间单位为毫秒，成对列出 P50 / P95。首响与完成的分母见原报告。运行时有并发构建或测试，这些数据用于定位耗时，不能据此比较提示词速度。未提供价格，不估算费用。",
            "",
            "| 批次 | 样本 | 检索 | 重排 | 首个有效响应 | 完成 | 输入 / 输出 token | 请求错误 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for tag, variants in BATCHES.items():
            for variant in variants:
                s, link = row(tag, variant)
                m = s["metrics"]
                tokens = (
                    f"{m['prompt_tokens']} / {m['completion_tokens']}"
                    if m.get("prompt_tokens") is not None
                    and m.get("completion_tokens") is not None
                    else "—"
                )
                out.append(
                    "| "
                    + " | ".join(
                        [
                            link,
                            str(s["sample_count"]),
                            *[
                                pair(s, k)
                                for k in (
                                    "retrieval_ms",
                                    "rerank_ms",
                                    "first_ms",
                                    "done_ms",
                                )
                            ],
                            tokens,
                            str(m["errors"]),
                        ]
                    )
                    + " |"
                )
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="更新自动生成的汇总页。默认只校验"
    )
    args = parser.parse_args()
    content = render(audit(ROOT / "evaluation/results/reports", release=True))
    if args.write:
        TARGET.write_text(content, encoding="utf-8", newline="\n")
    elif TARGET.read_text(encoding="utf-8") != content:
        raise SystemExit("汇总页与运行记录不符，请核对原始结果。")
    print("对照表与固定批次一致。")
