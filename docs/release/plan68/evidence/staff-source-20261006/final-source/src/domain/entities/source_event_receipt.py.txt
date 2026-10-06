"""PLAN68 K07 원천 수신 영수증: 원천 행과 같은 commit 에 남는 inbox 행 하나.

점주가 메뉴 원가나 판매량을 저장하면 finance 저장 함수가 같은 트랜잭션에 영수증 1행을 남긴다.
따라서 저장 직후 프로세스가 종료되어도 영수증은 pending 으로 남고 다음 tick 이 처리한다.
처리 worker 는 lease 로 하나만 영수증을 맡는다. 대상 회차가 진행 중이라 미룬 경우에는 시도
횟수를 쓰지 않으며, 같은 영수증에서 반복해서 실패하면 격리해 다른 영수증 처리를 막지 않는다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import StrEnum
from hashlib import sha256

from src.domain.entities.wakeup_commitment import _aware, _code, _required, _uuid
from src.domain.errors import IllegalTransition, InvalidValue

MAX_RECEIPT_LEASE_SECONDS = 300
DEFAULT_MAX_RECEIPT_ATTEMPTS = 3

MENU_COSTS_SOURCE = "finance.menu_costs"
SALES_SOURCE = "finance.sales"
SCHEDULE_VACANCY_SOURCE = "schedule.vacancy_replies"
SUPPORTED_RECEIPT_SOURCES = frozenset({MENU_COSTS_SOURCE, SALES_SOURCE, SCHEDULE_VACANCY_SOURCE})
"""인간 finance 입력과 직원 본인 공석 회신이다. 미지원 공급자 원천은 발행하지 않는다."""

_SOURCE = re.compile(r"^[a-z][a-z0-9_]{0,63}\.[a-z][a-z0-9_]{0,63}$")
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


class SourceReceiptStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    QUARANTINED = "quarantined"


_CLOSED = frozenset({SourceReceiptStatus.DONE, SourceReceiptStatus.QUARANTINED})


def is_supported_receipt_source(source: str) -> bool:
    return source in SUPPORTED_RECEIPT_SOURCES


def source_payload_hash(payload: Mapping[str, object]) -> str:
    """원천 행의 판정 필드를 정규화한 sha256. 저장 시점과 처리 시점이 같은 함수를 쓴다."""

    if not isinstance(payload, Mapping) or not payload:
        raise InvalidValue("source payload must be a non-empty mapping")
    canonical = json.dumps(
        dict(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return sha256(canonical).hexdigest()


@dataclass(frozen=True, slots=True)
class SourceEventReceipt:
    tenant_id: str
    receipt_id: str
    store_id: str
    source: str
    source_row_id: str
    business_date: date
    actor_ref: str
    payload_hash: str
    status: SourceReceiptStatus
    claim_generation: int
    attempts: int
    lease_owner: str | None
    lease_until: datetime | None
    available_at: datetime
    outcome: str | None
    error_code: str | None
    created_at: datetime

    def __post_init__(self) -> None:
        for value, label in (
            (self.tenant_id, "tenant_id"),
            (self.receipt_id, "receipt_id"),
            (self.store_id, "store_id"),
            (self.source_row_id, "source_row_id"),
        ):
            _uuid(value, label)
        if not _SOURCE.fullmatch(self.source or ""):
            raise InvalidValue("source must be a '<area>.<table>' code")
        if type(self.business_date) is not date:
            raise InvalidValue("business_date must be a date")
        _required(self.actor_ref, "actor_ref")
        if not _SHA256_HEX.fullmatch(self.payload_hash or ""):
            raise InvalidValue("payload_hash must be a lowercase sha256")
        if not isinstance(self.status, SourceReceiptStatus):
            raise InvalidValue("status must be a SourceReceiptStatus")
        for count, label in (
            (self.claim_generation, "claim_generation"),
            (self.attempts, "attempts"),
        ):
            if type(count) is not int or count < 0:
                raise InvalidValue(f"{label} must be a non-negative integer")
        leased = self.status is SourceReceiptStatus.PROCESSING
        if leased != (self.lease_owner is not None) or leased != (self.lease_until is not None):
            raise InvalidValue("only a processing receipt holds a lease")
        if leased and self.claim_generation < 1:
            raise InvalidValue("a processing receipt has been claimed")
        if self.lease_until is not None:
            _aware(self.lease_until, "lease_until")
        _aware(self.available_at, "available_at")
        _aware(self.created_at, "created_at")
        if (self.status is SourceReceiptStatus.DONE) != (self.outcome is not None):
            raise InvalidValue("only a done receipt records its outcome")
        if self.outcome is not None:
            _code(self.outcome, "outcome")
        if self.error_code is not None:
            _code(self.error_code, "error_code")
        if self.status is SourceReceiptStatus.QUARANTINED and self.error_code is None:
            raise InvalidValue("a quarantined receipt names its reason")


def new_source_receipt(
    *,
    tenant_id: str,
    receipt_id: str,
    store_id: str,
    source: str,
    source_row_id: str,
    business_date: date,
    actor_ref: str,
    payload: Mapping[str, object],
    created_at: datetime,
) -> SourceEventReceipt:
    if not is_supported_receipt_source(source):
        raise InvalidValue("this source does not publish manager receipts")
    return SourceEventReceipt(
        tenant_id=tenant_id,
        receipt_id=receipt_id,
        store_id=store_id,
        source=source,
        source_row_id=source_row_id,
        business_date=business_date,
        actor_ref=actor_ref,
        payload_hash=source_payload_hash(payload),
        status=SourceReceiptStatus.PENDING,
        claim_generation=0,
        attempts=0,
        lease_owner=None,
        lease_until=None,
        available_at=created_at,
        outcome=None,
        error_code=None,
        created_at=created_at,
    )


def claim_receipt(
    receipt: SourceEventReceipt,
    *,
    owner: str,
    now: datetime,
    lease_seconds: int,
    max_attempts: int = DEFAULT_MAX_RECEIPT_ATTEMPTS,
) -> SourceEventReceipt:
    """처리할 영수증을 맡는다. 시도를 다 쓴 영수증은 새 lease 대신 격리한다."""

    _required(owner, "owner")
    _aware(now, "now")
    if type(lease_seconds) is not int or not 1 <= lease_seconds <= MAX_RECEIPT_LEASE_SECONDS:
        raise InvalidValue(f"lease_seconds must be between 1 and {MAX_RECEIPT_LEASE_SECONDS}")
    if type(max_attempts) is not int or max_attempts < 1:
        raise InvalidValue("max_attempts must be a positive integer")
    if receipt.status in _CLOSED:
        raise IllegalTransition("a closed source receipt cannot be claimed")
    if receipt.status is SourceReceiptStatus.PROCESSING:
        assert receipt.lease_until is not None
        if now < receipt.lease_until:
            raise IllegalTransition("source receipt is already leased")
    elif now < receipt.available_at:
        raise IllegalTransition("source receipt is waiting for its retry time")
    if receipt.attempts >= max_attempts:
        return quarantine_receipt(receipt, error_code="attempt_limit")
    return replace(
        receipt,
        status=SourceReceiptStatus.PROCESSING,
        claim_generation=receipt.claim_generation + 1,
        attempts=receipt.attempts + 1,
        lease_owner=owner,
        lease_until=now + timedelta(seconds=lease_seconds),
    )


def _require_live(receipt: SourceEventReceipt, owner: str, generation: int, now: datetime) -> None:
    _aware(now, "now")
    if (
        receipt.status is not SourceReceiptStatus.PROCESSING
        or receipt.lease_owner != owner
        or receipt.claim_generation != generation
        or receipt.lease_until is None
        or now >= receipt.lease_until
    ):
        raise IllegalTransition("source receipt is not held by this owner and generation")


def complete_receipt(
    receipt: SourceEventReceipt, *, owner: str, generation: int, now: datetime, outcome: str
) -> SourceEventReceipt:
    _require_live(receipt, owner, generation, now)
    _code(outcome, "outcome")
    return replace(
        receipt,
        status=SourceReceiptStatus.DONE,
        lease_owner=None,
        lease_until=None,
        outcome=outcome,
        error_code=None,
    )


def defer_receipt(
    receipt: SourceEventReceipt,
    *,
    owner: str,
    generation: int,
    now: datetime,
    retry_after: timedelta,
    reason_code: str,
) -> SourceEventReceipt:
    """대상 회차가 진행 중이면 나중에 다시 처리한다. 미룬 처리는 시도 횟수를 쓰지 않는다.

    🔒 진행 중인 회차는 새 자료 이전의 값을 읽었을 수 있다. 따라서 그 회차를 앞당기지 않고,
       회차가 끝난 뒤의 약속을 앞당긴다.
    """

    _require_live(receipt, owner, generation, now)
    _code(reason_code, "reason_code")
    if not isinstance(retry_after, timedelta) or retry_after <= timedelta(0):
        raise InvalidValue("a deferral needs a positive wait")
    return replace(
        receipt,
        status=SourceReceiptStatus.PENDING,
        attempts=receipt.attempts - 1,
        lease_owner=None,
        lease_until=None,
        available_at=now + retry_after,
        error_code=reason_code,
    )


def quarantine_receipt(receipt: SourceEventReceipt, *, error_code: str) -> SourceEventReceipt:
    """형식이 잘못되었거나 원천과 맞지 않는 영수증을 격리한다. 다른 영수증은 계속 처리된다."""

    _code(error_code, "error_code")
    if receipt.status in _CLOSED:
        raise IllegalTransition("a closed source receipt cannot be quarantined")
    return replace(
        receipt,
        status=SourceReceiptStatus.QUARANTINED,
        lease_owner=None,
        lease_until=None,
        error_code=error_code,
    )
