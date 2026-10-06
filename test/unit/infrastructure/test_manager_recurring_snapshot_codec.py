"""The signed acceptance body freezes the stored plan decision row and decodes back exactly."""

from datetime import date

import pytest
from src.infrastructure.persistence.manager_decision_repository import _payload as decision_payload
from src.infrastructure.persistence.manager_recurring_acceptance_owner import (
    decode_parent_snapshot,
    encode_parent_snapshot,
)
from test.unit.domain.test_manager_recurring_acceptance_contracts import round_plan, snapshot

pytestmark = pytest.mark.security


def test_a_frozen_snapshot_round_trips_and_carries_the_stored_decision_row():
    value = snapshot(round_plan=round_plan(), business_date=date(2026, 10, 7))
    body = encode_parent_snapshot(value)
    # 🔒 접수 함수(0173)가 원본 결정 행과 jsonb 로 비교하므로, 저장소가 쓰는 모양과 같아야 한다.
    assert body["round_plan"] == decision_payload(round_plan())
    assert body["business_date"] == "2026-10-07"
    assert decode_parent_snapshot(body) == value


def test_a_frozen_plan_without_a_business_date_keeps_the_explicit_null():
    value = snapshot(round_plan=round_plan())
    body = encode_parent_snapshot(value)
    # 저장소는 비어 있는 producer handoff 를 null 로 남기지 않고 키를 뺀다.
    assert value.round_plan.producer_handoff_ref is None
    assert "producer_handoff_ref" not in body["round_plan"]
    assert "business_date" in body and body["business_date"] is None
    assert decode_parent_snapshot(body) == value


def test_a_snapshot_stored_before_0173_decodes_without_frozen_values():
    body = encode_parent_snapshot(snapshot())
    for name in ("round_plan", "business_date"):
        body.pop(name)
    decoded = decode_parent_snapshot(body)
    assert decoded == snapshot()
    assert decoded.round_plan is None and decoded.business_date is None
