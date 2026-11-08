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


def _attendance_payload(
    *,
    staff_id: str = _STAFF,
    session_id: str = "session-1",
    work_date: str = "2026-06-25",
):
    """근무 하루치 payload. `work_date` 를 바꾸면 시각들이 함께 따라간다."""

    return {
        "storeId": DB_STORE_A,
        "sessionId": session_id,
        "staffId": staff_id,
        "workDate": work_date,
        "plannedStart": f"{work_date}T10:00:00",
        "plannedEnd": f"{work_date}T18:00:00",
        "actualIn": f"{work_date}T10:00:00",
        "actualOut": f"{work_date}T18:00:00",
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
    # 독립 전문가 검수 번들이 없으면 금액은 숨긴다. 초안은 저장되고 외부 효과는 없다.
    assert payroll.json()["item"]["gross"] is None
    assert payroll.json()["item"]["net"] is None
    assert payroll.json()["item"]["amounts_hidden"] is True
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


def test_daily_status_projects_live_and_user_input_evidence_without_normal_alerts(
    client_and_service, pg_admin
):
    client, _, _ = client_and_service
    task_id, attendance_id, check_id = (str(uuid4()) for _ in range(3))
    pg_admin.execute(
        "INSERT INTO staff_tasks("
        "id, tenant_id, store_id, assignee_id, title, status, evidence_ref, due_at) "
        "VALUES (%s,%s,%s,%s,'마감 체크','done','object://proof',%s)",
        (
            task_id,
            DB_TENANT_A,
            DB_STORE_A,
            _STAFF,
            datetime(2026, 6, 25, 12, 0, tzinfo=UTC),
        ),
    )
    pg_admin.execute(
        "INSERT INTO work_sessions("
        "id, tenant_id, store_id, session_id, staff_id, work_date, actual_in, "
        "actual_out, source) VALUES (%s,%s,%s,'clock:daily',%s,%s,%s,%s,'clock')",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _STAFF,
            date(2026, 6, 25),
            datetime(2026, 6, 25, 1, 0, tzinfo=UTC),
            datetime(2026, 6, 25, 9, 0, tzinfo=UTC),
        ),
    )
    pg_admin.execute(
        "INSERT INTO attendance_records("
        "id, tenant_id, store_id, work_date, staff_id, status) "
        "VALUES (%s,%s,%s,%s,%s,'on_time')",
        (attendance_id, DB_TENANT_A, DB_STORE_A, date(2026, 6, 25), _STAFF),
    )
    pg_admin.execute(
        "INSERT INTO manual_checks("
        "id, tenant_id, store_id, manual_id, submitted_by, captured_at, received_at, status) "
        "VALUES (%s,%s,%s,'close-kitchen',%s,%s,%s,'received')",
        (
            check_id,
            DB_TENANT_A,
            DB_STORE_A,
            str(uuid4()),
            datetime(2026, 6, 25, 3, 0, tzinfo=UTC),
            datetime(2026, 6, 25, 9, 58, tzinfo=UTC),
        ),
    )

    response = client.get(
        "/v1/operations/daily-status",
        headers=_auth("owner"),
        params={"store_id": DB_STORE_A, "date": "2026-06-25"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["primary_capability_id"] == "exe01"
    assert body["contributing_capability_refs"] == ["peo02"]
    assert body["delivery_evidence_level"] == "LOCAL_INTEGRATED"
    assert body["effect_capability"] == "READ_ONLY"
    assert body["data_source_mode"] == "MIXED"
    assert {item["source_mode"] for item in body["source_evidence"]} == {
        "LIVE",
        "USER_INPUT",
    }
    evidence_by_ref = {item["source_ref"]: item for item in body["source_evidence"]}
    task_evidence = evidence_by_ref[f"state:staff_tasks:{task_id}"]
    attendance_evidence = evidence_by_ref[f"state:attendance_records:{attendance_id}"]
    manual_evidence = evidence_by_ref[f"state:manual_checks:{check_id}"]
    assert task_evidence["freshness"]["is_stale"] is True
    assert task_evidence["freshness"]["missing_fields"] == ["source_observed_at"]
    assert attendance_evidence["observed_at"] == "2026-06-25T09:00:00Z"
    assert attendance_evidence["freshness"]["is_stale"] is True
    assert manual_evidence["observed_at"] == "2026-06-25T09:58:00Z"
    assert manual_evidence["freshness"]["is_stale"] is False
    assert body["data"]["tasks"][0]["id"] == task_id
    assert body["data"]["attendance"][0]["source_mode"] == "LIVE"
    assert body["data"]["manual_checks"][0]["id"] == check_id
    assert body["data"]["owner_exceptions"] == []
    assert body["data"]["manager_notification_required"] is False
    assert pg_admin.execute("SELECT count(*) FROM notification_deliveries").fetchone()["count"] == 0
    assert pg_admin.execute("SELECT count(*) FROM automation_inbox").fetchone()["count"] == 0


def test_daily_status_keeps_record_missing_distinct_from_confirmed_absence(
    client_and_service, pg_admin
):
    client, _, _ = client_and_service
    pg_admin.execute(
        "INSERT INTO attendance_records("
        "id, tenant_id, store_id, work_date, staff_id, status) VALUES "
        "(%s,%s,%s,%s,%s,'record_missing'), "
        "(%s,%s,%s,%s,%s,'confirmed_absence')",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            date(2026, 6, 25),
            _STAFF,
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            date(2026, 6, 25),
            _OTHER_STAFF,
        ),
    )

    response = client.get(
        "/v1/operations/daily-status",
        headers=_auth("manager"),
        params={"store_id": DB_STORE_A, "date": "2026-06-25"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert {item["status"] for item in data["attendance"]} == {
        "record_missing",
        "confirmed_absence",
    }
    assert {item["kind"] for item in data["owner_exceptions"]} == {
        "attendance_record_missing",
        "attendance_confirmed_absence",
    }
    assert all(item["status"] != "absent" for item in data["attendance"])


@pytest.mark.security
def test_daily_status_enforces_store_tenant_and_staff_self_scope(client_and_service, pg_admin):
    client, _, _ = client_and_service
    for assignee in (_STAFF, _OTHER_STAFF):
        pg_admin.execute(
            "INSERT INTO staff_tasks("
            "id, tenant_id, store_id, assignee_id, title, due_at) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                assignee,
                f"task-{assignee}",
                datetime(2026, 6, 25, 12, 0, tzinfo=UTC),
            ),
        )

    own = client.get(
        "/v1/operations/daily-status",
        headers=_auth("staff"),
        params={"store_id": DB_STORE_A, "date": "2026-06-25"},
    )
    wrong_store = client.get(
        "/v1/operations/daily-status",
        headers=_auth("manager"),
        params={"store_id": _STORE_A2, "date": "2026-06-25"},
    )
    cross_tenant = client.get(
        "/v1/operations/daily-status",
        headers=_auth("tenant-b"),
        params={"store_id": DB_STORE_A, "date": "2026-06-25"},
    )

    assert own.status_code == 200
    assert [item["assignee_id"] for item in own.json()["data"]["tasks"]] == [_STAFF]
    assert wrong_store.status_code == 403
    assert cross_tenant.status_code == 403


def test_f04_correction_dispute_and_payroll_close_remain_review_only(client_and_service, pg_admin):
    client, _, _ = client_and_service
    attendance = client.post(
        "/v1/attendance/sessions",
        headers=_auth("owner"),
        json={
            **_attendance_payload(),
            "actualIn": "2026-06-25T10:12:00",
            "actualOut": "2026-06-25T18:00:00",
        },
    )
    assert attendance.status_code == 201
    record = pg_admin.execute(
        "SELECT id,status FROM attendance_records WHERE tenant_id=%s AND store_id=%s "
        "AND staff_id=%s AND work_date=%s",
        (DB_TENANT_A, DB_STORE_A, _STAFF, date(2026, 6, 25)),
    ).fetchone()
    assert record["status"] == "late"

    exception_view = client.get(
        "/v1/attendance/exceptions",
        headers=_auth("manager"),
        params={
            "store_id": DB_STORE_A,
            "date_from": "2026-06-25",
            "date_to": "2026-06-25",
        },
    )
    assert exception_view.status_code == 200
    assert exception_view.json()["data"]["exceptions"][0]["status"] == "late"
    assert exception_view.json()["data"]["normal_records_folded"] is True

    request_body = {
        "storeId": DB_STORE_A,
        "staffId": _STAFF,
        "originalAttendanceId": str(record["id"]),
        "proposedChange": {"actualIn": "2026-06-25T10:00:00+00:00"},
        "reason": "단말기 시각 오류 수정 요청",
        "evidenceRefs": ["evidence:clock-photo:1"],
        "idempotencyKey": "attendance-correction-1",
    }
    created = client.post("/v1/attendance/corrections", headers=_auth("staff"), json=request_body)
    replay = client.post("/v1/attendance/corrections", headers=_auth("staff"), json=request_body)
    assert created.status_code == replay.status_code == 201
    assert created.json()["id"] == replay.json()["id"]
    assert created.json()["approval_contract"] == "A2"
    assert created.json()["state"] == "pending"

    correction_id = created.json()["id"]
    manager_case = pg_admin.execute(
        "SELECT feature_id,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"attendance-correction:{correction_id}"),
    ).fetchone()
    assert manager_case is not None
    assert manager_case["feature_id"] == "F04"
    assert manager_case["lifecycle"] == "detected"
    assert manager_case["approval_refs"] == []
    assert manager_case["outbox_refs"] == []
    assert manager_case["receipt_refs"] == []
    detail = client.get(f"/v1/attendance/corrections/{correction_id}", headers=_auth("staff"))
    assert detail.status_code == 200
    assert detail.json()["data"]["original_record"]["status"] == "late"
    assert detail.json()["data"]["correction"]["proposed_change"] == {
        "actual_in": "2026-06-25T10:00:00Z"
    }
    assert len(detail.json()["source_evidence"]) == 2

    approved = client.post(
        f"/v1/attendance/corrections/{correction_id}/decision",
        headers=_auth("manager"),
        json={
            "expectedVersion": 1,
            "expectedPreviewHash": created.json()["preview_hash"],
            "decision": "approve",
            "reason": "증빙과 원기록 확인",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["state"] == "approved"
    assert approved.json()["events"][-1]["decision_ref"].startswith("a2:")
    assert (
        pg_admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"attendance-correction:{correction_id}"),
        ).fetchone()["lifecycle"]
        == "resolved"
    )

    disputed = client.post(
        f"/v1/attendance/corrections/{correction_id}/dispute",
        headers=_auth("staff"),
        json={
            "expectedVersion": 2,
            "reason": "수정 시각에 이의가 있습니다",
            "evidenceRefs": ["evidence:device-log:2"],
        },
    )
    assert disputed.status_code == 200
    assert disputed.json()["state"] == "disputed"
    assert (
        pg_admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"attendance-correction:{correction_id}"),
        ).fetchone()["lifecycle"]
        == "assessing"
    )
    assert (
        pg_admin.execute(
            "SELECT status FROM attendance_records WHERE id=%s", (str(record["id"]),)
        ).fetchone()["status"]
        == "late"
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) FROM attendance_correction_events WHERE correction_id=%s",
            (correction_id,),
        ).fetchone()["count"]
        == 3
    )

    close = client.get(
        "/v1/labor/close",
        headers=_auth("owner"),
        params={"store_id": DB_STORE_A, "month": "2026-06"},
    )
    assert close.status_code == 200
    payload = close.json()
    assert payload["effect_capability"] == "BLOCKED"
    assert payload["data"]["expert_readiness"]["independent_expert_signoff"] is False
    assert correction_id in payload["data"]["unresolved_refs"]
    assert payload["data"]["payment_or_filing_performed"] is False


@pytest.mark.security
def test_f04_manager_views_and_subject_corrections_are_scoped(client_and_service, pg_admin):
    client, _, _ = client_and_service
    record_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO attendance_records("
        "id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'record_missing')",
        (record_id, DB_TENANT_A, DB_STORE_A, date(2026, 6, 25), _OTHER_STAFF),
    )

    cross_subject = client.post(
        "/v1/attendance/corrections",
        headers=_auth("staff"),
        json={
            "storeId": DB_STORE_A,
            "staffId": _OTHER_STAFF,
            "originalAttendanceId": record_id,
            "proposedChange": {
                "status": "confirmed_absence",
                "absenceReason": "직원 확인 필요",
            },
            "reason": "대리 수정",
            "idempotencyKey": "cross-subject-correction",
        },
    )
    staff_close = client.get(
        "/v1/labor/close",
        headers=_auth("staff"),
        params={"store_id": DB_STORE_A, "month": "2026-06"},
    )
    wrong_store = client.get(
        "/v1/attendance/exceptions",
        headers=_auth("manager"),
        params={
            "store_id": _STORE_A2,
            "date_from": "2026-06-25",
            "date_to": "2026-06-25",
        },
    )

    assert cross_subject.status_code == 403
    assert staff_close.status_code == 403
    assert wrong_store.status_code == 403


class TestTheDateWindowActuallySelects:
    """🔴 날짜 필터가 **실제로 답을 가르는가** (2026-08-24).

    이 파일의 근태 조회는 전부 `month=2026-06` 하나로만 물었고, 씨앗도 6월 하나뿐이었다.
    그러면 *"그 달의 기록"* 과 *"그 매장의 전체 기록"* 이 같은 값이라 **필터가 통째로
    빠져도 아무도 모른다.**

    🔒 추측이 아니라 실측이다 — `AND work_date >= %s AND work_date < %s` 를 항상 참인
    절로 바꿔 관련 스위트를 돌렸더니 **151건 전부 초록**이었다. 예외목록의
    `BETWEEN %s AND %s` 도 마찬가지였다. (같은 뮤테이션에서 급여명세의 `month=%s` 는
    1건이 잡았다 — 그쪽은 이미 덮여 있었다.)

    ⚠️ 이 레포가 오늘 닫은 KST 경계 결함 여덟 자리가 전부 *"어느 날짜를 묻는가"* 의
       문제였다. 그 수리들이 의미를 가지려면 **날짜를 묻는 것이 답을 가른다는 사실**이
       먼저 고정돼 있어야 한다.
    """

    #: 근태를 심는 두 달. 5월을 고른 이유 = 시계(2026-06-25)보다 과거라 미래 검증에 걸리지 않는다.
    JUNE = "2026-06-25"
    MAY = "2026-05-20"

    def _record(self, client, work_date: str, *, session_id: str, late: bool = False) -> None:
        payload = _attendance_payload(session_id=session_id, work_date=work_date)
        if late:
            payload["actualIn"] = f"{work_date}T10:12:00"
        response = client.post("/v1/attendance/sessions", headers=_auth("owner"), json=payload)
        assert response.status_code == 201, response.text

    def _dates(self, response) -> list[str]:
        assert response.status_code == 200, response.text
        return [item["work_date"] for item in response.json()["items"]]

    def test_the_month_filter_returns_only_that_month(self, client_and_service, pg_admin):
        client, _, _ = client_and_service
        self._record(client, self.JUNE, session_id="win-june")
        self._record(client, self.MAY, session_id="win-may")

        june = client.get(
            "/v1/attendance",
            headers=_auth("manager"),
            params={"storeId": DB_STORE_A, "month": "2026-06"},
        )
        may = client.get(
            "/v1/attendance",
            headers=_auth("manager"),
            params={"storeId": DB_STORE_A, "month": "2026-05"},
        )

        assert self._dates(june) == ["2026-06-25"], (
            "6월을 물었는데 다른 달 기록이 섞여 왔다 — `month` 가 질의에서 무시되고 있다."
        )
        # 🔒 반대 방향도 본다. 한쪽만 보면 *"항상 6월만 돌려준다"* 는 구현도 통과한다.
        assert self._dates(may) == ["2026-05-20"]

    def test_the_exception_range_returns_only_that_window(self, client_and_service, pg_admin):
        client, _, _ = client_and_service
        self._record(client, self.JUNE, session_id="exc-june", late=True)
        self._record(client, self.MAY, session_id="exc-may", late=True)

        response = client.get(
            "/v1/attendance/exceptions",
            headers=_auth("manager"),
            params={
                "store_id": DB_STORE_A,
                "date_from": "2026-06-01",
                "date_to": "2026-06-30",
            },
        )

        assert response.status_code == 200, response.text
        dates = [item["work_date"] for item in response.json()["data"]["exceptions"]]
        assert dates == ["2026-06-25"], (
            "6월 창을 물었는데 5월 예외가 섞여 왔다 — `BETWEEN` 이 무시되고 있다. "
            "점주가 이번 달 근태 예외라고 믿고 보는 목록에 지난 달이 얹힌다."
        )

        # 🔒 반대 창도 본다. 한쪽만 보면 *"항상 6월만 돌려준다"* 는 구현도 통과한다.
        may = client.get(
            "/v1/attendance/exceptions",
            headers=_auth("manager"),
            params={
                "store_id": DB_STORE_A,
                "date_from": "2026-05-01",
                "date_to": "2026-05-31",
            },
        )
        assert [i["work_date"] for i in may.json()["data"]["exceptions"]] == ["2026-05-20"]


class TestDailyStatusShowsOnlyThatDay:
    """🔴 "오늘의 현황" 세 축이 **전부** 날짜를 무시하고 있었다 (2026-08-24).

    `/v1/operations/daily-status` 는 세 질의를 합쳐 한 화면을 만든다:

        staff_tasks       AND (due_at AT TIME ZONE 'Asia/Seoul')::date=%s
        attendance_records AND attendance.work_date=%s
        manual_checks     AND (captured_at AT TIME ZONE 'Asia/Seoul')::date=%s

    셋을 각각 항상 참인 절로 바꿔 관련 스위트를 돌렸더니 **셋 다 38건 전부 초록**이었다.
    씨앗이 2026-06-25 하루뿐이라 *"그 날의 것"* 과 *"그 매장의 전부"* 가 같은 값이었다.

    🔒 **점주 화면으로 옮기면**: 이 화면은 *"오늘 할 일 · 오늘 출근 · 오늘 점검"* 이다.
       날짜가 무시되면 지난 주 완료한 업무와 지난 달 출근이 오늘 목록에 얹히는데,
       화면은 정상으로 렌더되고 **숫자만 조용히 커진다.**

    ⚠️ 세 축을 한 테스트에서 함께 본다 — 하나만 고치고 나머지 둘을 놓치는 것이 이
       화면의 실제 실패 모양이기 때문이다(실측으로 셋 다 비어 있었다).
    """

    TODAY = date(2026, 6, 25)
    YESTERDAY = date(2026, 6, 24)

    def _seed_day(self, pg_admin, day: date, *, label: str) -> None:
        """세 축을 같은 날짜로 한 벌 심는다. 시각은 **KST 낮**이 되게 잡는다."""

        noon_kst = datetime(day.year, day.month, day.day, 3, 0, tzinfo=UTC)  # KST 12:00
        pg_admin.execute(
            "INSERT INTO staff_tasks("
            "id, tenant_id, store_id, assignee_id, title, status, evidence_ref, due_at) "
            "VALUES (%s,%s,%s,%s,%s,'done','object://proof',%s)",
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, _STAFF, f"업무-{label}", noon_kst),
        )
        pg_admin.execute(
            "INSERT INTO attendance_records("
            "id, tenant_id, store_id, work_date, staff_id, status) "
            "VALUES (%s,%s,%s,%s,%s,'on_time')",
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, day, _STAFF),
        )
        pg_admin.execute(
            "INSERT INTO manual_checks("
            "id, tenant_id, store_id, manual_id, submitted_by, captured_at, "
            "received_at, status) VALUES (%s,%s,%s,%s,%s,%s,%s,'received')",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                f"check-{label}",
                str(uuid4()),
                noon_kst,
                noon_kst,
            ),
        )

    def _axes(self, client, day: date) -> dict[str, list]:
        response = client.get(
            "/v1/operations/daily-status",
            headers=_auth("owner"),
            params={"store_id": DB_STORE_A, "date": day.isoformat()},
        )
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        return {
            "tasks": data["tasks"],
            "attendance": data["attendance"],
            "manual_checks": data["manual_checks"],
        }

    def test_each_axis_returns_only_the_requested_day(self, client_and_service, pg_admin):
        client, _, _ = client_and_service
        self._seed_day(pg_admin, self.TODAY, label="오늘")
        self._seed_day(pg_admin, self.YESTERDAY, label="어제")

        today = self._axes(client, self.TODAY)
        yesterday = self._axes(client, self.YESTERDAY)

        for axis in ("tasks", "attendance", "manual_checks"):
            assert len(today[axis]) == 1, (
                f"'{axis}' 축이 하루치가 아니다 — 날짜 조건이 무시되고 있다. "
                "화면은 정상으로 렌더되고 숫자만 조용히 커진다."
            )
            # 🔒 반대 날짜도 본다. 한쪽만 보면 *"항상 6/25 만 돌려준다"* 는 구현도 통과한다.
            assert len(yesterday[axis]) == 1

        assert today["tasks"][0]["title"] == "업무-오늘"
        assert yesterday["tasks"][0]["title"] == "업무-어제"


class TestPayslipsShowOnlyTheMonthThatWasAsked:
    """🔴 급여명세의 `month` 절 **두 곳 다** 관측되지 않고 있었다 (2026-08-24).

    두 자리가 같은 값을 쓴다:

        list_payslips     WHERE ... AND month=%s          (급여 목록)
        get_payroll_close WHERE ... AND month=%s          (마감 화면의 초안 목록)

    둘을 각각 `(month=%s OR TRUE)` 로 바꿔 관련 스위트(통합·LAB-01·PLAN_40 루프 30건)를
    돌렸더니 **둘 다 30건 전부 초록**이었다. 급여명세를 한 달치만 심어 두어
    *"그 달의 것"* 과 *"그 매장의 전부"* 가 같은 값이었기 때문이다.

    ⚠️ **이 자리는 한 번 잘못 판정했다.** 처음엔 `month IS NOT NULL` 로 무력화해 "1건이
       잡았다" 고 적었는데, 그 형태는 psycopg 가 `str` 파라미터의 타입을 정하지 못해
       **질의 자체가 거부**된다 — 탐지가 아니라 SQL 오류였다. 비교를 남기는
       `(month=%s OR TRUE)` 로 다시 재고서야 0건인 것이 드러났다.
       **뮤테이션이 무엇을 바꾸는지도 검증 대상이다.**

    🔒 **점주 화면으로 옮기면**: 7월 급여를 보는데 6월 명세가 함께 얹힌다. 화면은 정상으로
       렌더되고 **금액 합계만 조용히 커진다.** 마감 화면에서는 더 나쁘다 — 지난 달 초안이
       이번 달 마감 대상에 들어간 채로 점주가 확인 버튼을 누르게 된다.
    """

    JUNE = "2026-06"
    MAY = "2026-05"

    def _payslip_for(self, client: TestClient, month: str, work_date: str) -> None:
        """그 달에 근무 하루를 심고 명세를 만든다. 두 달이 **각각 한 장씩** 있어야
        "그 달만" 과 "전부" 가 갈린다."""

        attendance = client.post(
            "/v1/attendance/sessions",
            headers=_auth("owner"),
            json=_attendance_payload(session_id=f"session-{month}", work_date=work_date),
        )
        assert attendance.status_code == 201, attendance.text
        created = client.post(
            "/v1/labor/payslips",
            headers=_auth("owner"),
            json={
                "storeId": DB_STORE_A,
                "staffId": _STAFF,
                "month": month,
                "hourlyWage": 10000,
                "rateSetRef": "2026-01-01",
            },
        )
        assert created.status_code == 201, created.text

    def _seed_both_months(self, client: TestClient) -> None:
        self._payslip_for(client, self.JUNE, "2026-06-25")
        self._payslip_for(client, self.MAY, "2026-05-20")

    def test_the_payslip_list_carries_only_the_month_that_was_asked_for(self, client_and_service):
        client, _, _ = client_and_service
        self._seed_both_months(client)

        def months(month: str) -> list[str]:
            response = client.get(
                "/v1/labor/payslips",
                headers=_auth("owner"),
                params={"storeId": DB_STORE_A, "month": month},
            )
            assert response.status_code == 200, response.text
            return [str(item["month"]) for item in response.json()["items"]]

        # 🔒 양방향으로 본다 — 한쪽만 보면 *"항상 6월만 돌려준다"* 는 구현도 통과한다.
        assert months(self.JUNE) == [self.JUNE]
        assert months(self.MAY) == [self.MAY]

    def test_the_close_screen_lists_only_that_months_drafts(self, client_and_service):
        """마감 화면의 초안 목록은 **그 달 것뿐**이어야 한다.

        지난 달 초안이 섞이면 점주는 자기가 무엇을 마감하는지 모른 채 확인하게 된다.
        """

        client, _, _ = client_and_service
        self._seed_both_months(client)

        def draft_months(month: str) -> list[str]:
            response = client.get(
                # ⚠️ 이 라우트만 `store_id` 다(별칭 없는 `Query()`). `storeId` 로 부르면
                #    422 가 나고, 그것을 배선 결함으로 오독하기 쉽다.
                "/v1/labor/close",
                headers=_auth("owner"),
                params={"store_id": DB_STORE_A, "month": month},
            )
            assert response.status_code == 200, response.text
            return [str(draft["month"]) for draft in response.json()["data"]["drafts"]]

        assert draft_months(self.JUNE) == [self.JUNE]
        assert draft_months(self.MAY) == [self.MAY]
