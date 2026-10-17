"""P71-F029 전자세금계산서 발행 요청·상태 조회 포트.

공급자(팝빌) 계약 전이므로 실제 어댑터는 없다. 이 포트는 공급자가 정해지면 그 어댑터가 채울 자리와,
테스트 대역이 흉내 낼 계약만 정한다. 계약은 두 동작뿐이다.

- `issue`: 점주 승인으로 확정된 내용을 공급자에 보낸다.
- `get_status`: 공급자가 가진 문서의 상태를 조회한다.

홈택스 수집(스크래핑) 계약은 없다. 수집 방식은 공급자 연결 설명에 밝혀야 하고 제품 검증 전에는
쓰지 않는다. `ports/__init__.py`에서 다시 내보내지 않으며 필요한 곳에서 이 모듈을 직접 import한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from src.domain.value_objects.tax_invoice import TaxInvoiceDraft


class TaxInvoiceProviderError(Exception):
    """공급자 호출 실패.

    `retryable`이 참이면 요청이 공급자에 닿았는지 알 수 없다(시간 초과, 연결 끊김). 거짓이면
    공급자가 요청을 처리하지 않았음이 분명하다(인증 오류, 형식 오류).
    """

    def __init__(self, message: str, *, retryable: bool, code: str | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.code = code


@dataclass(frozen=True)
class TaxInvoiceIssueRequest:
    management_key: str
    draft: TaxInvoiceDraft
    #: 점주가 승인한 내용의 해시. 공급자 어댑터가 보내기 직전에 다시 계산해 대조할 수 있다.
    payload_hash: str


@dataclass(frozen=True)
class TaxInvoiceIssueResult:
    management_key: str
    accepted: bool
    provider_ref: str | None
    reject_code: str | None


class ProviderState(StrEnum):
    """공급자가 보고하는 문서 상태. 접수와 국세청 전송 완료는 다른 상태다."""

    REGISTERED = "registered"
    ISSUED = "issued"
    SENT_TO_NTS = "sent_to_nts"
    NTS_CONFIRMED = "nts_confirmed"
    NTS_REJECTED = "nts_rejected"
    CANCELLED = "cancelled"
    NOT_FOUND = "not_found"


@dataclass(frozen=True)
class TaxInvoiceStatusReport:
    management_key: str
    state: ProviderState
    nts_confirm_number: str | None = None

    @property
    def nts_confirmed(self) -> bool:
        """국세청 승인번호가 있을 때만 확정이다. 상태 문구만으로 확정이라 부르지 않는다."""

        return self.state is ProviderState.NTS_CONFIRMED and bool(self.nts_confirm_number)


class LedgerState(StrEnum):
    REQUESTED = "requested"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    OUTCOME_UNKNOWN = "outcome_unknown"


@dataclass(frozen=True)
class TaxInvoiceLedgerEntry:
    management_key: str
    approval_id: str
    payload_hash: str
    state: LedgerState
    claimed_at: datetime
    provider_ref: str | None = None
    reject_code: str | None = None


class TaxInvoiceProvider(Protocol):
    def issue(self, request: TaxInvoiceIssueRequest) -> TaxInvoiceIssueResult: ...

    def get_status(self, management_key: str) -> TaxInvoiceStatusReport: ...


class TaxInvoiceLedger(Protocol):
    """발행 요청 원장. 같은 관리 키는 한 번만 점유할 수 있다."""

    def claim(self, entry: TaxInvoiceLedgerEntry) -> bool:
        """아직 없으면 기록하고 참을 돌려준다. 이미 있으면 거짓이다(원자적이어야 한다)."""
        ...

    def find(self, management_key: str) -> TaxInvoiceLedgerEntry | None: ...

    def reclaim(self, entry: TaxInvoiceLedgerEntry) -> bool:
        """결과를 모르는(`OUTCOME_UNKNOWN`) 항목을 다시 진행 중(`REQUESTED`)으로 바꾼다.

        현재 상태가 `OUTCOME_UNKNOWN`일 때만 바꾸고 참을 돌려준다(원자적이어야 한다). 두 호출자가
        동시에 재시도해도 한쪽만 공급자를 다시 부른다.
        """
        ...

    def update(self, entry: TaxInvoiceLedgerEntry) -> None: ...
