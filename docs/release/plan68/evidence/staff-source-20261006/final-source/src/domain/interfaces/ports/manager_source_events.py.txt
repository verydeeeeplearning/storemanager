"""PLAN68 K07 원천 사건 inbox 의 포트.

tick 의 inbox 단계는 인간 finance 입력 또는 직원 회신과 같은 commit 에 남은 영수증을
claim 하고, 원천 행과 대조한 뒤
대상 업무마다 `source.fact_changed` 사건을 기록한다. 다음으로 업무의 다음 재확인을 앞당기거나
'자료 대기 monitoring'으로 전환한다. 재확인 자체는 같은 tick 의 K06 단계가 실행한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_events import ManagerEvent
    from src.domain.entities.source_event_receipt import SourceEventReceipt
    from src.domain.services.manager_event_mapping import SourceEventTarget


ROUND_IN_PROGRESS = "target_round_in_progress"
"""대상 회차가 진행 중이라 영수증을 미룬 사유 코드. 업무 이동 포트도 같은 값을 돌려준다."""

TARGET_CHANGED = "target_changed"
"""조회 뒤 업무 상태가 바뀌어 이동을 하지 않은 사유 코드. 영수증을 미뤄 대상을 다시 조회한다."""


class TargetRoundState(StrEnum):
    """대상 업무의 재확인 회차가 지금 어떤 상태인지."""

    NONE = "none"
    IN_PROGRESS = "in_progress"
    ATTENTION = "attention"


@dataclass(frozen=True, slots=True)
class RoutedSourceTarget:
    target: SourceEventTarget
    round_state: TargetRoundState


class SourceReceiptInboxPort(Protocol):
    def claim_due(
        self,
        tenant_id: str,
        *,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int,
    ) -> list[SourceEventReceipt]:
        """처리할 영수증을 claim 한다. 시도를 다 쓴 영수증은 격리된 상태로 돌려준다."""
        ...

    def source_mismatch(self, receipt: SourceEventReceipt) -> str | None:
        """현재 원천 행과 대조한다. 맞으면 None, 아니면 격리 사유 코드를 돌려준다."""
        ...

    def complete(self, receipt: SourceEventReceipt, *, owner: str, outcome: str) -> None: ...

    def defer(
        self, receipt: SourceEventReceipt, *, owner: str, retry_seconds: int, reason_code: str
    ) -> None: ...

    def quarantine(self, receipt: SourceEventReceipt, *, error_code: str) -> None: ...


class SourceEventTargetsPort(Protocol):
    def find(self, receipt: SourceEventReceipt) -> list[RoutedSourceTarget]:
        """원천별 F05 매장·영업일 또는 F03 정확한 공석·검토된 수신자 업무를 찾는다."""
        ...


class SourceEventPublisherPort(Protocol):
    def available(self, tenant_id: str) -> bool:
        """사건을 기록할 서비스 주체가 이 tenant 에 있는지 확인한다."""
        ...

    def publish(self, event: ManagerEvent) -> None:
        """서비스 주체로 사건을 기록한다. 같은 source key 의 재전달은 원본 1개로 수렴한다."""
        ...


class SourceDataCasePort(Protocol):
    def advance(self, receipt: SourceEventReceipt, target: SourceEventTarget) -> str:
        """monitoring 업무의 다음 재확인을 앞당긴다. 같은 영수증의 재처리는 같은 약속을 쓴다.

        이동 직전에 회차가 시작되었으면 `ROUND_IN_PROGRESS` 를, 업무 상태가 바뀌었으면
        `TARGET_CHANGED` 를 돌려주고 아무것도 바꾸지 않는다.
        """
        ...

    def await_data(self, receipt: SourceEventReceipt, target: SourceEventTarget) -> str:
        """agent 업무를 자료 대기 monitoring 으로 전환하고 첫 재개 약속을 추가한다.

        조회 뒤 업무 상태가 바뀌었으면 `TARGET_CHANGED` 를 돌려주고 아무것도 바꾸지 않는다.
        """
        ...
