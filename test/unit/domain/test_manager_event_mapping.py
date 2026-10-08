"""PLAN68 K07: one source receipt becomes one `source.fact_changed` event per target case.

The user chose per-case events (2026-10-05): each event carries the case's intent correlation,
or the case itself for a recurring round child (PLAN68 rounds D4), so the decision and
acceptance basis of that case changes. Redelivery converges on the same
source key; another store, day, row or case produces another key.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from src.domain.entities.manager_events import ManagerEventType, manager_source_event_id
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.source_event_receipt import (
    SourceEventReceipt,
    SourceReceiptStatus,
    source_payload_hash,
)
from src.domain.errors import CrossTenantAccess, InvalidValue
from src.domain.services.manager_event_mapping import (
    SourceDataMove,
    SourceEventTarget,
    is_source_event_commitment,
    source_data_move,
    source_event_commitment_ref,
    source_fact_event,
)
from src.domain.value_objects.manager import CaseLifecycle, CaseOwnerKind

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
OTHER_STORE = "22222222-2222-4222-8222-222222222223"
RECEIPT = "77777777-7777-4777-8777-777777777777"
ROW = "88888888-8888-4888-8888-888888888888"
CASE_A = "33333333-3333-4333-8333-333333333331"
CASE_B = "33333333-3333-4333-8333-333333333332"
INTENT_A = "99999999-9999-4999-8999-999999999991"
INTENT_B = "99999999-9999-4999-8999-999999999992"
CREATED = datetime(2026, 10, 5, 3, 0, tzinfo=UTC)
DAY = date(2026, 10, 5)


def _receipt(**changes):
    values = dict(
        tenant_id=TENANT,
        receipt_id=RECEIPT,
        store_id=STORE,
        source="finance.sales",
        source_row_id=ROW,
        business_date=DAY,
        actor_ref="actor-1",
        payload={"menu_id": "m-1", "units": 3, "business_date": "2026-10-05"},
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


def _target(case_id=CASE_A, intent_id=INTENT_A, **changes):
    values = dict(
        case_id=case_id,
        intent_id=intent_id,
        store_id=STORE,
        business_date=DAY,
        lifecycle=CaseLifecycle.MONITORING,
        owner_kind=CaseOwnerKind.AGENT,
        case_version=4,
        active_commitment_id=None,
    )
    values.update(changes)
    return SourceEventTarget(**values)


def test_the_event_binds_the_case_correlation_and_the_source_row():
    event = source_fact_event(_receipt(), _target(), observed_at=CREATED + timedelta(seconds=5))
    assert event.event_type is ManagerEventType.SOURCE_FACT_CHANGED
    assert event.scope == ManagerWorkScope(TENANT, STORE)
    assert event.source == "finance.sales"
    assert event.correlation_ref == f"intent_draft:{INTENT_A}"
    assert (event.aggregate_ref, event.aggregate_version) == (f"finance.sales:{ROW}", 1)
    assert event.causation_id == f"source-receipt:{RECEIPT}"
    assert event.actor_kind == "product_user" and event.actor_ref == "actor-1"
    assert event.payload_hash == _receipt().payload_hash
    assert event.occurred_at == CREATED
    assert event.evidence_refs == (f"finance.sales:{ROW}",)


def test_redelivery_keeps_the_key_and_every_immutable_field():
    first = source_fact_event(_receipt(), _target(), observed_at=CREATED)
    again = source_fact_event(_receipt(), _target(), observed_at=CREATED + timedelta(minutes=9))
    assert again.source_event_id == first.source_event_id
    assert again.event_id == first.event_id
    assert again.correlation_ref == first.correlation_ref


def test_each_case_gets_its_own_key():
    first = source_fact_event(_receipt(), _target(), observed_at=CREATED)
    second = source_fact_event(_receipt(), _target(CASE_B, INTENT_B), observed_at=CREATED)
    assert first.source_event_id != second.source_event_id
    assert first.event_id != second.event_id
    assert second.correlation_ref == f"intent_draft:{INTENT_B}"


def test_another_store_or_day_or_row_is_another_key():
    base = source_fact_event(_receipt(), _target(), observed_at=CREATED).source_event_id
    other_day = date(2026, 10, 6)
    keys = {
        source_fact_event(
            _receipt(store_id=OTHER_STORE), _target(store_id=OTHER_STORE), observed_at=CREATED
        ).source_event_id,
        source_fact_event(
            _receipt(business_date=other_day), _target(business_date=other_day), observed_at=CREATED
        ).source_event_id,
        source_fact_event(
            _receipt(source_row_id="88888888-8888-4888-8888-888888888889"),
            _target(),
            observed_at=CREATED,
        ).source_event_id,
    }
    assert base not in keys and len(keys) == 3


def test_a_target_from_another_store_or_day_is_rejected():
    with pytest.raises(CrossTenantAccess):
        source_fact_event(_receipt(), _target(store_id=OTHER_STORE), observed_at=CREATED)
    with pytest.raises(InvalidValue):
        source_fact_event(_receipt(), _target(business_date=date(2026, 10, 4)), observed_at=CREATED)


def test_the_case_subject_extends_the_canonical_key_without_changing_old_keys():
    scope = ManagerWorkScope(TENANT, STORE)
    common = dict(
        scope=scope,
        source="finance.sales",
        business_date=DAY,
        source_row_ref=ROW,
        source_version=1,
        event_type=ManagerEventType.SOURCE_FACT_CHANGED,
    )
    assert manager_source_event_id(**common) == manager_source_event_id(**common, subject_ref=None)
    assert manager_source_event_id(**common) != manager_source_event_id(
        **common, subject_ref=f"manager_case:{CASE_A}"
    )
    with pytest.raises(InvalidValue):
        manager_source_event_id(**common, subject_ref=" ")


def test_the_advance_commitment_ref_is_stable_per_receipt_and_case():
    ref = source_event_commitment_ref(RECEIPT, CASE_A)
    assert ref == f"source-event:{RECEIPT}:{CASE_A}"
    assert ref != source_event_commitment_ref(RECEIPT, CASE_B)
    assert is_source_event_commitment(ref)
    assert not is_source_event_commitment("wakeup-recheck:abc")
    with pytest.raises(InvalidValue):
        source_event_commitment_ref("not-a-uuid", CASE_A)


def test_the_target_value_is_validated():
    with pytest.raises(InvalidValue):
        _target(case_id="case-1")
    with pytest.raises(InvalidValue):
        _target(lifecycle="monitoring")
    with pytest.raises(InvalidValue):
        _target(case_version=0)


def test_the_move_follows_the_lifecycle_and_the_owner():
    agent, person = CaseOwnerKind.AGENT, CaseOwnerKind.OWNER
    expected = {
        (CaseLifecycle.MONITORING, agent): SourceDataMove.ADVANCE,
        (CaseLifecycle.MONITORING, person): SourceDataMove.ADVANCE,
        (CaseLifecycle.DETECTED, agent): SourceDataMove.AWAIT_DATA,
        (CaseLifecycle.ASSESSING, agent): SourceDataMove.AWAIT_DATA,
        (CaseLifecycle.PLANNED, agent): SourceDataMove.AWAIT_DATA,
        (CaseLifecycle.DETECTED, person): SourceDataMove.RECORD_ONLY,
        (CaseLifecycle.NEEDS_TAKEOVER, agent): SourceDataMove.RECORD_ONLY,
        (CaseLifecycle.AWAITING_APPROVAL, agent): SourceDataMove.RECORD_ONLY,
        (CaseLifecycle.EXECUTING, agent): SourceDataMove.RECORD_ONLY,
    }
    for (lifecycle, owner), move in expected.items():
        assert source_data_move(_target(lifecycle=lifecycle, owner_kind=owner)) is move


def test_round_children_of_one_review_correlate_to_themselves():
    """PLAN68 rounds D4: children of one recurring review share its intent, so each child's
    event correlates to the child, and one child's facts never enter another child's basis."""
    first = source_fact_event(_receipt(), _target(round_child=True), observed_at=CREATED)
    second = source_fact_event(
        _receipt(), _target(CASE_B, INTENT_A, round_child=True), observed_at=CREATED
    )
    assert (first.correlation_ref, second.correlation_ref) == (f"case:{CASE_A}", f"case:{CASE_B}")
    assert first.event_id != second.event_id


def test_the_round_child_flag_is_a_boolean():
    with pytest.raises(InvalidValue):
        _target(round_child="yes")
