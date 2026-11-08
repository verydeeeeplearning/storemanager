"""알림 발송 유스케이스.

`emit_signal` 툴이 게이트를 통과한 뒤 이 유스케이스를 부른다. 하는 일은 둘이다 —
채널로 보내고, **보낸 결과를 원장에 남긴다.**

두 번째가 핵심이다. 처분(pass)만 원장에 있고 발송 결과가 없으면, 발송이 실패했을 때
"보냈다고 원장에 썼는데 실제로는 안 갔다"는 조용한 실패가 된다. 그래서 성공이든
실패든 배송 레코드를 append한다. 원장은 append-only이므로 이 레코드가 pass 뒤에
붙으면 케이스의 실효 상태가 갱신된다.
"""

from __future__ import annotations

from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.interfaces.clock import ClockPort
from src.domain.agents.interfaces.ledger import LedgerPort
from src.domain.agents.interfaces.notifier import NotifierPort
from src.domain.agents.value_objects.enums import DeliveryStatus
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.errors import InvalidValue
from src.domain.value_objects.delivery_stage import DeliveryStage, resolve_delivery_stage
from src.domain.value_objects.driver_data import DeliveryResult


class EmitSignalUseCase:
    """검토를 통과한 신호를 채널로 보내고 배송 결과를 원장에 남긴다."""

    def __init__(
        self,
        *,
        notifier: NotifierPort,
        ledger: LedgerPort,
        clock: ClockPort,
        channel: str = "console",
    ) -> None:
        self._notifier = notifier
        self._ledger = ledger
        self._clock = clock
        self._channel = channel

    def execute(
        self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate
    ) -> DeliveryRecord:
        """발송을 시도하고 그 결과를 배송 레코드로 남긴 뒤 돌려준다."""
        try:
            result = self._notifier.send(store_id, case_id, candidate)
        except Exception as exc:  # noqa: BLE001
            # 발송 실패는 종류를 가리지 않고 전부 원장에 남긴다. 어떤 예외든 조용히
            # 지나가면 "안 갔는데 원장은 pass"가 된다 — 이 시스템이 가장 피하는 상태다.
            return self._record(
                store_id,
                case_id,
                DeliveryStatus.FAILED,
                detail=type(exc).__name__,
            )
        if not isinstance(result, DeliveryResult):
            return self._record(store_id, case_id, DeliveryStatus.UNKNOWN, detail="missing_receipt")
        stage = None
        status = DeliveryStatus.UNKNOWN
        detail = None
        if result.status in {"failed", "rejected_channel"}:
            status, detail = DeliveryStatus.FAILED, "dispatch_failed"
        elif result.status == "skipped_opt_out":
            status, detail = DeliveryStatus.SUPPRESSED, "recipient_opt_out"
        elif result.status == "skipped_frequency":
            status = DeliveryStatus.SUPPRESSED
            detail = (
                result.detail
                if result.detail
                in {
                    "cooldown",
                    "repeat_limit",
                    "pending_outcome",
                    "legacy_outcome",
                }
                else "frequency_policy"
            )
        elif result.receipt_ref and result.status == "queued":
            status, stage = DeliveryStatus.QUEUED, DeliveryStage.PREPARED
        elif result.status == "delivered" and result.receipt_ref and result.evidence is not None:
            try:
                evidence = result.evidence
                if any(
                    at is not None and at > self._clock.now()
                    for at in (
                        evidence.published_at,
                        evidence.accepted_at,
                        evidence.reached_at,
                        evidence.read_at,
                        evidence.unknown_since,
                    )
                ):
                    raise InvalidValue("delivery evidence cannot be in the future")
                if (
                    result.channel in {"app", "web", "magiclink"}
                    and evidence.accepted_at is not None
                ) or (
                    result.channel not in {"app", "web", "magiclink"}
                    and evidence.published_at is not None
                ):
                    raise InvalidValue("delivery evidence differs from its channel")
                stage = resolve_delivery_stage(result.evidence)
            except InvalidValue:
                detail = "invalid_delivery_evidence"
            else:
                status = {
                    DeliveryStage.PREPARED: DeliveryStatus.QUEUED,
                    DeliveryStage.APP_PUBLISHED: DeliveryStatus.APP_PUBLISHED,
                    DeliveryStage.PROVIDER_ACCEPTED: DeliveryStatus.PROVIDER_ACCEPTED,
                    DeliveryStage.REACHED: DeliveryStatus.DELIVERED,
                    DeliveryStage.READ: DeliveryStatus.DELIVERED,
                    DeliveryStage.UNKNOWN: DeliveryStatus.UNKNOWN,
                }[stage]
        return self._record(
            store_id,
            case_id,
            status,
            detail=detail,
            result=result,
            delivery_stage=stage,
        )

    def _record(
        self,
        store_id: StoreId,
        case_id: CaseId,
        status: DeliveryStatus,
        *,
        detail: str | None = None,
        result: DeliveryResult | None = None,
        delivery_stage: DeliveryStage | None = None,
    ) -> DeliveryRecord:
        record = DeliveryRecord(
            store_id=store_id,
            case_id=case_id,
            channel=result.channel if result is not None else self._channel,
            status=status,
            attempted_at=self._clock.now(),
            detail=detail,
            delivery_stage=delivery_stage,
            receipt_ref=result.receipt_ref if result is not None else None,
            retry_at=result.retry_at if result is not None else None,
        )
        self._ledger.record_delivery(record)
        return record
