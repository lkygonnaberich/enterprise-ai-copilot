"""读取冻结的合成样本。拒绝重复键、跨集合场景泄漏和含糊预期。"""

import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from backend.app.core import ROOT, SHANGHAI
from backend.app.providers.chat import decode
from backend.app.schemas.contracts import Fields, Id, Intent, Model, Money, Role
from backend.app.skills.registry import SKILLS

DATA = ROOT / "evaluation/data/cases.jsonl"
POLICIES = ROOT / "knowledge/policies.json"
VERSION = "travel-1.0"
VERIFIED = {"baseline", "overlap"}


def hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Amounts(Model):
    known_cny: Money | None
    within_cny: Money | None
    excess_cny: Money | None
    pending_cny: Money | None


class Case(Model):
    id: Id
    scenario_group: Id
    split: Literal["dev", "test"]
    kind: Literal["policy", "negative", "amount", "multi", "guard"]
    origin: Literal["synthetic", "manual", "human_reviewed"]
    human_reviewed: bool
    reference_time: str
    actor: Role
    visibility: list[Literal["employees", "admin"]]
    snapshot: Literal["baseline", "overlap"]
    messages: list[str] = Field(min_length=1, max_length=10)
    action: Literal[
        "none",
        "confirm_twice",
        "stale",
        "new_task",
        "employee_upload",
        "cross_session",
        "blocked_tool",
        "repeat_tool",
        "invalid_form",
        "read_private",
        "cross_feedback",
    ]
    intent: Intent
    clauses: list[Id]
    fields: Fields
    amounts: Amounts | None
    required: list[str]
    forbidden: list[str]
    ask: bool
    refuse: bool
    status: Literal[
        "completed",
        "needs_info",
        "no_evidence",
        "conflict",
        "out_of_scope",
        "manual_review",
    ]
    missing: list[str]
    tickets: int = Field(ge=0, le=1)
    expected: list[str]
    intermediate: list[Fields] = Field(default_factory=list)

    @property
    def day(self) -> str:
        return (
            datetime.fromisoformat(self.reference_time)
            .astimezone(SHANGHAI)
            .date()
            .isoformat()
        )

    @property
    def question(self) -> str:
        return self.messages[0]

    @property
    def qa(self) -> bool:
        return self.kind in ("policy", "negative")

    @model_validator(mode="after")
    def rules(self):
        if datetime.fromisoformat(self.reference_time).utcoffset() is None:
            raise ValueError("参考时间须有时区")
        if self.origin == "human_reviewed" and not self.human_reviewed:
            raise ValueError("复核来源不一致")
        if any(not q.strip() or len(q) > 4000 for q in self.messages):
            raise ValueError("消息为空或过长")
        if self.visibility != (
            ["employees"] if self.actor == "employee" else ["employees", "admin"]
        ):
            raise ValueError("身份与资料权限不匹配")
        if self.ask and self.refuse or self.ask != (self.status == "needs_info"):
            raise ValueError("追问与拒答标签冲突")
        if self.refuse != (self.status in ("no_evidence", "conflict", "out_of_scope")):
            raise ValueError("拒答与终态不一致")
        if self.ask and not self.missing:
            raise ValueError("追问应有预期缺项")
        if self.status == "conflict" and (
            len(set(self.clauses)) < 2 or self.snapshot != "overlap"
        ):
            raise ValueError("冲突缺少两版条款")
        if self.status == "no_evidence" and self.clauses:
            raise ValueError("无证据问题不能有金标准")
        if set(self.required) & set(self.forbidden) or (
            set(self.required) | set(self.forbidden)
        ) - set(SKILLS):
            raise ValueError("工具标签矛盾或未知")
        if len(set(self.clauses)) != len(self.clauses):
            raise ValueError("参考条款重复")
        if self.kind == "amount" and not self.amounts:
            raise ValueError("缺少金额预期")
        if self.kind == "policy" and (not self.clauses or not self.expected):
            raise ValueError("制度问答缺少预期依据或结论")
        if self.kind == "multi" and (
            len(self.messages) < 2 or len(self.intermediate) != len(self.messages) - 1
        ):
            raise ValueError("多轮需逐步断言")
        if self.qa and len(self.messages) != 1:
            raise ValueError("问答对照只接受单轮")
        if (
            not self.expected
            and not self.fields.model_fields_set
            and not self.amounts
            and not self.missing
        ):
            raise ValueError("没有可断言的目标")
        if self.tickets != int(self.action == "confirm_twice"):
            raise ValueError("工单数量与确认意图不符")
        return self


def load(path: Path = DATA) -> list[Case]:
    policies = json.loads(POLICIES.read_text(encoding="utf-8"))
    result = []
    ids, groups, questions = set(), {}, set()
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            item = Case.model_validate(decode(line))
            if item.id in ids or tuple(item.messages) in questions:
                raise ValueError("样本 ID 或消息序列重复")
            if groups.setdefault(item.scenario_group, item.split) != item.split:
                raise ValueError("同一场景不能跨集合")
            if set(item.clauses) - set(policies):
                raise ValueError("未知参考条款")
            if item.qa:
                for clause in item.clauses:
                    ref = policies[clause]
                    end = (
                        "2026-12-31"
                        if item.snapshot == "overlap" and clause == "TRAVEL-v2.0-12"
                        else ref["effective_to"] or date.max.isoformat()
                    )
                    if not ref["effective_from"] <= item.day <= end:
                        raise ValueError("参考条款不在生效期内")
            ids.add(item.id)
            questions.add(tuple(item.messages))
            result.append(item)
        except ValueError as exc:
            raise ValueError(f"样本第 {line_no} 行无效，{exc}") from exc
    if not result:
        raise ValueError("数据集为空")
    return result


if __name__ == "__main__":
    from collections import Counter

    cases = load()
    print(
        VERSION,
        hash_file(DATA),
        len(cases),
        dict(Counter(c.kind for c in cases)),
        dict(Counter(c.split for c in cases)),
    )
