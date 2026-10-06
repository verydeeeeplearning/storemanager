"""PLAN68 K06: /tick 의 재개 약속 소비 단계 (D68-18).

이 단계는 claim 과 run 생성까지만 한다. 모델을 부르지 않으며, 재확인 실행과 업무 결과 반영은
같은 tick 의 run_tick 이 구동하는 recheck consumer 가 맡는다. 순서는 §4.2 와 같다. 먼저 회차를
claim 하고, 다음으로 접수자의 현재 권한을 확인한 뒤 같은 멱등 키로 run 을 만들고, 마지막으로
run 을 claim 에 연결한다. run 생성 뒤 연결 전에 죽으면 lease 만료 뒤 재claim 이 같은 run 을
회수한다. 반복 책임 회차도 같은 순서를 따르며, 대상 해석기와 run 생성기만 다르다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from src.domain.entities.wakeup_claim import MAX_CLAIM_LEASE_SECONDS, WakeupClaimStatus
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_wakeups import (
    DueWakeup,
    ManagerRecheckHandoverPort,
    ManagerWakeupClaimsPort,
    ManagerWakeupRunPort,
    ManagerWakeupTargetPort,
)

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ManagerWakeupPassReport:
    outcomes: tuple[tuple[str, str], ...]
    errors: tuple[tuple[str, str], ...]


class ConsumeManagerWakeups[TargetT]:
    def __init__(
        self,
        *,
        claims: ManagerWakeupClaimsPort,
        targets: ManagerWakeupTargetPort[TargetT],
        runs: ManagerWakeupRunPort[TargetT],
        handover: ManagerRecheckHandoverPort,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int,
    ) -> None:
        if not isinstance(owner, str) or not owner.strip() or len(owner) > 200:
            raise InvalidValue("wakeup worker owner must be explicit bounded text")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("wakeup pass limit must be between 1 and 100")
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= MAX_CLAIM_LEASE_SECONDS:
            raise InvalidValue("wakeup lease must be bounded")
        if type(max_attempts) is not int or max_attempts < 1:
            raise InvalidValue("wakeup attempts must be a positive integer")
        self._claims, self._targets, self._runs, self._handover = claims, targets, runs, handover
        self._owner, self._lease = owner, lease_seconds
        self._limit, self._attempts = limit, max_attempts

    def run(self, tenant_id: str) -> ManagerWakeupPassReport:
        outcomes: list[tuple[str, str]] = []
        errors: list[tuple[str, str]] = []
        for due in self._claims.claim_due(
            tenant_id,
            owner=self._owner,
            lease_seconds=self._lease,
            limit=self._limit,
            max_attempts=self._attempts,
        ):
            commitment_id = due.commitment.commitment_id
            try:
                outcomes.append((commitment_id, self._step(due)))
            except Exception as exc:  # noqa: BLE001 - one occurrence must not stop the pass
                _log.warning("manager wakeup step failed (%s)", type(exc).__name__)
                errors.append((commitment_id, type(exc).__name__))
        return ManagerWakeupPassReport(tuple(outcomes), tuple(errors))

    def _step(self, due: DueWakeup) -> str:
        if due.claim.status is WakeupClaimStatus.ATTENTION:
            reason = due.claim.error_code or "attempt_limit"
            self._handover.hand_over(due, reason_code=reason)
            return reason
        try:
            target = self._targets.resolve(due.commitment)
        except PermissionDenied:
            # 🔒 권한을 잃은 접수자를 대신해 원천을 읽지 않는다. 사람에게 넘긴다.
            self._handover.hand_over(due, reason_code="owner_access_lost")
            return "owner_access_lost"
        try:
            run_id = self._runs.create(target, due.commitment)
        except Exception:
            self._claims.release(due, owner=self._owner, error_code="run_unavailable")
            raise
        self._claims.link(due, owner=self._owner, run_id=run_id)
        return "linked"
