"""재개 약속 claim의 포트 (PLAN68 D68-18).

due 회차를 claim 하고, 시도를 다 쓴 회차는 attention 으로 돌려준다. native 소비 단계가 이 포트를
쓴다. 옛 K06 재확인 run 생성과 인계 포트는 PLAN70 8.4에서 지웠다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from src.domain.errors import InvalidValue

if TYPE_CHECKING:
    from src.domain.entities.wakeup_claim import WakeupClaim
    from src.domain.entities.wakeup_commitment import WakeupCommitment

MAX_ATTENTION_RECOVERY_ATTEMPTS = 20
MAX_ATTENTION_RECOVERY_BACKOFF_SECONDS = 3600


@dataclass(frozen=True, slots=True)
class AttentionRecoveryPolicy:
    """Closed attention keeps a separate, bounded budget for handing work to a person."""

    max_attempts: int = 3
    retry_seconds: int = 60

    def __post_init__(self) -> None:
        for value, label, maximum in (
            (self.max_attempts, "max_attempts", MAX_ATTENTION_RECOVERY_ATTEMPTS),
            (self.retry_seconds, "retry_seconds", MAX_ATTENTION_RECOVERY_BACKOFF_SECONDS),
        ):
            if type(value) is not int or not 1 <= value <= maximum:
                raise InvalidValue(f"{label} must be an integer between 1 and {maximum}")


@dataclass(frozen=True, slots=True)
class DueWakeup:
    """claim 된 회차와 CAS 버전. 시도를 다 쓴 회차는 claim 이 attention 이다.

    attention 반환 전 회수 admission의 횟수·다음 시각을 내구 저장한다.
    version은 그 metadata CAS 이후 값이며 handover 실패나 재시작도 budget을 되돌리지 않는다.
    """

    commitment: WakeupCommitment
    claim: WakeupClaim
    version: int


class ManagerWakeupClaimsPort(Protocol):
    def claim_due(
        self,
        tenant_id: str,
        *,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int,
    ) -> list[DueWakeup]:
        """Claim due work and persist attention admission before returning it.

        Persistent adapters use post-lock DB time for bounded retry admission.
        Exhausted attention remains active and unresolved, but leaves automatic
        selection so a finite backlog cannot indefinitely block ordinary due work.
        """
        ...

    def link(self, due: DueWakeup, *, owner: str, run_id: str) -> None:
        """run 을 claim 에 연결한다. 이후 실행은 run 큐가 소유한다."""
        ...

    def release(self, due: DueWakeup, *, owner: str, error_code: str) -> None:
        """run 을 만들지 못한 claim 을 다음 tick 에 다시 due 로 돌린다."""
        ...
