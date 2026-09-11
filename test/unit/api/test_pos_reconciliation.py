"""POS-04 action classification stays conservative and idempotent."""

from uuid import UUID

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.api.pos_reconciliation import (
    PosReconciliationConflict,
    PosReconciliationRequest,
    _classify_reconciliation,
    _validate_correction_rows,
)


def _request(**overrides) -> PosReconciliationRequest:
    value = {
        "store_id": "aaaaaaaa-1111-1111-1111-111111111111",
        "provider": "tossplace",
        "provider_event_id": "event-1",
        "operation_kind": "correction",
        "evidence_ref": "evidence://manual/1",
        "reason": "원천 확인 결과를 반영",
        "idempotency_key": "reconciliation:1",
        "rows": (
            {
                "original_sale_id": "11111111-1111-4111-8111-111111111111",
                "menu_id": "americano",
                "units_sold": 2,
                "business_date": "2026-09-10",
            },
        ),
    }
    value.update(overrides)
    return PosReconciliationRequest(**value)


def test_ready_event_is_a_durable_noop_even_if_replayed() -> None:
    result = _classify_reconciliation(
        event_status="ready",
        source_sale_ids={"11111111-1111-4111-8111-111111111111"},
        request=_request(),
    )

    assert result == "already_ready"


def test_pending_event_is_recorded_as_waiting_without_reprocessing() -> None:
    result = _classify_reconciliation(
        event_status="pending",
        source_sale_ids=set(),
        request=_request(rows=()),
    )

    assert result == "awaiting_review"

    with pytest.raises(PosReconciliationConflict, match="event_still_pending"):
        _classify_reconciliation(
            event_status="pending",
            source_sale_ids=set(),
            request=_request(),
        )


def test_quarantined_rows_require_explicit_correction_relation() -> None:
    original = UUID("11111111-1111-4111-8111-111111111111")
    rows = _validate_correction_rows(
        _request().rows,
        source_sale_ids={str(original)},
        operation_kind="correction",
    )

    assert rows[0].original_sale_id == original

    with pytest.raises(InvalidValue, match="original_sale_id"):
        _validate_correction_rows(
            _request(
                rows=(
                    {
                        "menu_id": "americano",
                        "units_sold": 2,
                        "business_date": "2026-09-10",
                    },
                )
            ).rows,
            source_sale_ids={str(original)},
            operation_kind="correction",
        )


def test_backfill_is_only_for_an_event_without_normalized_sales() -> None:
    request = _request(
        operation_kind="backfill",
        rows=(
            {
                "menu_id": "americano",
                "units_sold": 2,
                "business_date": "2026-09-10",
            },
        ),
    )

    assert (
        _classify_reconciliation(
            event_status="user_input_required",
            source_sale_ids=set(),
            request=request,
        )
        == "applied"
    )

    with pytest.raises(PosReconciliationConflict, match="backfill_requires_missing_rows"):
        _classify_reconciliation(
            event_status="user_input_required",
            source_sale_ids={"11111111-1111-4111-8111-111111111111"},
            request=request,
        )


def test_correction_cannot_rebind_a_row_from_another_event() -> None:
    with pytest.raises(ValueError, match="does not belong"):
        _validate_correction_rows(
            _request().rows,
            source_sale_ids={"22222222-2222-4222-8222-222222222222"},
            operation_kind="correction",
        )
