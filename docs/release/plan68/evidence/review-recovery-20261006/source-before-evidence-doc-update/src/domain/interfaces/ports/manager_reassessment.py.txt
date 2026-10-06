"""PLAN68 K08-A 새 사실 재판단 run 의 포트.

재판단 run 은 K06 재확인이 원천 변화를 확인하고 예약한 원장 약속 1개를 처리한다. 먼저 현재
업무와 판단 근거를 읽고, 다음으로 모델이 run 의 읽기·계산 도구를 실제로 호출해 다음 행동을
고른다. 마지막으로 결과를 새 결정 version 으로 저장하고 head 를 CAS 로 선택하거나, 사람에게
넘기거나, 판단 중 사실이 바뀌었으면 재판단을 다시 예약한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Literal, Protocol, get_args

from src.domain.errors import DomainError, InvalidValue

if TYPE_CHECKING:
    from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
    from src.domain.entities.manager_reassessment import ActionSignature, ManagerReassessmentInput
    from src.domain.interfaces.ports.sense import RunContext

ToolCallStatus = Literal["executed", "denied", "failed", "rejected"]
_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
# The 0154 result row keeps at most this many calls.
MAX_RECORDED_TOOL_CALLS = 32


class ReassessmentOutcome(StrEnum):
    SELECTED = "selected"
    ESCALATED = "escalated"
    RESERVED_AGAIN = "reserved_again"
    CLOSED = "closed"
    REPLAYED = "replayed"


@dataclass(frozen=True, slots=True)
class ReassessmentToolCall:
    """재판단 run 안에서 모델이 요청한 도구 호출 1건의 기록. 결과 본문은 참조로만 남긴다."""

    tool_name: str
    status: ToolCallStatus
    result_ref: str | None

    def __post_init__(self) -> None:
        if not _CODE.fullmatch(self.tool_name or ""):
            raise InvalidValue("recorded tool name must be bounded")
        if self.status not in get_args(ToolCallStatus):
            raise InvalidValue("recorded tool status is unavailable")
        if (self.status == "executed") != (self.result_ref is not None):
            raise InvalidValue("only an executed tool call has a result reference")

    @classmethod
    def rejected(cls, name: str) -> ReassessmentToolCall:
        """카탈로그 밖 이름은 모델이 만든 값이므로 형식이 맞을 때만 그대로 남긴다."""
        return cls(name if _CODE.fullmatch(name) else "unknown", "rejected", None)


@dataclass(frozen=True, slots=True)
class ReassessmentJudgement:
    candidate: ManagerNextActionCandidate
    tool_calls: tuple[ReassessmentToolCall, ...]


@dataclass(frozen=True, slots=True)
class ReassessmentMaterial:
    """재판단에 필요한 현재 사실. `previous` 는 같은 업무의 이전 재판단 행동이며 오래된 순서다."""

    input: ManagerReassessmentInput
    previous: tuple[ActionSignature, ...]
    head_decision_id: str
    head_version: int


class ReassessmentStopped(DomainError):
    """판단을 끝내지 못했다. 사유 코드와 그때까지의 도구 호출 기록을 함께 전달한다."""

    def __init__(self, reason_code: str, tool_calls: tuple[ReassessmentToolCall, ...]) -> None:
        if not _CODE.fullmatch(reason_code or ""):
            raise InvalidValue("reassessment stop reason must be a bounded code")
        super().__init__(reason_code)
        self.reason_code = reason_code
        self.tool_calls = tool_calls


class ManagerReassessmentSourcePort(Protocol):
    def recorded(self, context: RunContext) -> ReassessmentOutcome | None:
        """이 run 의 결과가 이미 기록되었으면 그 결과를 돌려준다."""
        ...

    def load(self, context: RunContext) -> ReassessmentMaterial:
        """현재 업무, 판단 근거, head, 이전 재판단을 읽는다. 접수자 권한을 잃었으면
        PermissionDenied 를, 다른 회차가 약속을 먼저 닫았으면 ManagerContractConflict 를 낸다.
        이전 재판단에는 선택된 결과와 재예약된 결과가 모두 들어간다. 따라서 판단 중 사실이 계속
        바뀌어도 반복·상한 규칙이 적용된다."""
        ...

    def validate_input(self, context: RunContext, value: ManagerReassessmentInput) -> datetime:
        """현재 접수자, 실행, 회차와 정책을 확인한 뒤 원천 DB 시각을 돌려준다.
        모델 호출마다 확인하며, 사실이나 head 변경의 처리는 결과 저장 CAS가 맡는다."""
        ...


class ManagerReassessmentJudgePort(Protocol):
    def judge(self, context: RunContext, value: ManagerReassessmentInput) -> ReassessmentJudgement:
        """모델이 run 의 도구를 실제로 호출해 다음 행동 후보를 고른다. 예산 소진이나 후보 거절은
        ReassessmentStopped 로 알린다."""
        ...


class ManagerReassessmentResultsPort(Protocol):
    def publish(
        self, context: RunContext, material: ReassessmentMaterial, judgement: ReassessmentJudgement
    ) -> None:
        """새 결정 version 을 저장하고 head 를 CAS 로 선택한다. 판단 중 사실이나 head 가 바뀌었으면
        ManagerContractConflict 를 낸다."""
        ...

    def hand_over(
        self,
        context: RunContext,
        material: ReassessmentMaterial | None,
        *,
        reason_code: str,
        tool_calls: tuple[ReassessmentToolCall, ...],
        candidate: ManagerNextActionCandidate | None = None,
    ) -> ReassessmentOutcome:
        """판단하지 않거나 판단을 받아들이지 않고 업무를 사람에게 넘긴다. 업무가 monitoring 을
        떠났거나 약속이 이미 닫혔으면 넘기지 않고 CLOSED 를 기록한다. 기록한 결과를 돌려준다."""
        ...

    def reserve_again(
        self, context: RunContext, material: ReassessmentMaterial, judgement: ReassessmentJudgement
    ) -> ReassessmentOutcome:
        """판단 중 바뀐 사실로 재판단을 다시 예약한다. 업무가 monitoring 을 떠났으면 닫는다."""
        ...
