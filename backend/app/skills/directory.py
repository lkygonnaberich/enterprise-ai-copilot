"""注册表决定可见工具与调用权限。业务输入输出从生产类型生成。"""

from dataclasses import dataclass
from functools import cache

from pydantic import TypeAdapter

from ..agents.extract import Delta, ExtractionInput
from ..schemas.contracts import (
    Confirmation,
    ExpenseSummary,
    Fields,
    Materials,
    SearchInput,
    SearchResult,
    SkillCard,
    SkillList,
    Ticket,
    TicketQuery,
)
from .registry import SKILLS
from .report import Compliance, ComplianceInput, MaterialInput, ReportInput, Review
from .review import Charges


@dataclass
class Calculation:
    fields: Fields
    charges: Charges
    rail_scope: bool


TYPES = {
    "ExtractionInput": ExtractionInput,
    "Delta": Delta,
    "SearchInput": SearchInput,
    "SearchResult": SearchResult,
    "Fields + Charges": Calculation,
    "ExpenseSummary": ExpenseSummary,
    "ComplianceInput": ComplianceInput,
    "Compliance": Compliance,
    "MaterialInput": MaterialInput,
    "Materials": Materials,
    "ReportInput": ReportInput,
    "Review": Review,
    "TicketQuery": TicketQuery,
    "Ticket[]": list[Ticket],
    "Confirmation": Confirmation,
    "Ticket": Ticket,
}


@cache
def directory() -> SkillList:
    items = []
    for name, skill in SKILLS.items():
        items.append(
            SkillCard(
                name=name,
                description=skill.label,
                input_schema=TypeAdapter(TYPES[skill.input_type]).json_schema(),
                output_schema=TypeAdapter(TYPES[skill.output_type]).json_schema(),
                model_callable=skill.model_allowed,
                precondition=skill.precondition,
                example=skill.example,
                errors=list(skill.errors),
            )
        )
    return SkillList(items=items)
