from dataclasses import replace
from uuid import uuid4

from src.application.use_cases.consume_manager_agent_inputs import consume_manager_agent_sources
from src.domain.entities.manager_agent_input_report import ManagerAgentCaseWakeupResult
from src.domain.entities.source_event_receipt import SourceReceiptStatus

from test.unit.domain.test_source_event_receipt import _claimed


class Inbox:
    def __init__(self, receipt):
        self.receipt, self.calls = receipt, []

    def claim_due(self, tenant_id, **kwargs):
        return [self.receipt]

    def quarantine(self, receipt, **kwargs):
        self.calls.append(("quarantine", kwargs["error_code"]))

    def source_mismatch(self, receipt):
        return None

    def defer(self, receipt, **kwargs):
        self.calls.append(("defer", kwargs["error_code"]))


class Wakeups:
    def __init__(self):
        self.calls = []

    def ensure_source(self, receipt, **kwargs):
        self.calls.append(receipt.receipt_id)
        return ()


def test_unsupported_receipt_is_quarantined_before_any_target_lookup_or_run():
    receipt = replace(_claimed(), source="pos.sales")
    inbox, wakeups = Inbox(receipt), Wakeups()
    result = consume_manager_agent_sources(
        receipt.tenant_id, inbox=inbox, wakeups=wakeups, owner="tick-a:1", salt_version="s1"
    )
    assert inbox.calls == [("quarantine", "unsupported_source")]
    assert wakeups.calls == []
    assert result.quarantined == 1
    assert result.outcomes == ((receipt.receipt_id, "quarantined:unsupported_source"),)


def test_supported_receipt_is_passed_to_atomic_native_service():
    receipt = _claimed()
    inbox, wakeups = Inbox(receipt), Wakeups()
    result = consume_manager_agent_sources(
        receipt.tenant_id, inbox=inbox, wakeups=wakeups, owner="tick-a:1", salt_version="s1"
    )
    assert wakeups.calls == [receipt.receipt_id]
    assert inbox.calls == []
    assert result.outcomes == ((receipt.receipt_id, "no_run"),)


def test_real_case_run_identifiers_are_reported_and_waiting_has_no_invented_run():
    receipt = _claimed()
    actual_case, actual_run, waiting_case = (str(uuid4()) for _ in range(3))
    wakeups = Wakeups()
    wakeups.ensure_source = lambda *_args, **_kwargs: (
        ManagerAgentCaseWakeupResult("created", actual_run, subject_id=actual_case),
        ManagerAgentCaseWakeupResult("waiting", subject_id=waiting_case),
    )
    result = consume_manager_agent_sources(
        receipt.tenant_id,
        inbox=Inbox(receipt),
        wakeups=wakeups,
        owner="tick-a:1",
        salt_version="s1",
    )
    assert result.runs == result.waiting == 1
    assert result.details[0].subject_id == actual_case and result.details[0].run_id == actual_run
    assert result.details[1].subject_id == waiting_case and result.details[1].run_id is None
    assert result.errors == ()


def test_inbox_already_quarantined_exhausted_receipt_is_reported_without_any_reprocessing():
    receipt = replace(
        _claimed(),
        status=SourceReceiptStatus.QUARANTINED,
        lease_owner=None,
        lease_until=None,
        error_code="attempt_limit",
    )
    inbox, wakeups = Inbox(receipt), Wakeups()
    result = consume_manager_agent_sources(
        receipt.tenant_id, inbox=inbox, wakeups=wakeups, owner="tick-a:1", salt_version="s1"
    )
    assert wakeups.calls == [] and inbox.calls == []
    assert result.quarantined == 1 and result.runs == 0
    assert result.outcomes == ((receipt.receipt_id, "quarantined:attempt_limit"),)
