"""PLAN68 K07: 원천 수신 영수증 하나를 대상 업무마다 `source.fact_changed` 사건 하나로 바꾼다.

사용자 결정(2026-10-05)에 따라 사건은 업무마다 기록한다. 사건의 correlation 은 그 업무를 만든
접수 지시(`intent_draft:{id}`)이므로, 새 자료가 도착하면 그 업무의 판단·확정 basis 가 달라진다.
반복 책임 회차의 자식 업무는 같은 검토의 지시를 함께 쓰므로, 사건의 correlation 을 자식 업무
자신(`case:{id}`)으로 둔다(PLAN68 회차 D4).
원천 행은 append-only 이므로 aggregate 는 행 하나이고 version 은 항상 1이다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID, uuid5

from src.domain.entities.manager_case import AWAITS_SOURCE_DATA
from src.domain.entities.manager_events import (
    ManagerEvent,
    ManagerEventType,
    manager_source_event_id,
)
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.source_event_receipt import SourceEventReceipt
from src.domain.entities.wakeup_commitment import _uuid
from src.domain.errors import CrossTenantAccess, InvalidValue
from src.domain.value_objects.manager import CaseLifecycle, CaseOwnerKind

SOURCE_EVENT_COMMITMENT_PREFIX = "source-event:"


@dataclass(frozen=True, slots=True)
class SourceEventTarget:
    """원천별로 결속한 F05 업무 또는 정확한 회신을 요청한 F03 업무의 메타데이터."""

    case_id: str
    intent_id: str
    store_id: str
    business_date: date
    lifecycle: CaseLifecycle
    owner_kind: CaseOwnerKind
    case_version: int
    active_commitment_id: str | None
    #: PLAN68 rounds D4: a recurring review's round child, whose events correlate to itself.
    round_child: bool = False

    def __post_init__(self) -> None:
        for value, label in (
            (self.case_id, "case_id"),
            (self.intent_id, "intent_id"),
            (self.store_id, "store_id"),
        ):
            _uuid(value, label)
        if type(self.business_date) is not date:
            raise InvalidValue("target business_date must be a date")
        if not isinstance(self.lifecycle, CaseLifecycle):
            raise InvalidValue("target lifecycle must be a CaseLifecycle")
        if not isinstance(self.owner_kind, CaseOwnerKind):
            raise InvalidValue("target owner_kind must be a CaseOwnerKind")
        if type(self.case_version) is not int or self.case_version < 1:
            raise InvalidValue("target case_version must be a positive integer")
        if self.active_commitment_id is not None:
            _uuid(self.active_commitment_id, "active_commitment_id")
        if type(self.round_child) is not bool:
            raise InvalidValue("target round_child must be a boolean")


class SourceDataMove(StrEnum):
    ADVANCE = "advance"
    AWAIT_DATA = "await_data"
    RECORD_ONLY = "record_only"


def source_data_move(target: SourceEventTarget) -> SourceDataMove:
    """새 자료가 업무 상태에 주는 영향. 사건은 어느 경우에도 기록한다.

    monitoring 업무는 다음 재확인을 앞당긴다. agent 가 맡은 detected, assessing, planned 업무는
    자료 대기 monitoring 으로 전환한다(사용자 결정 2026-10-05). 그 밖의 업무는 사람이 맡았거나
    승인·실행 중이므로 상태를 바꾸지 않는다.
    """

    if target.lifecycle is CaseLifecycle.MONITORING:
        return SourceDataMove.ADVANCE
    if target.lifecycle in AWAITS_SOURCE_DATA and target.owner_kind is CaseOwnerKind.AGENT:
        return SourceDataMove.AWAIT_DATA
    return SourceDataMove.RECORD_ONLY


def source_event_commitment_ref(receipt_id: str, case_id: str) -> str:
    """앞당긴 재개 약속의 출처. 같은 영수증을 다시 처리해도 같은 약속으로 수렴한다."""

    _uuid(receipt_id, "receipt_id")
    _uuid(case_id, "case_id")
    return f"{SOURCE_EVENT_COMMITMENT_PREFIX}{receipt_id}:{case_id}"


def is_source_event_commitment(source_ref: str) -> bool:
    return source_ref.startswith(SOURCE_EVENT_COMMITMENT_PREFIX)


def source_fact_event(
    receipt: SourceEventReceipt, target: SourceEventTarget, *, observed_at: datetime
) -> ManagerEvent:
    """영수증과 대상 업무로 사건을 만든다. 재전달은 observed_at 외에 모든 필드가 같다."""

    if target.store_id != receipt.store_id:
        raise CrossTenantAccess("source event target is in another store")
    if target.business_date != receipt.business_date:
        raise InvalidValue("source event target is for another business date")
    scope = ManagerWorkScope(receipt.tenant_id, receipt.store_id)
    row = f"{receipt.source}:{receipt.source_row_id}"
    receipt_ref = f"source-receipt:{receipt.receipt_id}"
    subject_ref = f"manager_case:{target.case_id}"
    return ManagerEvent(
        event_id=str(uuid5(UUID(receipt.receipt_id), subject_ref)),
        scope=scope,
        source=receipt.source,
        source_event_id=manager_source_event_id(
            scope=scope,
            source=receipt.source,
            business_date=receipt.business_date,
            source_row_ref=receipt.source_row_id,
            source_version=1,
            event_type=ManagerEventType.SOURCE_FACT_CHANGED,
            subject_ref=subject_ref,
        ),
        event_type=ManagerEventType.SOURCE_FACT_CHANGED,
        schema_version=1,
        aggregate_ref=row,
        aggregate_version=1,
        causation_id=receipt_ref,
        correlation_ref=(
            f"case:{target.case_id}" if target.round_child else f"intent_draft:{target.intent_id}"
        ),
        actor_kind="product_user",
        actor_ref=receipt.actor_ref,
        payload_ref=receipt_ref,
        payload_hash=receipt.payload_hash,
        evidence_refs=(row,),
        occurred_at=receipt.created_at,
        observed_at=observed_at,
    )
