"""연결 목록 계약의 자기모순 거부 (P71-F049).

수신 사실 세 필드(`last_received_at`, `received_event_count`, `quarantined_event_count`)와 근거
수준(`data_evidence`)은 서로 다른 말을 하면 안 된다. 읽기 모델이 모순된 응답을 만드는 날
화면은 '수신 기록 없음' 옆에 '격리 3건'을 함께 그리게 된다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError
from src.infrastructure.api.manager_contracts import ManagerConnectionDTO

_AT = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)


def _dto(**overrides: Any) -> ManagerConnectionDTO:
    base: dict[str, Any] = {
        "connection_id": "c1",
        "connector": "pos",
        "store_id": "s1",
        "provider": "tossplace",
        "status": "active",
        "configured_at": _AT,
        "credential_configured": None,
        "data_evidence": "connection_record_only",
        "delivery_evidence": "none",
        "effect_evidence": "none",
        "last_received_at": None,
        "received_event_count": 0,
        "quarantined_event_count": 0,
        "external_ref_set": True,
        "status_changed_at": _AT,
        "revoked_at": None,
        "status_reason": None,
        "next_action": "none",
    }
    return ManagerConnectionDTO(**{**base, **overrides})


def test_a_connection_without_events_is_valid() -> None:
    assert _dto().last_received_at is None


def test_a_connection_with_events_needs_a_time_and_the_ledger_evidence_level() -> None:
    dto = _dto(
        data_evidence="webhook_event_ledger",
        last_received_at=_AT,
        received_event_count=3,
        quarantined_event_count=1,
    )

    assert (dto.received_event_count, dto.quarantined_event_count) == (3, 1)


@pytest.mark.parametrize(
    "overrides",
    [
        {
            "received_event_count": 2,
            "last_received_at": None,
            "data_evidence": "webhook_event_ledger",
        },
        {"last_received_at": _AT},
        {"received_event_count": 1, "last_received_at": _AT},
        {
            "received_event_count": 1,
            "last_received_at": _AT,
            "quarantined_event_count": 2,
            "data_evidence": "webhook_event_ledger",
        },
        {"data_evidence": "webhook_event_ledger"},
        {"quarantined_event_count": -1},
        {"received_event_count": -1},
    ],
)
def test_contradicting_receipt_facts_are_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _dto(**overrides)


def test_a_naive_receipt_time_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _dto(
            data_evidence="webhook_event_ledger",
            last_received_at=datetime(2026, 10, 10, 3, 0),
            received_event_count=1,
        )


def test_a_review_connection_and_the_new_states_are_valid() -> None:
    dto = _dto(connector="review", status="pending", next_action="wait_for_provider")

    assert (dto.connector, dto.next_action) == ("review", "wait_for_provider")


def test_revoked_at_belongs_only_to_a_revoked_connection() -> None:
    assert _dto(status="revoked", revoked_at=_AT, next_action="reconnect").revoked_at == _AT
    with pytest.raises(ValidationError):
        _dto(status="active", revoked_at=_AT)


@pytest.mark.parametrize("field", ["status_changed_at", "revoked_at"])
def test_the_new_times_must_be_timezone_aware(field: str) -> None:
    naive = datetime(2026, 10, 10, 3, 0)
    overrides: dict[str, Any] = {field: naive}
    if field == "revoked_at":
        overrides["status"] = "revoked"
    with pytest.raises(ValidationError):
        _dto(**overrides)


def test_an_unknown_next_action_or_connector_is_refused() -> None:
    for overrides in ({"next_action": "auto_fix"}, {"connector": "erp"}):
        with pytest.raises(ValidationError):
            _dto(**overrides)
