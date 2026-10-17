"""P71-F029 전자세금계산서 발행 유스케이스: 점주 승인 없이는 나가지 않고 한 번만 나간다.

공급자(팝빌) 계약 전이므로 실제 어댑터는 없다. 시험은 **고정 응답 대역**으로 포트 계약을 고정한다.
홈택스 수집은 하지 않는다. 확인하는 것:

1. 승인이 없거나 점주 승인이 아니거나, 만료됐거나, 승인 뒤에 내용이 바뀌었으면
   공급자를 부르지 않는다.
2. 승인된 내용은 공급자에 한 번만 보낸다. 같은 승인을 다시 처리해도 새로 발행하지 않는다.
3. 공급자 응답이 유실되면(시간 초과) 결과를 알 수 없음으로 기록하고, 다음 시도는 새로 발행하기 전에
   상태를 먼저 조회한다. 이미 발행됐으면 다시 발행하지 않는다.
4. 공급자가 거절하면 거절 사유를 기록하고 같은 승인으로는 다시 보내지 않는다.
5. 공급자가 접수했다는 것과 국세청 전송이 끝났다는 것은 다르다. 승인번호가 있을 때만 확정이다.
6. 포트는 발행과 상태 조회만 가진다. 수집(스크래핑) 계약은 없다.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from src.application.use_cases.tax_invoice import (
    ApprovalRequired,
    IssueInFlight,
    OutcomeUnknown,
    OwnerApproval,
    TaxInvoiceIssuer,
)
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.tax_invoice import (
    LedgerState,
    ProviderState,
    TaxInvoiceIssueRequest,
    TaxInvoiceIssueResult,
    TaxInvoiceLedgerEntry,
    TaxInvoiceProvider,
    TaxInvoiceProviderError,
    TaxInvoiceStatusReport,
)
from src.domain.value_objects.tax_invoice import (
    TaxInvoiceDraft,
    TaxInvoiceLine,
    TaxInvoiceParty,
    TaxType,
    draft_payload_hash,
    management_key_for,
)

NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)


def _draft(**overrides) -> TaxInvoiceDraft:
    base = {
        "draft_id": "draft-1",
        "issue_date": date(2026, 10, 10),
        "supplier": TaxInvoiceParty("1234567891", "합성상회", "홍길동"),
        "buyer": TaxInvoiceParty("1357902464", "합성카페", "김철수"),
        "lines": (TaxInvoiceLine("원두 납품", 2, 50_000, 100_000, 10_000),),
        "tax_type": TaxType.TAXABLE,
        "memo": "",
    }
    return TaxInvoiceDraft(**(base | overrides))


def _approval(draft: TaxInvoiceDraft, **overrides) -> OwnerApproval:
    base = {
        "approval_id": "approval-1",
        "approver_id": "owner-1",
        "approver_role": "owner",
        "payload_hash": draft_payload_hash(draft),
        "approved_at": NOW - timedelta(minutes=5),
        "expires_at": NOW + timedelta(hours=1),
    }
    return OwnerApproval(**(base | overrides))


class FixedProvider:
    """고정 응답 대역. 호출을 세고, 준비한 응답이나 오류만 돌려준다."""

    def __init__(self) -> None:
        self.issue_calls: list[TaxInvoiceIssueRequest] = []
        self.status_calls: list[str] = []
        self.issue_result: TaxInvoiceIssueResult | None = None
        self.issue_error: Exception | None = None
        self.status_state = ProviderState.NOT_FOUND
        self.nts_number: str | None = None

    def issue(self, request: TaxInvoiceIssueRequest) -> TaxInvoiceIssueResult:
        self.issue_calls.append(request)
        if self.issue_error is not None:
            raise self.issue_error
        return self.issue_result or TaxInvoiceIssueResult(
            management_key=request.management_key,
            accepted=True,
            provider_ref="prov-1",
            reject_code=None,
        )

    def get_status(self, management_key: str) -> TaxInvoiceStatusReport:
        self.status_calls.append(management_key)
        return TaxInvoiceStatusReport(
            management_key=management_key,
            state=self.status_state,
            nts_confirm_number=self.nts_number,
        )


class MemoryLedger:
    def __init__(self) -> None:
        self.entries: dict[str, TaxInvoiceLedgerEntry] = {}
        self._lock = threading.Lock()

    def claim(self, entry: TaxInvoiceLedgerEntry) -> bool:
        with self._lock:
            if entry.management_key in self.entries:
                return False
            self.entries[entry.management_key] = entry
            return True

    def find(self, management_key: str) -> TaxInvoiceLedgerEntry | None:
        return self.entries.get(management_key)

    def update(self, entry: TaxInvoiceLedgerEntry) -> None:
        self.entries[entry.management_key] = entry

    def reclaim(self, entry: TaxInvoiceLedgerEntry) -> bool:
        with self._lock:
            current = self.entries.get(entry.management_key)
            if current is None or current.state is not LedgerState.OUTCOME_UNKNOWN:
                return False
            self.entries[entry.management_key] = entry
            return True


@pytest.fixture
def parts():
    provider, ledger = FixedProvider(), MemoryLedger()
    return provider, ledger, TaxInvoiceIssuer(provider, ledger, clock=lambda: NOW)


# -- 승인 -------------------------------------------------------------------------------------


def test_no_approval_never_reaches_the_provider(parts):
    provider, ledger, issuer = parts
    with pytest.raises(ApprovalRequired):
        issuer.issue(_draft(), None)
    assert provider.issue_calls == [] and ledger.entries == {}


@pytest.mark.parametrize("role", ["staff", "store_manager", "auditor", "hq_admin", "agent", ""])
def test_only_the_owner_can_approve_an_issue(parts, role):
    provider, ledger, issuer = parts
    draft = _draft()
    with pytest.raises(ApprovalRequired):
        issuer.issue(draft, _approval(draft, approver_role=role))
    assert provider.issue_calls == [] and ledger.entries == {}


def test_approval_is_an_access_error_so_callers_map_it_to_forbidden(parts):
    _, _, issuer = parts
    with pytest.raises(PermissionDenied):
        issuer.issue(_draft(), None)


def test_expired_or_not_yet_valid_approvals_are_refused(parts):
    provider, _, issuer = parts
    draft = _draft()
    with pytest.raises(ApprovalRequired):
        issuer.issue(draft, _approval(draft, expires_at=NOW))
    with pytest.raises(ApprovalRequired):
        issuer.issue(draft, _approval(draft, approved_at=NOW + timedelta(minutes=1)))
    assert provider.issue_calls == []


def test_content_changed_after_approval_is_refused(parts):
    provider, ledger, issuer = parts
    approved = _draft()
    approval = _approval(approved)
    swapped = _draft(lines=(TaxInvoiceLine("원두 납품", 2, 50_000, 100_001, 10_000),))
    with pytest.raises(ApprovalRequired):
        issuer.issue(swapped, approval)
    assert provider.issue_calls == [] and ledger.entries == {}


# -- 발행과 멱등 ------------------------------------------------------------------------------


def test_approved_draft_is_sent_once_with_the_derived_management_key(parts):
    provider, ledger, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    outcome = issuer.issue(draft, approval)
    assert len(provider.issue_calls) == 1
    request = provider.issue_calls[0]
    assert request.draft == draft
    assert request.management_key == management_key_for("approval-1", approval.payload_hash)
    assert request.payload_hash == approval.payload_hash
    assert outcome.state is LedgerState.ACCEPTED and outcome.deduplicated is False
    assert outcome.provider_ref == "prov-1"
    assert ledger.entries[request.management_key].state is LedgerState.ACCEPTED


def test_replaying_the_same_approval_does_not_issue_again(parts):
    provider, _, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    first = issuer.issue(draft, approval)
    second = issuer.issue(draft, approval)
    assert len(provider.issue_calls) == 1
    assert second.deduplicated is True and second.provider_ref == first.provider_ref


def test_a_claim_in_flight_blocks_a_second_caller(parts):
    provider, ledger, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    key = management_key_for("approval-1", approval.payload_hash)
    ledger.claim(
        TaxInvoiceLedgerEntry(
            management_key=key,
            approval_id="approval-1",
            payload_hash=approval.payload_hash,
            state=LedgerState.REQUESTED,
            claimed_at=NOW,
        )
    )
    with pytest.raises(IssueInFlight):
        issuer.issue(draft, approval)
    assert provider.issue_calls == []


# -- 응답 유실 --------------------------------------------------------------------------------


def test_a_lost_response_is_recorded_as_unknown_and_the_retry_checks_status_first(parts):
    provider, ledger, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    key = management_key_for("approval-1", approval.payload_hash)
    provider.issue_error = TaxInvoiceProviderError("timeout", retryable=True)
    with pytest.raises(OutcomeUnknown):
        issuer.issue(draft, approval)
    assert ledger.entries[key].state is LedgerState.OUTCOME_UNKNOWN

    # 공급자는 실제로 발행했다. 다시 시도하면 새로 발행하지 않고 상태로 확인한다.
    provider.issue_error = None
    provider.status_state = ProviderState.ISSUED
    outcome = issuer.issue(draft, approval)
    assert len(provider.issue_calls) == 1, "상태를 확인하기 전에 다시 발행했다"
    assert provider.status_calls == [key]
    assert outcome.state is LedgerState.ACCEPTED


def test_when_status_says_not_found_the_retry_may_issue_once_more(parts):
    provider, ledger, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    key = management_key_for("approval-1", approval.payload_hash)
    provider.issue_error = TaxInvoiceProviderError("connection reset", retryable=True)
    with pytest.raises(OutcomeUnknown):
        issuer.issue(draft, approval)
    provider.issue_error = None
    provider.status_state = ProviderState.NOT_FOUND
    outcome = issuer.issue(draft, approval)
    assert len(provider.issue_calls) == 2 and provider.status_calls == [key]
    assert outcome.state is LedgerState.ACCEPTED
    assert issuer.issue(draft, approval).deduplicated is True
    assert len(provider.issue_calls) == 2


def test_two_retries_after_a_lost_response_send_at_most_once(parts):
    provider, ledger, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    key = management_key_for("approval-1", approval.payload_hash)
    provider.issue_error = TaxInvoiceProviderError("timeout", retryable=True)
    with pytest.raises(OutcomeUnknown):
        issuer.issue(draft, approval)
    provider.issue_error = None
    provider.status_state = ProviderState.NOT_FOUND

    # 다른 호출자가 먼저 다시 진행 중으로 바꿨다고 하자. 이쪽은 공급자를 다시 부르지 않는다.
    class Lost(MemoryLedger):
        def reclaim(self, entry):
            return False

    contested = Lost()
    contested.entries = ledger.entries
    with pytest.raises(IssueInFlight):
        TaxInvoiceIssuer(provider, contested, clock=lambda: NOW).issue(draft, approval)
    assert len(provider.issue_calls) == 1
    assert ledger.entries[key].state is LedgerState.OUTCOME_UNKNOWN


def test_an_answer_for_a_different_management_key_is_not_trusted(parts):
    provider, ledger, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    key = management_key_for("approval-1", approval.payload_hash)
    provider.issue_result = TaxInvoiceIssueResult("someone-else", True, "prov-x", None)
    with pytest.raises(OutcomeUnknown):
        issuer.issue(draft, approval)
    assert ledger.entries[key].state is LedgerState.OUTCOME_UNKNOWN


def test_a_non_retryable_provider_error_is_a_rejection_not_an_unknown(parts):
    provider, ledger, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    key = management_key_for("approval-1", approval.payload_hash)
    provider.issue_error = TaxInvoiceProviderError(
        "invalid credential", retryable=False, code="auth"
    )
    outcome = issuer.issue(draft, approval)
    assert outcome.state is LedgerState.REJECTED and outcome.reject_code == "auth"
    assert ledger.entries[key].state is LedgerState.REJECTED
    again = issuer.issue(draft, approval)
    assert again.deduplicated is True and len(provider.issue_calls) == 1


def test_a_provider_rejection_is_recorded_and_not_resent_with_the_same_approval(parts):
    provider, ledger, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    provider.issue_result = TaxInvoiceIssueResult(
        management_key=management_key_for("approval-1", approval.payload_hash),
        accepted=False,
        provider_ref=None,
        reject_code="buyer_not_registered",
    )
    outcome = issuer.issue(draft, approval)
    assert outcome.state is LedgerState.REJECTED and outcome.reject_code == "buyer_not_registered"
    assert issuer.issue(draft, approval).deduplicated is True
    assert len(provider.issue_calls) == 1
    # 내용을 고치고 새로 승인하면 새 관리 키로 다시 보낼 수 있다.
    fixed = _draft(memo="수정")
    provider.issue_result = None
    ok = issuer.issue(fixed, _approval(fixed, approval_id="approval-2"))
    assert ok.state is LedgerState.ACCEPTED and len(provider.issue_calls) == 2


# -- 상태 -------------------------------------------------------------------------------------


def test_provider_acceptance_is_not_the_same_as_the_tax_office_confirmation(parts):
    provider, _, issuer = parts
    draft = _draft()
    approval = _approval(draft)
    key = management_key_for("approval-1", approval.payload_hash)
    issuer.issue(draft, approval)

    provider.status_state = ProviderState.SENT_TO_NTS
    report = issuer.refresh_status(key)
    assert report.state is ProviderState.SENT_TO_NTS and report.nts_confirm_number is None
    assert report.nts_confirmed is False

    provider.status_state = ProviderState.NTS_CONFIRMED
    provider.nts_number = None
    assert issuer.refresh_status(key).nts_confirmed is False, (
        "승인번호 없이 확정이라 부르면 안 된다"
    )

    provider.nts_number = "20261010-00000000-00000000"
    confirmed = issuer.refresh_status(key)
    assert confirmed.nts_confirmed is True


def test_refresh_status_for_an_unknown_key_does_not_call_the_provider(parts):
    provider, _, issuer = parts
    with pytest.raises(LookupError):
        issuer.refresh_status("never-issued")
    assert provider.status_calls == []


def test_the_provider_port_has_issue_and_status_only():
    methods = {
        name
        for name in vars(TaxInvoiceProvider)
        if not name.startswith("_") and callable(getattr(TaxInvoiceProvider, name))
    }
    assert methods == {"issue", "get_status"}


def test_ledger_entries_are_immutable_records():
    entry = TaxInvoiceLedgerEntry("k", "a", "h" * 64, LedgerState.REQUESTED, NOW)
    with pytest.raises(AttributeError):
        entry.state = LedgerState.ACCEPTED  # type: ignore[misc]
    assert replace(entry, state=LedgerState.ACCEPTED).state is LedgerState.ACCEPTED
