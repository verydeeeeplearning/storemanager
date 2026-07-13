"""PEO-02/LAB-01/AutomationInbox product API vertical slice on real PostgreSQL."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operations import PostgresOperationsService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-3333-3333-3333-333333333333"
_OWNER = "owner-a"
_MANAGER = "manager-a"
_MANAGER_A2 = "manager-a2"
_STAFF = "staff-a"
_OTHER_STAFF = "staff-a-other"
_AUDITOR = "auditor-a"
_HQ = "hq-a"
_TENANT_B_MANAGER = "manager-b"


class _MutableClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES "
        "(%s, %s, 'A1'), (%s, %s, 'A2'), (%s, %s, 'B1')",
        (DB_STORE_A, DB_TENANT_A, _STORE_A2, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _MANAGER_A2, _STORE_A2, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _OTHER_STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_A, _HQ, None, "hq_admin"),
        (DB_TENANT_B, _TENANT_B_MANAGER, DB_STORE_B, "store_manager"),
    )
    for tenant_id, user_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s, %s, %s, %s, %s, 'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )
    pg_admin.execute(
        "INSERT INTO labor_rate_set("
        "id, tenant_id, effective_from, pension_rate, health_rate, employment_rate, "
        "long_term_care_rate, minimum_wage_hourly, annual_leave_min_attendance_rate, "
        "severance_min_service_days, effective_to, source_url, source_sha256, "
        "approval_file_sha256, review_target_sha256, reviewer_credential_ref, reviewer_key_id, "
        "review_status, reviewed_by, reviewed_at) VALUES "
        "(%s, NULL, '2026-01-01', 0.05, 0.03, 0.01, 0.005, 9000, 0.8, 365, "
        "'2026-12-31', 'https://example.test/lab01-review', repeat('a', 64), "
        "repeat('b', 64), repeat('c', 64), 'firm:123', 'labor-reviewer-test', "
        "'approved', 'test-reviewer', now())",
        (str(uuid4()),),
    )
    pg_admin.execute(
        "INSERT INTO holiday_calendar(id, tenant_id, calendar_date, kind, source_url, "
        "source_sha256, approval_file_sha256, review_target_sha256, "
        "reviewer_credential_ref, reviewer_key_id, review_status, reviewed_by, reviewed_at) "
        "VALUES (%s, NULL, %s, 'laborers_day', 'https://example.test/lab01-review', "
        "repeat('a', 64), repeat('b', 64), repeat('c', 64), 'firm:123', "
        "'labor-reviewer-test', "
        "'approved', 'test-reviewer', now())",
        (str(uuid4()), date(2026, 5, 1)),
    )


@pytest.fixture
def client_and_service(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "manager-a2": ProductIdentity(DB_TENANT_A, _MANAGER_A2, "store_manager", _STORE_A2),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "hq": ProductIdentity(DB_TENANT_A, _HQ, "hq_admin"),
        "tenant-b": ProductIdentity(DB_TENANT_B, _TENANT_B_MANAGER, "store_manager", DB_STORE_B),
    }
    clock = _MutableClock(datetime(2026, 6, 25, 10, 0, tzinfo=UTC))
    service = PostgresOperationsService(app_conn_factory, now=clock)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        operations_service=service,
    )
    return TestClient(app), service, clock


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _attendance_payload(*, staff_id: str = _STAFF, session_id: str = "session-1"):
    return {
        "storeId": DB_STORE_A,
        "sessionId": session_id,
        "staffId": staff_id,
        "workDate": "2026-06-25",
        "plannedStart": "2026-06-25T10:00:00",
        "plannedEnd": "2026-06-25T18:00:00",
        "actualIn": "2026-06-25T10:00:00",
        "actualOut": "2026-06-25T18:00:00",
        "breakMinutes": 0,
        "source": "self_report",
    }


def test_employee_operations_happy_path_persists_and_queries(client_and_service, pg_admin):
    client, service, _ = client_and_service

    attendance = client.post(
        "/v1/attendance/sessions",
        headers=_auth("owner"),
        json=_attendance_payload(),
    )
    assert attendance.status_code == 201
    assert attendance.json()["record"]["status"] == "on_time"

    attendance_list = client.get(
        "/v1/attendance",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A, "month": "2026-06"},
    )
    assert attendance_list.status_code == 200
    assert [item["staff_id"] for item in attendance_list.json()["items"]] == [_STAFF]

    task = client.post(
        "/v1/staff-tasks",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "assigneeId": _STAFF,
            "title": "마감 체크리스트 완료",
            "dueAt": "2026-06-25T22:00:00",
        },
    )
    assert task.status_code == 201
    assert task.json()["item"]["status"] == "todo"

    tasks = client.get(
        "/v1/staff-tasks",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
    )
    assert tasks.status_code == 200
    assert [item["title"] for item in tasks.json()["items"]] == ["마감 체크리스트 완료"]

    payroll = client.post(
        "/v1/labor/payslips",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "staffId": _STAFF,
            "month": "2026-06",
            "hourlyWage": 10000,
            "rateSetRef": "2026-01-01",
        },
    )
    assert payroll.status_code == 201
    assert payroll.json()["item"]["gross"] == 80000
    assert payroll.json()["item"]["net"] == 72400
    assert payroll.json()["item"]["external_effect"] is False

    payroll_replay = client.post(
        "/v1/labor/payslips",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "staffId": _STAFF,
            "month": "2026-06",
            "hourlyWage": 10000,
            "rateSetRef": "2026-01-01",
        },
    )
    assert payroll_replay.status_code == 409

    payslips = client.get(
        "/v1/labor/payslips",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A, "month": "2026-06"},
    )
    assert payslips.status_code == 200
    assert payslips.json()["items"][0]["staff_id"] == _STAFF
    assert payslips.json()["items"][0]["store_id"] == DB_STORE_A

    service.enqueue_automation(
        automation_id="daily-attendance",
        run_id="run-1",
        scope=GucTenantScope(DB_TENANT_A),
        store_id=DB_STORE_A,
        summary_ref="result://attendance/run-1",
    )
    service.enqueue_automation(
        automation_id="daily-attendance",
        run_id="run-1",
        scope=GucTenantScope(DB_TENANT_A),
        store_id=DB_STORE_A,
        summary_ref="result://attendance/run-1",
    )
    inbox = client.get(
        "/v1/automation-inbox",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
    )
    assert inbox.status_code == 200
    assert [item["run_id"] for item in inbox.json()["items"]] == ["run-1"]

    assert pg_admin.execute("SELECT count(*) FROM work_sessions").fetchone()["count"] == 1
    assert pg_admin.execute("SELECT count(*) FROM attendance_records").fetchone()["count"] == 1
    assert pg_admin.execute("SELECT count(*) FROM staff_tasks").fetchone()["count"] == 1
    assert pg_admin.execute("SELECT count(*) FROM payslips").fetchone()["count"] == 1
    assert pg_admin.execute("SELECT count(*) FROM automation_inbox").fetchone()["count"] == 1


def test_employee_operations_enforces_role_store_and_self_scope(client_and_service):
    client, _, _ = client_and_service

    staff_manual_attendance = client.post(
        "/v1/attendance/sessions",
        headers=_auth("staff"),
        json=_attendance_payload(),
    )
    assert staff_manual_attendance.status_code == 403

    auditor_write = client.post(
        "/v1/staff-tasks",
        headers=_auth("auditor"),
        json={"storeId": DB_STORE_A, "assigneeId": _STAFF, "title": "금지"},
    )
    assert auditor_write.status_code == 403

    cross_store = client.get(
        "/v1/staff-tasks",
        headers=_auth("manager"),
        params={"storeId": _STORE_A2},
    )
    assert cross_store.status_code == 403

    cross_tenant = client.get(
        "/v1/attendance",
        headers=_auth("tenant-b"),
        params={"storeId": DB_STORE_A, "month": "2026-06"},
    )
    assert cross_tenant.status_code == 403

    staff_inbox = client.get(
        "/v1/automation-inbox",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
    )
    assert staff_inbox.status_code == 403


def test_staff_can_complete_only_own_store_task(client_and_service):
    client, _, _ = client_and_service
    own_task = client.post(
        "/v1/staff-tasks",
        headers=_auth("owner"),
        json={"storeId": DB_STORE_A, "assigneeId": _STAFF, "title": "오픈 체크"},
    )
    other_task = client.post(
        "/v1/staff-tasks",
        headers=_auth("owner"),
        json={"storeId": DB_STORE_A, "assigneeId": _OTHER_STAFF, "title": "마감 체크"},
    )
    assert own_task.status_code == other_task.status_code == 201

    completed = client.patch(
        f"/v1/staff-tasks/{own_task.json()['item']['id']}",
        headers=_auth("staff"),
        json={"status": "done"},
    )
    assert completed.status_code == 200
    assert completed.json()["item"]["status"] == "done"

    other_staff_task = client.patch(
        f"/v1/staff-tasks/{other_task.json()['item']['id']}",
        headers=_auth("staff"),
        json={"status": "done"},
    )
    assert other_staff_task.status_code == 403
    auditor = client.patch(
        f"/v1/staff-tasks/{own_task.json()['item']['id']}",
        headers=_auth("auditor"),
        json={"status": "todo"},
    )
    assert auditor.status_code == 403


def test_invalid_attendance_rolls_back_whole_session(client_and_service, pg_admin):
    client, _, _ = client_and_service
    payload = _attendance_payload(session_id="early-without-reason")
    payload["actualOut"] = "2026-06-25T16:00:00"

    response = client.post("/v1/attendance/sessions", headers=_auth("owner"), json=payload)

    assert response.status_code == 422
    assert pg_admin.execute("SELECT count(*) FROM work_sessions").fetchone()["count"] == 0
    assert pg_admin.execute("SELECT count(*) FROM attendance_records").fetchone()["count"] == 0


def test_staff_clock_lifecycle_is_durable_and_classifies_only_at_clock_out(
    client_and_service, pg_admin
):
    client, _, clock = client_and_service
    pg_admin.execute(
        "INSERT INTO shifts("
        "id, tenant_id, store_id, shift_id, staff_id, start_at, end_at, status) "
        "VALUES (%s,%s,%s,'shift-1',%s,%s,%s,'committed')",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _STAFF,
            datetime(2026, 6, 25, 10, 0, tzinfo=UTC),
            datetime(2026, 6, 25, 18, 0, tzinfo=UTC),
        ),
    )

    clocked_in = client.post(
        "/v1/attendance/clock-in",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A},
    )

    assert clocked_in.status_code == 201
    assert clocked_in.json()["session"]["state"] == "clocked_in"
    assert clocked_in.json()["session"]["planned_start"] == "2026-06-25T10:00:00Z"
    assert pg_admin.execute("SELECT count(*) FROM work_sessions").fetchone()["count"] == 1
    assert pg_admin.execute("SELECT count(*) FROM attendance_records").fetchone()["count"] == 0

    duplicate_day = client.post(
        "/v1/attendance/clock-in",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A},
    )
    assert duplicate_day.status_code == 409

    clock.current = datetime(2026, 6, 26, 10, 0, tzinfo=UTC)
    duplicate_active = client.post(
        "/v1/attendance/clock-in",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A},
    )
    assert duplicate_active.status_code == 409
    carried_active = client.get(
        "/v1/attendance/today",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
    )
    assert carried_active.status_code == 200
    assert carried_active.json()["session"]["state"] == "clocked_in"
    assert carried_active.json()["session"]["work_date"] == "2026-06-25"

    clock.current = datetime(2026, 6, 25, 10, 1, tzinfo=UTC)
    today = client.get(
        "/v1/attendance/today",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
    )
    assert today.status_code == 200
    assert today.json()["session"]["state"] == "clocked_in"
    assert today.json()["session"]["attendance"] is None

    clock.current = datetime(2026, 6, 25, 18, 0, tzinfo=UTC)
    clocked_out = client.post(
        "/v1/attendance/clock-out",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A, "breakMinutes": 0},
    )
    assert clocked_out.status_code == 200
    assert clocked_out.json()["session"]["state"] == "clocked_out"
    assert clocked_out.json()["session"]["attendance"]["status"] == "on_time"
    assert pg_admin.execute("SELECT count(*) FROM attendance_records").fetchone()["count"] == 1

    duplicate_out = client.post(
        "/v1/attendance/clock-out",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A},
    )
    # The clock-out happened after midnight in Seoul; move back to the
    # original Korean work day to exercise its same-day uniqueness constraint.
    clock.current = datetime(2026, 6, 25, 10, 0, tzinfo=UTC)
    duplicate_finalized_day = client.post(
        "/v1/attendance/clock-in",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A},
    )
    assert duplicate_out.status_code == 409
    assert duplicate_finalized_day.status_code == 409


def test_clock_uses_korea_business_date_at_the_utc_day_boundary(client_and_service):
    client, _, clock = client_and_service
    # 15:30 UTC is 00:30 on the following day in Seoul.  A UTC `.date()`
    # would incorrectly store the previous work day and hide the session from
    # the Korean "today" view.
    clock.current = datetime(2026, 6, 25, 15, 30, tzinfo=UTC)

    clocked_in = client.post(
        "/v1/attendance/clock-in",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A},
    )
    assert clocked_in.status_code == 201
    assert clocked_in.json()["session"]["work_date"] == "2026-06-26"

    today = client.get(
        "/v1/attendance/today",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
    )
    assert today.status_code == 200
    assert today.json()["session"]["work_date"] == "2026-06-26"


def test_clock_out_requires_early_leave_reason_and_rolls_back_until_supplied(
    client_and_service, pg_admin
):
    client, _, clock = client_and_service
    pg_admin.execute(
        "INSERT INTO shifts("
        "id, tenant_id, store_id, shift_id, staff_id, start_at, end_at, status) "
        "VALUES (%s,%s,%s,'shift-early',%s,%s,%s,'committed')",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _STAFF,
            datetime(2026, 6, 25, 10, 0, tzinfo=UTC),
            datetime(2026, 6, 25, 18, 0, tzinfo=UTC),
        ),
    )
    assert (
        client.post(
            "/v1/attendance/clock-in",
            headers=_auth("staff"),
            json={"storeId": DB_STORE_A},
        ).status_code
        == 201
    )

    clock.current = datetime(2026, 6, 25, 16, 0, tzinfo=UTC)
    missing_reason = client.post(
        "/v1/attendance/clock-out",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A},
    )
    assert missing_reason.status_code == 422
    stored = pg_admin.execute(
        "SELECT actual_out FROM work_sessions WHERE source='clock'"
    ).fetchone()
    assert stored["actual_out"] is None
    assert pg_admin.execute("SELECT count(*) FROM attendance_records").fetchone()["count"] == 0

    finalized = client.post(
        "/v1/attendance/clock-out",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A, "earlyLeaveReason": "병원 예약"},
    )
    assert finalized.status_code == 200
    attendance = finalized.json()["session"]["attendance"]
    assert attendance["status"] == "early_leave"
    assert attendance["early_leave_reason"] == "병원 예약"


def test_clock_in_rejects_cross_store_cross_user_and_ambiguous_schedule(
    client_and_service, pg_admin
):
    client, _, _ = client_and_service
    pg_admin.execute(
        "INSERT INTO tenant_memberships("
        "id, tenant_id, user_id, store_id, role, status) "
        "VALUES (%s,%s,%s,%s,'staff','active')",
        (str(uuid4()), DB_TENANT_A, _STAFF, _STORE_A2),
    )

    cross_store = client.post(
        "/v1/attendance/clock-in",
        headers=_auth("staff"),
        json={"storeId": _STORE_A2},
    )
    cross_user_field = client.post(
        "/v1/attendance/clock-in",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A, "staffId": _OTHER_STAFF},
    )
    manager_clock = client.post(
        "/v1/attendance/clock-in",
        headers=_auth("manager"),
        json={"storeId": DB_STORE_A},
    )
    assert cross_store.status_code == 403
    assert cross_user_field.status_code == 422
    assert manager_clock.status_code == 403

    for suffix, start_hour in (("a", 9), ("b", 14)):
        pg_admin.execute(
            "INSERT INTO shifts("
            "id, tenant_id, store_id, shift_id, staff_id, start_at, end_at, status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'committed')",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                f"shift-{suffix}",
                _STAFF,
                datetime(2026, 6, 25, start_hour, 0, tzinfo=UTC),
                datetime(2026, 6, 25, start_hour + 4, 0, tzinfo=UTC),
            ),
        )
    ambiguous = client.post(
        "/v1/attendance/clock-in",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A},
    )
    assert ambiguous.status_code == 409
    assert pg_admin.execute("SELECT count(*) FROM work_sessions").fetchone()["count"] == 0
