"""매니저의 동적 Decision 호출 기록 포트 (PLAN71 R2, DEC-16).

호출 전에 질문, 근거, 후보, ID, 누적 범위를 먼저 기록하고, 응답을 받으면 같은 행에 결과를 저장한다.
따라서 응답을 저장한 뒤 재개한 run은 결과를 다시 쓰고, 응답 전에 멈춘 run은 같은 호출 ID로 한정된
횟수만 다시 시도한다. 질문 문구나 호출 ID를 바꿔도 run과 목표의 호출 상한은 초기화되지 않는다.
상한이 문구가 아니라 run과 목표에 걸리기 때문이다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_decision_request import DecisionOutcome, DecisionRequestSpec
    from src.domain.interfaces.ports.sense import RunContext

#: run 하나가 부를 수 있는 동적 Decision 호출 수. 이 저장소가 정한 값이며 DB 제약이 같은 값을 쓴다.
MAX_CALLS_PER_RUN = 5
#: 목표 하나가 한국 날짜 하루에 부를 수 있는 동적 Decision 호출 수. 같은 숫자가 DB 트리거에 있다.
MAX_CALLS_PER_GOAL_DAY = 20
#: 매장 하나가 한국 날짜 하루에 부를 수 있는 동적 Decision 호출 수. 목표가 없는 호출의
#: 마지막 방어선이며 같은 숫자가 DB 트리거에 있다.
MAX_CALLS_PER_STORE_DAY = 60
#: 응답을 받지 못한 호출을 같은 호출 ID로 다시 시도하는 최대 횟수(처음 시도 포함).
MAX_ATTEMPTS = 2


class DecisionCallStatus(StrEnum):
    REQUESTED = "requested"
    ANSWERED = "answered"
    UNAVAILABLE = "unavailable"


class DecisionCallRefusal(StrEnum):
    RUN_LIMIT = "run_limit"
    GOAL_DAY_LIMIT = "goal_day_limit"
    STORE_DAY_LIMIT = "store_day_limit"
    ATTEMPTS_EXHAUSTED = "attempts_exhausted"


@dataclass(frozen=True, slots=True)
class StoredDecisionCall:
    call_id: str
    digest: str
    status: DecisionCallStatus
    attempts: int
    outcome: DecisionOutcome | None = None
    reason: str | None = None
    shown: bool = True
    """저장된 결과를 매니저에게 보여 줬는가. 그림자 모드의 기록은 보여 주지 않는다."""


@dataclass(frozen=True, slots=True)
class BeganCall:
    """호출을 시작한 결과. `refusal`이 있으면 아무것도 쓰지 않았다."""

    call: StoredDecisionCall | None
    refusal: DecisionCallRefusal | None = None
    existing: bool = False
    """이 호출 ID의 기록이 이미 있었는가(재전송 또는 재개)."""
    repeat_of: StoredDecisionCall | None = None
    """같은 run에서 같은 요청이 이미 쓸 수 없다고 끝난 기록. 있으면 다시 부르지 않는다."""


class ManagerDecisionCallPort(Protocol):
    def begin(
        self,
        context: RunContext,
        spec: DecisionRequestSpec,
        call_id: str,
        *,
        shown: bool,
    ) -> BeganCall:
        """호출 전에 요청을 기록하고 상한을 확인한다. 같은 호출 ID의 재전송은 기록을 돌려준다."""
        ...

    def complete(
        self, context: RunContext, call_id: str, outcome: DecisionOutcome
    ) -> StoredDecisionCall:
        """응답을 받았다. 결과를 같은 행에 저장한다."""
        ...

    def fail(self, context: RunContext, call_id: str, reason: str) -> StoredDecisionCall:
        """응답을 받지 못했다. 사유 코드만 저장한다."""
        ...
