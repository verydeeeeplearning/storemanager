from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from src.application.use_cases.run_payroll import load_rate_set
from src.domain.interfaces.ports import Row, TenantScope


@dataclass(frozen=True)
class _Scope:
    tenant_id: str

    def apply(self, conn: Any) -> None:
        return None


class _Repo:
    def __init__(self, rows: list[Row]) -> None:
        self._rows = rows

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]:
        assert entity == "labor_rate_set"
        assert filter == {"effective_from": "2026-01-01"}
        return list(self._rows)

    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row:
        raise AssertionError("not used")


def _rate_row(*, row_id: str, tenant_id: object | None, pension_rate: float) -> Row:
    return {
        "id": row_id,
        "tenant_id": tenant_id,
        "effective_from": "2026-01-01",
        "pension_rate": pension_rate,
        "health_rate": 0.03,
        "employment_rate": 0.01,
        "overtime_premium": 0.5,
        "night_premium": 0.5,
        "holiday_premium": 0.5,
        "weekly_holiday_threshold_hours": 15,
        "daily_regular_hours": 8,
        "review_status": "approved",
    }


def test_load_rate_set_ignores_unrelated_tenant_rows_before_global_fallback():
    scope = _Scope("11111111-1111-1111-1111-111111111111")
    repo = _Repo(
        [
            _rate_row(
                row_id="00000000-0000-0000-0000-000000000001",
                tenant_id="22222222-2222-2222-2222-222222222222",
                pension_rate=0.99,
            ),
            _rate_row(
                row_id="ffffffff-ffff-ffff-ffff-ffffffffffff",
                tenant_id=None,
                pension_rate=0.05,
            ),
        ]
    )

    assert load_rate_set(effective_from="2026-01-01", repo=repo, scope=scope).pension_rate == 0.05


def test_load_rate_set_treats_uuid_tenant_id_as_scope_match():
    tenant_id = "11111111-1111-1111-1111-111111111111"
    scope = _Scope(tenant_id)
    repo = _Repo(
        [
            _rate_row(
                row_id="ffffffff-ffff-ffff-ffff-ffffffffffff",
                tenant_id=None,
                pension_rate=0.05,
            ),
            _rate_row(
                row_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                tenant_id=UUID(tenant_id),
                pension_rate=0.07,
            ),
        ]
    )

    assert load_rate_set(effective_from="2026-01-01", repo=repo, scope=scope).pension_rate == 0.07


def test_load_rate_set_rejects_unapproved_rows():
    scope = _Scope("11111111-1111-1111-1111-111111111111")
    row = _rate_row(
        row_id="ffffffff-ffff-ffff-ffff-ffffffffffff",
        tenant_id=None,
        pension_rate=0.05,
    )
    row["review_status"] = "draft"

    from src.domain.errors import InsufficientInputError

    try:
        load_rate_set(effective_from="2026-01-01", repo=_Repo([row]), scope=scope)
    except InsufficientInputError:
        pass
    else:
        raise AssertionError("draft rate set must fail closed")
