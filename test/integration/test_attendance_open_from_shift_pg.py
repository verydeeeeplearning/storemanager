"""'기록 없음' 후보에서 사람이 기록을 열어 정정으로 잇는다 (P71-F020).

끝난 확정 근무에 출퇴근 기록이 전혀 없으면 후보로만 보였고, 정정 요청은 원본 기록 행을 요구해서 그
후보에서는 정정도 결근 확정도 이어지지 않았다. 이 파일은 관리자가 후보의 확정 근무 한 건에서
'기록 없음' 행을 열면, 직원·날짜·계획 시간을 서버가 확정 근무에서 가져오고, 그 행에서 기존 정정
절차가 이어지는지를 확인한다. 후보를 읽는 호출은 계속 아무것도 쓰지 않는다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from test.conftest import DB_STORE_A
from test.integration.test_attendance_missing_candidate_pg import (
    _AFTER_SHIFT,
    _DURING_SHIFT,
    _STAFF,
    _STORE_A2,
    _auth,
    _Clock,
    _count,
    _exceptions,
    _items,
    _shift,
)
from test.integration.test_attendance_missing_candidate_pg import _seed as _seed  # noqa: F401
from test.integration.test_attendance_missing_candidate_pg import api as api  # noqa: F401

pytestmark = pytest.mark.integration


def _open(client: TestClient, token: str, shift_id: str, **extra: object) -> Any:
    return client.post(
        "/v1/attendance/records/open-from-shift",
        headers=_auth(token),
        json={"storeId": DB_STORE_A, "shiftId": shift_id, **extra},
    )


def test_a_manager_opens_a_missing_record_from_the_shift_and_the_server_fills_the_facts(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    shift_id = _shift(pg_admin)

    opened = _open(client, "manager", shift_id)

    assert opened.status_code == 201, opened.text
    record = opened.json()["record"]
    assert record["staff_id"] == _STAFF
    assert record["work_date"] == "2026-06-24"
    assert record["status"] == "record_missing"
    assert record["planned_hours"] == 8.0
    assert record["worked_hours"] == 0.0
    # The candidate becomes a normal exception row with an original record to correct.
    (item,) = _items(_exceptions(client, "manager"))
    assert item["record_ref"].startswith("state:attendance_records:")
    assert item["status"] == "record_missing"
    assert item["employee_fault_confirmed"] is False


def test_the_client_cannot_name_the_staff_or_the_date(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    shift_id = _shift(pg_admin)
    for extra in ({"staffId": "someone-else"}, {"workDate": "2026-06-01"}, {"status": "late"}):
        refused = _open(client, "manager", shift_id, **extra)
        assert refused.status_code == 422, refused.text
    assert _count(pg_admin, "attendance_records") == 0


def test_a_shift_that_has_not_ended_cannot_be_opened(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, clock = api
    shift_id = _shift(pg_admin)
    clock.current = _DURING_SHIFT
    assert _open(client, "manager", shift_id).status_code == 409
    assert _count(pg_admin, "attendance_records") == 0
    # Control: the same shift opens once it has ended.
    clock.current = _AFTER_SHIFT
    assert _open(client, "manager", shift_id).status_code == 201


def test_opening_twice_is_a_conflict_and_never_a_second_record(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    shift_id = _shift(pg_admin)
    assert _open(client, "manager", shift_id).status_code == 201
    assert _open(client, "manager", shift_id).status_code == 409
    assert _count(pg_admin, "attendance_records") == 1
    assert _count(pg_admin, "work_sessions") == 1


def test_a_shift_with_a_real_clock_in_is_not_opened_as_missing(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    shift_id = _shift(pg_admin)
    assert (
        client.post(
            "/v1/attendance/sessions",
            headers=_auth("owner"),
            json={
                "storeId": DB_STORE_A,
                "sessionId": "real-1",
                "staffId": _STAFF,
                "workDate": "2026-06-24",
                "actualIn": "2026-06-24T10:00:00",
                "actualOut": "2026-06-24T18:00:00",
            },
        ).status_code
        == 201
    )
    assert _open(client, "manager", shift_id).status_code == 409


@pytest.mark.parametrize(
    ("token", "expected"),
    [("staff", 403), ("auditor", 403), ("manager-a2", 403), ("tenant-b", 403)],
)
def test_only_a_manager_of_that_store_can_open_a_record(
    api: tuple[TestClient, _Clock], pg_admin: Any, token: str, expected: int
) -> None:
    client, _ = api
    shift_id = _shift(pg_admin)
    assert _open(client, token, shift_id).status_code == expected
    assert _count(pg_admin, "attendance_records") == 0


def test_a_shift_of_another_store_or_an_uncommitted_shift_is_not_found(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    other_store = _shift(pg_admin, store_id=_STORE_A2)
    draft = _shift(pg_admin, status="draft")
    assert _open(client, "manager", other_store).status_code == 422
    assert _open(client, "manager", draft).status_code == 422
    assert _count(pg_admin, "attendance_records") == 0


def test_an_opened_record_can_be_corrected_to_a_confirmed_absence(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    shift_id = _shift(pg_admin)
    assert _open(client, "manager", shift_id).status_code == 201
    record_id = str(pg_admin.execute("SELECT id FROM attendance_records").fetchone()["id"])

    created = client.post(
        "/v1/attendance/corrections",
        headers=_auth("staff"),
        json={
            "storeId": DB_STORE_A,
            "staffId": _STAFF,
            "originalAttendanceId": record_id,
            "proposedChange": {
                "status": "confirmed_absence",
                "absenceReason": "직원과 통화로 무단 결근 확인",
            },
            "reason": "출퇴근 기록과 확정 근무가 모두 없음",
            "evidenceRefs": ["evidence:call-note:1"],
            "idempotencyKey": "open-from-shift-1",
        },
    )
    assert created.status_code == 201, created.text
    correction = created.json()
    decided = client.post(
        f"/v1/attendance/corrections/{correction['id']}/decision",
        headers=_auth("manager"),
        json={
            "expectedVersion": 1,
            "expectedPreviewHash": correction["preview_hash"],
            "decision": "approve",
            "reason": "통화 기록 확인",
        },
    )
    assert decided.status_code == 200, decided.text
    state = pg_admin.execute(
        "SELECT resulting_state FROM attendance_correction_events "
        "WHERE correction_id=%s ORDER BY sequence DESC LIMIT 1",
        (correction["id"],),
    ).fetchone()["resulting_state"]
    assert state == "approved"


def test_a_staff_member_who_is_still_clocked_in_is_not_opened_as_missing(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    shift_id = _shift(pg_admin)
    clocked = client.post(
        "/v1/attendance/clock-in", headers=_auth("staff"), json={"storeId": DB_STORE_A}
    )
    assert clocked.status_code == 201, clocked.text
    assert _open(client, "manager", shift_id).status_code == 409
    assert _count(pg_admin, "attendance_records") == 0


def test_the_work_date_follows_the_store_calendar_not_utc(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    # 00:30 KST on 2026-06-24 is still 2026-06-23 in UTC.
    shift_id = _shift(
        pg_admin,
        start_at=datetime(2026, 6, 23, 15, 30, tzinfo=UTC),
        end_at=datetime(2026, 6, 23, 23, 30, tzinfo=UTC),
    )
    opened = _open(client, "manager", shift_id)
    assert opened.status_code == 201, opened.text
    assert opened.json()["record"]["work_date"] == "2026-06-24"
