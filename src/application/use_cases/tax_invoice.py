"""P71-F029 유스케이스: 전자세금계산서 발행 요청.

발행은 외부 효과다. 이 유스케이스는 다음 규칙을 코드로 강제한다.

1. 점주 승인이 없거나, 점주가 아니거나, 유효 기간 밖이거나, 승인 뒤에 내용이 바뀌었으면 공급자를
   부르지 않는다.
2. 같은 승인은 한 번만 보낸다. 관리 키가 승인과 내용에서만 나오고, 원장이 같은 키의 점유를 한 번만
   허락한다. 두 번째 호출자는 저장된 결과를 받거나(`deduplicated`) 진행 중 오류를 받는다.
3. 공급자 응답이 유실되면 결과를 알 수 없음으로 기록한다. 다음 시도는 새로 발행하기 전에 상태를
   조회하고, 공급자에 문서가 있으면 다시 발행하지 않는다.
4. 접수(`accepted`)와 국세청 전송 완료는 다르다. 후자는 승인번호가 있을 때만 확정이다.

공급자 어댑터와 원장 구현은 이 유스케이스 밖이다. 홈택스 수집은 하지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from src.domain.errors import DomainError, IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports.tax_invoice import (
    LedgerState,
    ProviderState,
    TaxInvoiceIssueRequest,
    TaxInvoiceIssueResult,
    TaxInvoiceLedger,
    TaxInvoiceLedgerEntry,
    TaxInvoiceProvider,
    TaxInvoiceProviderError,
    TaxInvoiceStatusReport,
)
from src.domain.value_objects.tax_invoice import (
    TaxInvoiceDraft,
    draft_payload_hash,
    management_key_for,
)

#: 발행을 승인할 수 있는 역할. 에이전트와 직원은 승인할 수 없다.
APPROVER_ROLE = "owner"


class ApprovalRequired(PermissionDenied):
    """점주의 유효한 승인이 없다. 호출자는 이 오류를 403으로 번역한다."""


class IssueInFlight(IllegalTransition):
    """같은 승인으로 발행이 이미 진행 중이다. 다시 보내지 않는다."""


class OutcomeUnknown(DomainError):
    """공급자 응답이 유실되어 발행 여부를 모른다. 같은 승인으로 다시 호출하면 상태부터 확인한다."""


@dataclass(frozen=True)
class OwnerApproval:
    """점주 승인 한 건. 내용 해시에 묶여 있어 다른 내용에 재사용할 수 없다."""

    approval_id: str
    approver_id: str
    approver_role: str
    payload_hash: str
    approved_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        for value in (self.approved_at, self.expires_at):
            if value.tzinfo is None or value.utcoffset() is None:
                raise InvalidValue("approval times must be timezone-aware")


@dataclass(frozen=True)
class IssueOutcome:
    management_key: str
    state: LedgerState
    provider_ref: str | None
    reject_code: str | None
    deduplicated: bool


def _outcome(entry: TaxInvoiceLedgerEntry, *, deduplicated: bool) -> IssueOutcome:
    return IssueOutcome(
        management_key=entry.management_key,
        state=entry.state,
        provider_ref=entry.provider_ref,
        reject_code=entry.reject_code,
        deduplicated=deduplicated,
    )


class TaxInvoiceIssuer:
    def __init__(
        self,
        provider: TaxInvoiceProvider,
        ledger: TaxInvoiceLedger,
        *,
        clock: Callable[[], datetime],
    ) -> None:
        self._provider = provider
        self._ledger = ledger
        self._clock = clock

    def _check_approval(self, draft: TaxInvoiceDraft, approval: OwnerApproval | None) -> str:
        if approval is None:
            raise ApprovalRequired("an owner approval is required to issue a tax invoice")
        if approval.approver_role != APPROVER_ROLE:
            raise ApprovalRequired("only the owner can approve issuing a tax invoice")
        now = self._clock()
        if not approval.approved_at <= now < approval.expires_at:
            raise ApprovalRequired("the approval is outside its validity window")
        payload_hash = draft_payload_hash(draft)
        if approval.payload_hash != payload_hash:
            raise ApprovalRequired("the invoice content differs from what the owner approved")
        return payload_hash

    def issue(self, draft: TaxInvoiceDraft, approval: OwnerApproval | None) -> IssueOutcome:
        payload_hash = self._check_approval(draft, approval)
        assert approval is not None  # _check_approval이 보장한다.
        key = management_key_for(approval.approval_id, payload_hash)
        requested = TaxInvoiceLedgerEntry(
            management_key=key,
            approval_id=approval.approval_id,
            payload_hash=payload_hash,
            state=LedgerState.REQUESTED,
            claimed_at=self._clock(),
        )
        if self._ledger.claim(requested):
            return self._send(draft, requested)
        existing = self._ledger.find(key)
        if existing is None or existing.state is LedgerState.REQUESTED:
            raise IssueInFlight("the same approval is already being issued")
        if existing.state is LedgerState.OUTCOME_UNKNOWN:
            return self._resolve_unknown(draft, existing)
        return _outcome(existing, deduplicated=True)

    def refresh_status(self, management_key: str) -> TaxInvoiceStatusReport:
        """공급자에 상태를 묻는다. 요청한 적 없는 키는 공급자를 부르지 않는다."""

        entry = self._ledger.find(management_key)
        if entry is None:
            raise LookupError("no issue request was recorded for this management key")
        report = self._provider.get_status(management_key)
        if (
            entry.state is LedgerState.OUTCOME_UNKNOWN
            and report.state is not ProviderState.NOT_FOUND
        ):
            self._ledger.update(replace(entry, state=LedgerState.ACCEPTED))
        return report

    def _resolve_unknown(
        self, draft: TaxInvoiceDraft, entry: TaxInvoiceLedgerEntry
    ) -> IssueOutcome:
        report = self._provider.get_status(entry.management_key)
        if report.state is not ProviderState.NOT_FOUND:
            accepted = replace(entry, state=LedgerState.ACCEPTED)
            self._ledger.update(accepted)
            return _outcome(accepted, deduplicated=False)
        retry = replace(entry, state=LedgerState.REQUESTED, claimed_at=self._clock())
        if not self._ledger.reclaim(retry):
            raise IssueInFlight("another caller is already retrying this approval")
        return self._send(draft, retry)

    def _send(self, draft: TaxInvoiceDraft, entry: TaxInvoiceLedgerEntry) -> IssueOutcome:
        request = TaxInvoiceIssueRequest(
            management_key=entry.management_key, draft=draft, payload_hash=entry.payload_hash
        )
        try:
            result = self._provider.issue(request)
        except TaxInvoiceProviderError as exc:
            if exc.retryable:
                self._ledger.update(replace(entry, state=LedgerState.OUTCOME_UNKNOWN))
                raise OutcomeUnknown("the provider response was lost") from exc
            rejected = replace(
                entry, state=LedgerState.REJECTED, reject_code=exc.code or "provider_error"
            )
            self._ledger.update(rejected)
            return _outcome(rejected, deduplicated=False)
        except Exception as exc:
            # 요청이 공급자에 닿았는지 알 수 없는 예기치 않은 오류도 같은 규칙으로 다룬다.
            self._ledger.update(replace(entry, state=LedgerState.OUTCOME_UNKNOWN))
            raise OutcomeUnknown("the provider call failed unexpectedly") from exc
        return self._record(entry, result)

    def _record(self, entry: TaxInvoiceLedgerEntry, result: TaxInvoiceIssueResult) -> IssueOutcome:
        if result.management_key != entry.management_key:
            # 다른 문서에 대한 응답이다. 믿지 않고 결과를 모르는 것으로 둔다.
            self._ledger.update(replace(entry, state=LedgerState.OUTCOME_UNKNOWN))
            raise OutcomeUnknown("the provider answered for a different management key")
        if result.accepted:
            done = replace(entry, state=LedgerState.ACCEPTED, provider_ref=result.provider_ref)
        else:
            done = replace(
                entry, state=LedgerState.REJECTED, reject_code=result.reject_code or "rejected"
            )
        self._ledger.update(done)
        return _outcome(done, deduplicated=False)
