"""PLAN68 K07: /tick 의 원천 사건 inbox 단계.

순서는 다음과 같다. 먼저 영수증을 claim 하고, 원천 행과 대조해 맞지 않으면 격리한다. 다음으로
원천에 결속된 F05 업무 또는 정확한 회신을 요청한 F03 접수 업무를 찾고,
업무마다 `source.fact_changed` 사건을 기록한다.
마지막으로 사용자 결정이 허용하는 업무만 다음 재확인을 앞당기거나 자료 대기 monitoring 으로
전환한다. 모델을 부르지 않으며, 재확인 실행은 같은 tick 의 K06 단계가 맡는다.

모든 쓰기는 재실행해도 같은 결과로 수렴한다. 사건은 source key 로, 업무 이동은 영수증·업무별
약속 출처로 수렴한다. 따라서 처리 도중 프로세스가 종료되면 lease 만료 뒤 같은 영수증을 처음부터
다시 처리한다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from src.domain.entities.source_event_receipt import (
    MAX_RECEIPT_LEASE_SECONDS,
    SourceEventReceipt,
    SourceReceiptStatus,
    is_supported_receipt_source,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.manager_source_events import (
    ROUND_IN_PROGRESS,
    TARGET_CHANGED,
    SourceDataCasePort,
    SourceEventPublisherPort,
    SourceEventTargetsPort,
    SourceReceiptInboxPort,
    TargetRoundState,
)
from src.domain.services.manager_event_mapping import (
    SourceDataMove,
    source_data_move,
    source_fact_event,
)

_log = logging.getLogger(__name__)

SERVICE_PRINCIPAL_MISSING = "service_principal_missing"


@dataclass(frozen=True, slots=True)
class ManagerSourceEventPassReport:
    outcomes: tuple[tuple[str, str], ...]
    errors: tuple[tuple[str, str], ...]


class ConsumeManagerSourceEvents:
    def __init__(
        self,
        *,
        inbox: SourceReceiptInboxPort,
        targets: SourceEventTargetsPort,
        publisher: SourceEventPublisherPort,
        cases: SourceDataCasePort,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int,
        retry_seconds: int,
    ) -> None:
        if not isinstance(owner, str) or not owner.strip() or len(owner) > 200:
            raise InvalidValue("source event worker owner must be explicit bounded text")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("source event pass limit must be between 1 and 100")
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= MAX_RECEIPT_LEASE_SECONDS:
            raise InvalidValue("source event lease must be bounded")
        if type(max_attempts) is not int or max_attempts < 1:
            raise InvalidValue("source event attempts must be a positive integer")
        if type(retry_seconds) is not int or not 1 <= retry_seconds <= 3600:
            raise InvalidValue("source event retry wait must be between 1 and 3600 seconds")
        self._inbox, self._targets = inbox, targets
        self._publisher, self._cases = publisher, cases
        self._owner, self._lease, self._limit = owner, lease_seconds, limit
        self._attempts, self._retry = max_attempts, retry_seconds

    def run(self, tenant_id: str) -> ManagerSourceEventPassReport:
        if not self._publisher.available(tenant_id):
            # 🔒 사건을 기록할 주체가 없으면 영수증을 claim 하지 않는다. 시도 횟수를 쓰지 않고
            #    pending 으로 남겨, 서비스 주체를 준비한 뒤의 tick 이 처리한다.
            _log.warning("manager source events skipped: no platform service principal")
            return ManagerSourceEventPassReport(((tenant_id, SERVICE_PRINCIPAL_MISSING),), ())
        outcomes: list[tuple[str, str]] = []
        errors: list[tuple[str, str]] = []
        for receipt in self._inbox.claim_due(
            tenant_id,
            owner=self._owner,
            lease_seconds=self._lease,
            limit=self._limit,
            max_attempts=self._attempts,
        ):
            try:
                outcomes.append((receipt.receipt_id, self._step(receipt)))
            except Exception as exc:  # noqa: BLE001 - one receipt must not stop the pass
                _log.warning("manager source event step failed (%s)", type(exc).__name__)
                errors.append((receipt.receipt_id, type(exc).__name__))
        return ManagerSourceEventPassReport(tuple(outcomes), tuple(errors))

    def _step(self, receipt: SourceEventReceipt) -> str:
        if receipt.status is SourceReceiptStatus.QUARANTINED:
            return receipt.error_code or "attempt_limit"
        problem = (
            "unsupported_source"
            if not is_supported_receipt_source(receipt.source)
            else self._inbox.source_mismatch(receipt)
        )
        if problem is not None:
            self._inbox.quarantine(receipt, error_code=problem)
            return problem
        routed = self._targets.find(receipt)
        if not routed:
            self._inbox.complete(receipt, owner=self._owner, outcome="no_target")
            return "no_target"
        deferral: str | None = None
        for item in routed:
            target = item.target
            # 🔒 사건은 회차 상태와 무관하게 먼저 기록한다. 새 자료 이전의 판단·확정은 그
            #    업무의 basis 가 달라졌으므로 거절된다(사용자 결정 2026-10-05).
            self._publisher.publish(
                source_fact_event(receipt, target, observed_at=receipt.created_at)
            )
            if item.round_state is TargetRoundState.IN_PROGRESS:
                deferral = deferral or ROUND_IN_PROGRESS
                continue
            if item.round_state is TargetRoundState.ATTENTION:
                continue
            move = source_data_move(target)
            if move is SourceDataMove.RECORD_ONLY:
                continue
            moved = (
                self._cases.advance(receipt, target)
                if move is SourceDataMove.ADVANCE
                else self._cases.await_data(receipt, target)
            )
            # 🔒 이동 직전에 회차가 시작되었거나 업무 상태가 바뀌었으면, 영수증을 미뤄 다음
            #    처리에서 대상을 다시 조회한다. 사건은 같은 key 로 수렴하므로 중복되지 않는다.
            if moved in (ROUND_IN_PROGRESS, TARGET_CHANGED):
                deferral = deferral or moved
        if deferral is not None:
            self._inbox.defer(
                receipt, owner=self._owner, retry_seconds=self._retry, reason_code=deferral
            )
            return deferral
        self._inbox.complete(receipt, owner=self._owner, outcome="applied")
        return "applied"
