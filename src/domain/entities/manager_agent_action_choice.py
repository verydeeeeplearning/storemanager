"""Server business selections; private tool text never becomes a repetition signature."""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from uuid import UUID

from src.domain.errors import InvalidValue
from src.domain.services.manager_workload_catalog import (
    MANAGER_AGENT_CASE_TOOL_NAMES,
    MANAGER_TOOL_NAMES,
)

MANAGER_BUSINESS_TOOL_NAMES = frozenset((*MANAGER_TOOL_NAMES, *MANAGER_AGENT_CASE_TOOL_NAMES))
MANAGER_ACTION_KINDS = MappingProxyType(
    {
        "manager_schedule_context": "READ",
        "manager_margin_evidence": "READ",
        "manager_margin_compute": "COMPUTE",
        "manager_grant_context": "READ",
        "manager_inventory_context": "READ",
        "schedule_check": "WAIT",
        "record_result": "REPORT",
        "complete_case": "COMPLETION_CANDIDATE",
        "ask_owner": "REQUEST_MISSING_INPUT",
        "handover": "ESCALATE",
    }
)
_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}")


def action_choice_token(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise InvalidValue(f"business choice needs its bounded server {name}")
    return value


@dataclass(frozen=True, slots=True)
class ManagerAgentActionSignature:
    tool_name: str
    kind: str
    wait_condition: str
    missing_inputs: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.tool_name not in MANAGER_BUSINESS_TOOL_NAMES:
            raise InvalidValue("only canonical business tools have action choices")
        if self.kind != MANAGER_ACTION_KINDS[self.tool_name]:
            raise InvalidValue("business action kind must match its canonical tool")
        if any(
            not isinstance(value, str) or not _CODE.fullmatch(value)
            for value in (self.kind, self.wait_condition)
        ):
            raise InvalidValue("action choice kind/wait condition must be server codes")
        if (
            not isinstance(self.missing_inputs, tuple)
            or len(self.missing_inputs) > 64
            or any(
                not isinstance(value, str) or not _CODE.fullmatch(value)
                for value in self.missing_inputs
            )
            or self.missing_inputs != tuple(sorted(set(self.missing_inputs)))
        ):
            raise InvalidValue("missing inputs must be canonical bounded server codes")


@dataclass(frozen=True, slots=True)
class ManagerAgentActionChoiceOutcome:
    choice_id: str
    handed_over: bool
    result_ref: str | None = None
    case_version: int | None = None

    def __post_init__(self) -> None:
        try:
            UUID(self.choice_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("action choice outcome needs its actual witness ID") from exc
        if type(self.handed_over) is not bool:
            raise InvalidValue("handover result must be explicit")
        if self.handed_over:
            if (
                not isinstance(self.result_ref, str)
                or not self.result_ref.strip()
                or type(self.case_version) is not int
                or self.case_version < 1
            ):
                raise InvalidValue("handover result requires the actual committed receipt")
        elif self.result_ref is not None or self.case_version is not None:
            raise InvalidValue("continue cannot claim a handover result")
