"""PLAN68 K06 재개 약속 소비의 포트 (D68-18).

tick 의 소비 단계는 due 회차를 claim 하고, 접수자의 현재 권한을 확인한 뒤, 모델 없는
재확인 run 을 만들어 연결한다. 실행과 업무 결과 반영은 run 큐의 recheck consumer 가 맡는다.
PLAN68 반복 책임 회차도 같은 단계를 쓴다. 대상만 업무가 아니라 반복 책임이다.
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


@dataclass(frozen=True, slots=True)
class RecheckTarget:
    """재확인 run 을 만들 근거. 접수자의 현재 권한으로 확인한 값만 담는다."""

    tenant_id: str
    case_id: str
    store_id: str
    owner_actor_id: str
    owner_role: str
    feature_id: str
    business_date: str | None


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


@dataclass(frozen=True, slots=True)
class ResponsibilityRoundTarget:
    """반복 책임 회차 run 을 만들 근거. 접수자의 현재 권한으로 읽은 승인 검토만 담는다."""

    tenant_id: str
    responsibility_id: str
    snapshot_id: str
    store_id: str
    owner_actor_id: str
    owner_role: str
    feature_id: str


class ManagerWakeupTargetPort[TargetT](Protocol):
    def resolve(self, commitment: WakeupCommitment) -> TargetT:
        """접수자의 현재 권한을 확인한다. 권한을 잃었으면 PermissionDenied 를 낸다."""
        ...


class ManagerWakeupRunPort[TargetT](Protocol):
    def create(self, target: TargetT, commitment: WakeupCommitment) -> str:
        """회차마다 같은 멱등 키로 run 을 만들거나 기존 run 을 돌려준다. run_id 를 반환한다."""
        ...


class ManagerRecheckTargetPort(ManagerWakeupTargetPort[RecheckTarget], Protocol):
    """K06 재확인과 K08-A 재판단의 대상 해석기."""


class ManagerRecheckRunPort(ManagerWakeupRunPort[RecheckTarget], Protocol):
    """K06 재확인과 K08-A 재판단의 run 생성기."""


class ManagerRecheckHandoverPort(Protocol):
    def hand_over(self, due: DueWakeup, *, reason_code: str) -> None:
        """claim 을 사람 확인으로 닫는다.

        업무 회차는 같은 transaction 에서 업무를 needs_takeover 로 옮긴다. 반복 책임 회차는
        부모를 쓰지 않으므로 claim 만 닫는다.
        """
        ...
