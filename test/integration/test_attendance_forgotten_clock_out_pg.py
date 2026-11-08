"""퇴근을 누르지 않은 출근 세션을 후보로 보이고 점주가 출처를 남기며 닫는다 (P71-F020).

직원이 출근만 누르고 퇴근을 누르지 않으면 `work_sessions` 에 열린 세션이 남는다. 근태 기록은
퇴근 때 만들어지므로 그 날의 근태도 급여도 없었고, 후보 목록에도 나타나지 않았다. 점주가 직접
입력한 근태도 직원이 찍은 기록과 구분되지 않았다. 이 파일은 다음을 확인한다.

1. 마감 시각이 지난 열린 출근 세션은 후보로 읽히고, 읽기는 아무것도 쓰지 않는다.
2. 점주는 퇴근 시각을 입력해 세션을 닫는다. 직원·날짜·계획은 서버가 세션에서 가져온다.
3. 닫은 기록과 점주가 직접 입력한 기록에는 누가 입력했는지 출처가 남고 목록에 표시된다.
4. 직원이 직접 찍은 퇴근에는 점주 입력 출처가 붙지 않는다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_attendance_missing_candidate_pg import (
    _MANAGER,
    _SHIFT_END,
    _SHIFT_START,
    _STAFF,
    _STORE_A2,
    _auth,
    _Clock,
    _count,
    _exceptions,
    _items,
)
from test.integration.test_attendance_missing_candidate_pg import _seed as _seed  # noqa: F401
from test.integration.test_attendance_missing_candidate_pg import api as api  # noqa: F401

pytestmark = pytest.mark.integration

#: 서울 2026-06-24 10:00 출근, 계획 퇴근 18:00. 마감 유예는 계획 퇴근 3시간 뒤인 21:00이다.
_AFTER_GRACE = datetime(2026, 6, 24, 12, 0, tzinfo=UTC)
_BEFORE_GRACE = datetime(2026, 6, 24, 11, 59, tzinfo=UTC)


def _open_session(
    pg_admin: Any,
    *,
    store_id: str = DB_STORE_A,
    staff_id: str = _STAFF,
    work_date: str = "2026-06-24",
    planned: bool = True,
    actual_in: datetime = _SHIFT_START,
    actual_out: datetime | None = None,
    source: str = "clock",
) -> str:
    session_row_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO work_sessions(id, tenant_id, store_id, session_id, staff_id, work_date, "
        "planned_start, planned_end, actual_in, actual_out, break_minutes, source) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0,%s)",
        (
            session_row_id,
            DB_TENANT_A,
            store_id,
            f"clock:{session_row_id}",
            staff_id,
            work_date,
            _SHIFT_START if planned else None,
            _SHIFT_END if planned else None,
            actual_in,
            actual_out,
            source,
        ),
    )
    return session_row_id


def _close(client: TestClient, token: str, session_id: str, **override: object) -> Any:
    body: dict[str, object] = {
        "storeId": DB_STORE_A,
        "actualOut": "2026-06-24T16:00:00+09:00",
        "breakMinutes": 30,
        "earlyLeaveReason": "몸이 안 좋아 일찍 나갔다고 직원이 알려 왔습니다",
        "reason": "퇴근을 누르지 못했다고 직원이 알려 왔습니다",
    }
    body.update(override)
    return client.post(
        f"/v1/attendance/sessions/{session_id}/close", headers=_auth(token), json=body
    )


def _provenance_rows(pg_admin: Any) -> list[dict[str, Any]]:
    return list(
        pg_admin.execute(
            "SELECT entry_kind, entered_by, reason "
            "FROM attendance_manual_entries ORDER BY created_at"
        ).fetchall()
    )


def test_an_overdue_open_session_is_a_candidate_and_the_read_writes_nothing(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    session_id = _open_session(pg_admin)

    response = _exceptions(client, "manager")

    (item,) = _items(response)
    assert item["record_ref"] == f"state:work_sessions:{session_id}"
    assert item["candidate_basis"] == "clock_session_without_clock_out"
    assert item["type"] == "clock_out_missing"
    assert item["status"] == "clock_out_missing"
    assert item["staff_id"] == _STAFF
    assert item["work_date"] == "2026-06-24"
    assert item["employee_fault_confirmed"] is False
    assert item["correction"] is None
    assert item["deterministic_basis"]["planned_hours"] == 8.0
    assert item["deterministic_basis"]["worked_hours"] == 0.0
    assert "close_clock_session" in response.json()["available_actions"]
    # 읽기는 근태 기록도 출처도 만들지 않는다.
    assert _count(pg_admin, "attendance_records") == 0
    assert _count(pg_admin, "attendance_manual_entries") == 0
    assert _count(pg_admin, "work_sessions") == 1


def test_a_session_is_not_a_candidate_before_the_grace_ends(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    _open_session(pg_admin)
    clock.current = _BEFORE_GRACE
    assert _items(_exceptions(client, "manager")) == []
    # 대조: 유예가 끝나는 순간부터 같은 세션이 후보다.
    clock.current = _AFTER_GRACE
    assert len(_items(_exceptions(client, "manager"))) == 1


def test_a_session_without_a_plan_is_overdue_after_sixteen_hours(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    _open_session(pg_admin, planned=False)
    clock.current = _SHIFT_START + timedelta(hours=15, minutes=59)
    assert _items(_exceptions(client, "manager")) == []
    clock.current = _SHIFT_START + timedelta(hours=16)
    assert len(_items(_exceptions(client, "manager"))) == 1


def test_closed_manual_other_store_and_out_of_range_sessions_are_not_candidates(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    _open_session(pg_admin, actual_out=_SHIFT_END)
    _open_session(pg_admin, staff_id="mc-staff-2", source="self_report")
    _open_session(pg_admin, store_id=_STORE_A2, staff_id="mc-staff-3")
    _open_session(pg_admin, staff_id="mc-staff-4", work_date="2026-06-20")
    assert _items(_exceptions(client, "manager")) == []


def test_a_manager_closes_the_session_and_the_server_fills_the_facts(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    session_id = _open_session(pg_admin)

    closed = _close(client, "manager", session_id)

    assert closed.status_code == 201, closed.text
    record = closed.json()["record"]
    assert record["staff_id"] == _STAFF
    assert record["work_date"] == "2026-06-24"
    assert record["status"] == "early_leave"
    assert record["early_minutes"] == 120
    row = pg_admin.execute(
        "SELECT actual_out, break_minutes FROM work_sessions WHERE id=%s", (session_id,)
    ).fetchone()
    assert row["actual_out"] == datetime(2026, 6, 24, 7, 0, tzinfo=UTC)
    assert row["break_minutes"] == 30
    (provenance,) = _provenance_rows(pg_admin)
    assert provenance["entry_kind"] == "forgotten_clock_out"
    assert provenance["entered_by"] == _MANAGER
    assert "퇴근을 누르지 못했다" in provenance["reason"]
    # 후보는 사라지고 같은 날의 정상 예외 행으로 한 번만 보이며 출처가 붙는다.
    (item,) = _items(_exceptions(client, "manager"))
    assert item["status"] == "early_leave"
    assert item["entry_provenance"]["kind"] == "forgotten_clock_out"
    assert item["entry_provenance"]["entered_by"] == _MANAGER


def test_the_client_cannot_name_the_staff_the_date_or_the_status(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    session_id = _open_session(pg_admin)
    for extra in ({"staffId": "someone"}, {"workDate": "2026-06-01"}, {"status": "on_time"}):
        assert _close(client, "manager", session_id, **extra).status_code == 422
    assert _count(pg_admin, "attendance_records") == 0
    # 대조: 군더더기 없는 같은 요청은 닫힌다.
    assert _close(client, "manager", session_id).status_code == 201


@pytest.mark.parametrize(
    "override",
    [
        {"actualOut": "2026-06-24T09:59:00+09:00"},
        {"actualOut": "2026-06-24T10:00:00+09:00"},
        {"actualOut": "2026-06-24T21:01:00+09:00"},
        {"actualOut": "2026-06-25T11:00:00+09:00"},
        {"actualOut": "2026-06-24T16:00:00"},
        {"breakMinutes": 361},
        {"reason": "  "},
        {"reason": ""},
    ],
)
def test_impossible_closing_times_and_missing_reasons_are_refused_without_writes(
    api: tuple[TestClient, _Clock], pg_admin: Any, override: dict[str, object]
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    session_id = _open_session(pg_admin)
    assert _close(client, "manager", session_id, **override).status_code == 422
    assert _count(pg_admin, "attendance_records") == 0
    assert _count(pg_admin, "attendance_manual_entries") == 0
    assert (
        pg_admin.execute(
            "SELECT actual_out FROM work_sessions WHERE id=%s", (session_id,)
        ).fetchone()["actual_out"]
        is None
    )
    # 대조: 같은 세션을 올바른 값으로 보내면 닫힌다. 거절 사유가 값이었음을 보인다.
    assert _close(client, "manager", session_id).status_code == 201


def test_a_closing_time_in_the_future_or_over_a_day_is_refused(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE + timedelta(days=3)
    session_id = _open_session(pg_admin)
    # 출근 뒤 24시간을 넘는 퇴근 시각은 받지 않는다.
    assert (
        _close(client, "manager", session_id, actualOut="2026-06-25T11:00:00+09:00").status_code
        == 422
    )
    # 대조: 24시간 안의 시각은 같은 세션에서 받는다.
    assert (
        _close(client, "manager", session_id, actualOut="2026-06-25T09:00:00+09:00").status_code
        == 201
    )


def test_closing_twice_is_a_conflict_and_never_a_second_record(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    session_id = _open_session(pg_admin)
    assert _close(client, "manager", session_id).status_code == 201
    assert _close(client, "manager", session_id).status_code == 409
    assert _count(pg_admin, "attendance_records") == 1
    assert _count(pg_admin, "attendance_manual_entries") == 1


@pytest.mark.parametrize(
    ("token", "expected"),
    [("staff", 403), ("auditor", 403), ("manager-a2", 403), ("tenant-b", 403)],
)
def test_only_a_manager_of_that_store_can_close_a_session(
    api: tuple[TestClient, _Clock], pg_admin: Any, token: str, expected: int
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    session_id = _open_session(pg_admin)
    assert _close(client, token, session_id).status_code == expected
    assert _count(pg_admin, "attendance_records") == 0
    # 대조: 같은 요청을 그 매장의 점주가 보내면 닫힌다.
    assert _close(client, "owner", session_id).status_code == 201


def test_a_session_of_another_store_or_a_manual_session_cannot_be_closed_here(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    other = _open_session(pg_admin, store_id=_STORE_A2, staff_id="mc-staff-3")
    manual = _open_session(pg_admin, staff_id="mc-staff-2", source="self_report")
    assert _close(client, "manager", other).status_code == 422
    assert _close(client, "manager", manual).status_code == 422
    assert _count(pg_admin, "attendance_records") == 0


def test_a_manager_direct_input_leaves_its_source_and_the_list_counts_it(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    created = client.post(
        "/v1/attendance/sessions",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "sessionId": "direct-1",
            "staffId": _STAFF,
            "workDate": "2026-06-24",
            "plannedStart": "2026-06-24T10:00:00+09:00",
            "plannedEnd": "2026-06-24T18:00:00+09:00",
            "actualIn": "2026-06-24T10:00:00+09:00",
            "actualOut": "2026-06-24T16:00:00+09:00",
            "earlyLeaveReason": "점주가 확인한 조기 퇴근입니다",
        },
    )
    assert created.status_code == 201, created.text
    (provenance,) = _provenance_rows(pg_admin)
    assert provenance["entry_kind"] == "direct_input"
    assert provenance["entered_by"] == "mc-owner"
    response = _exceptions(client, "manager")
    (item,) = _items(response)
    assert item["entry_provenance"]["kind"] == "direct_input"
    assert response.json()["data"]["manager_entered_count"] == 1


def test_an_employee_clock_out_never_gets_a_manager_source(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _SHIFT_START
    assert (
        client.post("/v1/attendance/clock-in", headers=_auth("staff"), json={"storeId": DB_STORE_A})
    ).status_code == 201
    clock.current = _SHIFT_START + timedelta(hours=6)
    assert (
        client.post(
            "/v1/attendance/clock-out",
            headers=_auth("staff"),
            json={"storeId": DB_STORE_A, "breakMinutes": 0},
        )
    ).status_code == 200
    assert _count(pg_admin, "attendance_records") == 1
    assert _count(pg_admin, "attendance_manual_entries") == 0
    response = _exceptions(client, "manager", date_from="2026-06-24", date_to="2026-06-24")
    assert response.json()["data"]["manager_entered_count"] == 0
    for item in _items(response):
        assert item.get("entry_provenance") is None


def test_an_early_leave_needs_its_own_reason_and_nothing_is_written_without_it(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    session_id = _open_session(pg_admin)
    refused = _close(client, "manager", session_id, earlyLeaveReason=None)
    assert refused.status_code == 422, refused.text
    assert _count(pg_admin, "attendance_records") == 0
    assert _count(pg_admin, "attendance_manual_entries") == 0
    # 대조: 계획 퇴근 시각에 닫으면 조기퇴근 사유가 필요 없다.
    on_time = _close(
        client, "manager", session_id, actualOut="2026-06-24T18:00:00+09:00", earlyLeaveReason=None
    )
    assert on_time.status_code == 201, on_time.text
    assert on_time.json()["record"]["status"] == "on_time"


def test_a_session_that_already_has_a_clock_out_is_never_overwritten(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    clock.current = _AFTER_GRACE
    closed_at = _SHIFT_START + timedelta(hours=7)
    session_id = _open_session(pg_admin, actual_out=closed_at)

    refused = _close(client, "manager", session_id)

    assert refused.status_code == 409, refused.text
    row = pg_admin.execute(
        "SELECT actual_out FROM work_sessions WHERE id=%s", (session_id,)
    ).fetchone()
    assert row["actual_out"] == closed_at
    assert _count(pg_admin, "attendance_records") == 0
    assert _count(pg_admin, "attendance_manual_entries") == 0
