"""PLAN68 K07: a source receipt is written with its source row and processed exactly once.

The receipt is the inbox row. It is created in the same transaction as the source row, so a
crash after commit leaves a pending receipt. One worker leases it at a time; a deferral does
not spend an attempt, a repeated crash ends in quarantine, and a finished receipt stays closed.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from src.domain.entities.source_event_receipt import (
    MAX_RECEIPT_LEASE_SECONDS,
    SUPPORTED_RECEIPT_SOURCES,
    SourceEventReceipt,
    SourceReceiptStatus,
    claim_receipt,
    complete_receipt,
    defer_receipt,
    is_supported_receipt_source,
    quarantine_receipt,
    source_payload_hash,
)
from src.domain.errors import IllegalTransition, InvalidValue

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
RECEIPT = "77777777-7777-4777-8777-777777777777"
ROW = "88888888-8888-4888-8888-888888888888"
CREATED = datetime(2026, 10, 5, 3, 0, tzinfo=UTC)
DAY = date(2026, 10, 5)


def _receipt(**changes):
    values = dict(
        tenant_id=TENANT,
        receipt_id=RECEIPT,
        store_id=STORE,
        source="finance.menu_costs",
        source_row_id=ROW,
        business_date=DAY,
        actor_ref="actor-1",
        payload={"menu_id": "m-1", "unit_cost": "1200", "effective_from": "2026-10-05"},
        created_at=CREATED,
    )
    values.update(changes)
    payload, created_at = values.pop("payload"), values.pop("created_at")
    return SourceEventReceipt(
        **values,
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


def _claimed(receipt=None, owner="tick-a:1", now=CREATED, **kwargs):
    return claim_receipt(receipt or _receipt(), owner=owner, now=now, lease_seconds=60, **kwargs)


def test_a_new_receipt_is_pending_and_hashes_its_payload():
    receipt = _receipt()
    assert receipt.status is SourceReceiptStatus.PENDING
    assert (receipt.claim_generation, receipt.attempts) == (0, 0)
    assert receipt.available_at == CREATED and receipt.lease_owner is None
    assert receipt.payload_hash == source_payload_hash(
        {"effective_from": "2026-10-05", "menu_id": "m-1", "unit_cost": "1200"}
    )


def test_the_payload_hash_ignores_key_order_but_not_values():
    first = source_payload_hash({"a": "1", "b": 2})
    assert first == source_payload_hash({"b": 2, "a": "1"})
    assert first != source_payload_hash({"a": "1", "b": 3})
    assert len(first) == 64


def test_only_supported_finance_staff_and_deadline_writers_create_receipts():
    assert SUPPORTED_RECEIPT_SOURCES == frozenset(
        {
            "finance.menu_costs",
            "finance.sales",
            "schedule.vacancy_replies",
            "grant.deadline_alerts",
            "manager.completion_confirmations",
        }
    )
    for source in SUPPORTED_RECEIPT_SOURCES:
        assert is_supported_receipt_source(source)
        assert _receipt(source=source).source == source
    assert not is_supported_receipt_source("pos.sales")
    # 미지원 출처를 거절하는 곳은 쓰기 쪽 `insert_source_receipt` 이고, 그 시험은
    # test_manager_source_inbox_pg.py 의 test_the_writer_refuses_an_unsupported_source...
    # 이다. 생성자는 저장된 행을 읽어야 하므로 출처를 검사하지 않는다.


def test_a_stored_receipt_with_an_unknown_source_still_loads_for_quarantine():
    # The DB accepts any well-formed source code so the worker can isolate a bad row
    # instead of failing to read it.
    loaded = replace(_receipt(), source="finance.unknown_table")
    assert not is_supported_receipt_source(loaded.source)
    assert quarantine_receipt(loaded, error_code="unsupported_source").status is (
        SourceReceiptStatus.QUARANTINED
    )


def test_receipt_fields_are_validated():
    with pytest.raises(InvalidValue):
        _receipt(source_row_id="row-1")
    with pytest.raises(InvalidValue):
        _receipt(created_at=CREATED.replace(tzinfo=None))
    with pytest.raises(InvalidValue):
        _receipt(actor_ref=" ")
    with pytest.raises(InvalidValue):
        _receipt(business_date=CREATED)


def test_claim_leases_the_receipt_and_spends_one_attempt():
    claimed = _claimed()
    assert claimed.status is SourceReceiptStatus.PROCESSING
    assert (claimed.claim_generation, claimed.attempts) == (1, 1)
    assert claimed.lease_owner == "tick-a:1"
    assert claimed.lease_until == CREATED + timedelta(seconds=60)


def test_a_live_lease_blocks_a_second_worker_and_an_expired_one_is_taken_over():
    claimed = _claimed()
    with pytest.raises(IllegalTransition):
        _claimed(claimed, owner="tick-b:1", now=CREATED + timedelta(seconds=30))
    taken = _claimed(claimed, owner="tick-b:1", now=CREATED + timedelta(seconds=61))
    assert taken.lease_owner == "tick-b:1"
    assert (taken.claim_generation, taken.attempts) == (2, 2)


def test_repeated_crashes_end_in_quarantine_instead_of_a_loop():
    receipt = _receipt()
    now = CREATED
    for _ in range(3):
        receipt = _claimed(receipt, now=now, max_attempts=3)
        now = now + timedelta(seconds=61)
    held = _claimed(receipt, now=now, max_attempts=3)
    assert held.status is SourceReceiptStatus.QUARANTINED
    assert held.error_code == "attempt_limit" and held.lease_owner is None


def test_the_lease_is_bounded():
    with pytest.raises(InvalidValue):
        claim_receipt(_receipt(), owner="t", now=CREATED, lease_seconds=0)
    with pytest.raises(InvalidValue):
        claim_receipt(
            _receipt(), owner="t", now=CREATED, lease_seconds=MAX_RECEIPT_LEASE_SECONDS + 1
        )


def test_complete_requires_the_live_owner_and_generation():
    claimed = _claimed()
    done = complete_receipt(
        claimed, owner="tick-a:1", generation=1, now=CREATED, outcome="advanced"
    )
    assert done.status is SourceReceiptStatus.DONE
    assert done.outcome == "advanced" and done.lease_owner is None
    for owner, generation, now in (
        ("tick-b:1", 1, CREATED),
        ("tick-a:1", 2, CREATED),
        ("tick-a:1", 1, CREATED + timedelta(seconds=60)),
    ):
        with pytest.raises(IllegalTransition):
            complete_receipt(claimed, owner=owner, generation=generation, now=now, outcome="x")


def test_a_closed_receipt_is_never_claimed_or_changed_again():
    done = complete_receipt(
        _claimed(), owner="tick-a:1", generation=1, now=CREATED, outcome="no_target"
    )
    quarantined = quarantine_receipt(_receipt(), error_code="payload_hash_mismatch")
    for closed in (done, quarantined):
        with pytest.raises(IllegalTransition):
            _claimed(closed, now=CREATED + timedelta(hours=1))
        with pytest.raises(IllegalTransition):
            quarantine_receipt(closed, error_code="late")


def test_a_deferral_waits_without_spending_an_attempt():
    claimed = _claimed()
    deferred = defer_receipt(
        claimed,
        owner="tick-a:1",
        generation=1,
        now=CREATED,
        retry_after=timedelta(seconds=60),
        reason_code="target_round_in_progress",
    )
    assert deferred.status is SourceReceiptStatus.PENDING
    assert deferred.attempts == 0 and deferred.claim_generation == 1
    assert deferred.available_at == CREATED + timedelta(seconds=60)
    assert deferred.error_code == "target_round_in_progress"
    with pytest.raises(IllegalTransition):
        _claimed(deferred, now=CREATED + timedelta(seconds=59))
    again = _claimed(deferred, now=CREATED + timedelta(seconds=60))
    assert (again.claim_generation, again.attempts) == (2, 1)


def test_a_deferral_needs_a_positive_wait():
    with pytest.raises(InvalidValue):
        defer_receipt(
            _claimed(),
            owner="tick-a:1",
            generation=1,
            now=CREATED,
            retry_after=timedelta(0),
            reason_code="target_round_in_progress",
        )
