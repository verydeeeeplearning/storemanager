"""PLAN68 K06 재개 약속 소비의 포트 (D68-18).

tick 의 소비 단계는 due 회차를 claim 하고, 접수자의 현재 권한을 확인한 뒤, 모델 없는
재확인 run 을 만들어 연결한다. 실행과 업무 결과 반영은 run 큐의 recheck consumer 가 맡는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.wakeup_claim import WakeupClaim
    from src.domain.entities.wakeup_commitment import WakeupCommitment


@dataclass(frozen=True, slots=True)
class DueWakeup:
    """claim 된 회차와 CAS 버전. 시도를 다 쓴 회차는 claim 이 attention 이다."""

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
    ) -> list[DueWakeup]: ...

    def link(self, due: DueWakeup, *, owner: str, run_id: str) -> None:
        """run 을 claim 에 연결한다. 이후 실행은 run 큐가 소유한다."""
        ...

    def release(self, due: DueWakeup, *, owner: str, error_code: str) -> None:
        """run 을 만들지 못한 claim 을 다음 tick 에 다시 due 로 돌린다."""
        ...


class ManagerRecheckTargetPort(Protocol):
    def resolve(self, commitment: WakeupCommitment) -> RecheckTarget:
        """접수자의 현재 권한을 확인한다. 권한을 잃었으면 PermissionDenied 를 낸다."""
        ...


class ManagerRecheckRunPort(Protocol):
    def create(self, target: RecheckTarget, commitment: WakeupCommitment) -> str:
        """회차마다 같은 멱등 키로 run 을 만들거나 기존 run 을 돌려준다. run_id 를 반환한다."""
        ...


class ManagerRecheckHandoverPort(Protocol):
    def hand_over(self, due: DueWakeup, *, reason_code: str) -> None:
        """claim 을 사람 확인으로 닫고, 같은 transaction 에서 업무를 needs_takeover 로 옮긴다."""
        ...
