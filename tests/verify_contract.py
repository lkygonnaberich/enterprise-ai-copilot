"""可选的阶段 A 契约验收。依赖安装命令见 docs/environment.md。"""

import json
import re
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate

DOCS = Path(__file__).resolve().parents[1] / "docs"


def main() -> None:
    spec = yaml.safe_load((DOCS / "openapi.yaml").read_text(encoding="utf-8"))
    guide = (DOCS / "api.md").read_text(encoding="utf-8")
    validate(spec)
    operations = [
        op["operationId"] for methods in spec["paths"].values() for op in methods.values()
    ]
    if len(operations) != len(set(operations)):
        raise AssertionError("operationId 重复")

    def model(name: str) -> Draft202012Validator:
        schema = {"$ref": f"#/components/schemas/{name}", "components": spec["components"]}
        return Draft202012Validator(schema, format_checker=FormatChecker())

    examples = re.findall(r"\*\*(\w+)\*\*\s+```json\s+(.*?)\n```", guide, re.DOTALL)
    samples = {name: json.loads(raw) for name, raw in examples}
    for name, raw in examples:
        model(name).validate(json.loads(raw))

    send = spec["paths"]["/sessions/{id}/messages"]["post"]
    events = send["responses"]["200"]["content"]["text/event-stream"]["x-event-schemas"]
    frames = re.findall(r"id: (\d+)\nevent: (\w+)\ndata: ([^\n]+)", guide)
    if not frames or len(frames) != guide.count("\nevent: "):
        raise AssertionError("未能完整读取 SSE 示例")
    for seq, event, raw in frames:
        value = json.loads(raw)
        if int(seq) != value["seq"]:
            raise AssertionError("事件 ID 与 seq 不一致")
        model(events[event]["$ref"].split("/")[-1]).validate(value)

    confirmation = samples["Confirmation"]
    summary = samples["ExpenseSummary"]
    invalid = [
        ("Login", {"profile":"employee","tenant":"unlisted"}),
        ("SaveFlow", {**samples["SaveFlow"],"nodes":["materials","itinerary"]}),
        ("SaveFlow", {**samples["SaveFlow"],"nodes":["materials","policy","policy"]}),
        ("RunReview", {**samples["RunReview"],"strategy":"skip"}),
        ("SendSandbox", {**samples["SendSandbox"],"amount_cny":"2.00"}),
        ("SendSandbox", {**samples["SendSandbox"],"confirmed":False}),
        ("RecallSandbox", {"delivery_id":"some","confirmed":1}),
        ("Money", 5.2),
        ("Money", "5.2"),
        ("Money", "-1.00"),
        ("Price", "100000000.00"),
        ("Confirmation", {**confirmation, "confirmed": False}),
        ("Confirmation", {**confirmation, "owner_id": "other"}),
        ("DraftEdit", {"version": 1, "patch": {}}),
        ("DraftEdit", {"version": 1, "patch": {}, "recalculate": True}),
        ("ExpenseSummary", {**summary, "condition": None}),
        ("ExpenseSummary", {**summary, "pending_cny": None}),
        (
            "Done",
            {
                "run_id": "r",
                "seq": 1,
                "status": "running",
                "actual_mode": "demo",
                "revision": 1,
                "missing": [],
            },
        ),
        (
            "DraftReady",
            {
                "run_id": "r",
                "seq": 1,
                "draft_id": "d",
                "version": 1,
                "can_confirm": True,
                "route": "blocked",
            },
        ),
    ]
    for name, value in invalid:
        if model(name).is_valid(value):
            raise AssertionError(f"应当拒绝该样本 {name} {value}")
    print(
        f"OpenAPI OK | operations={len(operations)} | JSON={len(examples)} "
        f"| SSE={len(frames)} | rejected={len(invalid)}"
    )


if __name__ == "__main__":
    main()
