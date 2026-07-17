from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Never

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.api.operations import PostgresOperationsService

pytestmark = pytest.mark.security

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0054_f04_attendance_corrections.sql"
)


def _no_database() -> Never:
    raise AssertionError("authorization must fail before opening a database connection")


def test_correction_tables_force_rls_and_are_append_only() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")

    for table in ("attendance_corrections", "attendance_correction_events"):
        assert table in sql
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in sql
    assert "BEFORE UPDATE OR DELETE ON attendance_corrections" in sql
    assert "BEFORE UPDATE OR DELETE ON attendance_correction_events" in sql
    assert "REVOKE UPDATE,DELETE,TRUNCATE" in sql
    assert "approval_contract = 'A2'" in sql
    assert "FOREIGN KEY (tenant_id, store_id, original_attendance_id)" in sql
    for event_type, resulting_state in (
        ("requested", "pending"),
        ("approved", "approved"),
        ("rejected", "rejected"),
        ("withdrawn", "withdrawn"),
        ("disputed", "disputed"),
    ):
        assert f"event_type = '{event_type}' AND resulting_state = '{resulting_state}'" in sql
    assert "A2 attendance correction requires maker-checker review" in sql
    assert "only the employee subject may dispute a correction" in sql


def test_staff_cannot_create_a_correction_for_another_subject() -> None:
    service = PostgresOperationsService(_no_database)
    identity = ProductIdentity("tenant-a", "staff-a", "staff", "store-a")

    with pytest.raises(PermissionDenied, match="only for themselves"):
        service.create_attendance_correction(
            identity,
            store_id="store-a",
            staff_id="staff-b",
            original_attendance_id="record-a",
            proposed_change={"break_minutes": 30},
            reason="수정 요청",
            evidence_refs=(),
            idempotency_key="correction-1",
        )


def test_staff_cannot_open_owner_exception_or_payroll_close_views() -> None:
    service = PostgresOperationsService(_no_database)
    identity = ProductIdentity("tenant-a", "staff-a", "staff", "store-a")

    with pytest.raises(PermissionDenied):
        service.get_attendance_exceptions(
            identity,
            store_id="store-a",
            date_from=date(2026, 6, 1),
            date_to=date(2026, 6, 30),
        )
    with pytest.raises(PermissionDenied):
        service.get_payroll_close(identity, store_id="store-a", month="2026-06")


def test_existing_correction_status_read_is_staff_subject_scoped() -> None:
    api = (
        Path(__file__).resolve().parents[2]
        / "src/infrastructure/api/operations.py"
    ).read_text(encoding="utf-8")
    read_path = api.split("def get_attendance_correction(", 1)[1].split(
        "def decide_attendance_correction(", 1
    )[0]

    assert 'identity.role == "staff"' in read_path
    assert 'correction["staff_id"] != identity.actor_id' in read_path
    assert "staff may read only their own corrections" in read_path
