"""승인된 근태 정정이 급여 입력에 닿는다 (P71-F020 · F021).

승인된 정정은 원본 기록을 바꾸지 않고, 급여 계산 입력에서만 유효 근태로 반영된다. 이미 만든 명세서가
정정 승인보다 먼저라면 새 revision 이 이전 것을 대체하고 이전 것은 보존된다. 마감 투영은 정정이
반영됐다는 근거가 있을 때만 금액을 내보낸다.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_employee_operations_api_pg import (
    _STAFF,
    _attendance_payload,
    _auth,
)
from test.integration.test_employee_operations_api_pg import _seed as _seed  # noqa: F401
from test.integration.test_payslip_amount_gate_pg import _MATCHING_BUNDLE, _client

pytestmark = pytest.mark.integration

_FULL_DAY_GROSS = 80000  # 10:00-18:00, no break, wage 10000


def _find(payload, key):
    if isinstance(payload, dict):
        if key in payload:
            return payload[key]
        for value in payload.values():
            found = _find(value, key)
            if found is not None:
                return found
    if isinstance(payload, list):
        for value in payload:
            found = _find(value, key)
            if found is not None:
                return found
    return None


def _late_day(client, pg_admin):
    """A day clocked in at 10:12; returns the attendance record id."""
    created = client.post(
        "/v1/attendance/sessions",
        headers=_auth("owner"),
        json={**_attendance_payload(), "actualIn": "2026-06-25T10:12:00"},
    )
    assert created.status_code == 201, created.text
    return str(
        pg_admin.execute(
            "SELECT id FROM attendance_records WHERE tenant_id=%s AND store_id=%s AND staff_id=%s",
            (DB_TENANT_A, DB_STORE_A, _STAFF),
        ).fetchone()["id"]
    )


def _request_correction(client, record_id: str, *, key: str = "correction-1") -> dict:
    created = client.post(
        "/v1/attendance/corrections",
        headers=_auth("staff"),
        json={
            "storeId": DB_STORE_A,
            "staffId": _STAFF,
            "originalAttendanceId": record_id,
            "proposedChange": {"actualIn": "2026-06-25T10:00:00+00:00"},
            "reason": "단말기 시각 오류 수정 요청",
            "evidenceRefs": ["evidence:clock-photo:1"],
            "idempotencyKey": key,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()


def _decide(client, correction: dict, decision: str):
    response = client.post(
        f"/v1/attendance/corrections/{correction['id']}/decision",
        headers=_auth("manager"),
        json={
            "expectedVersion": 1,
            "expectedPreviewHash": correction["preview_hash"],
            "decision": decision,
            "reason": "증빙과 원기록 확인",
        },
    )
    assert response.status_code == 200, response.text
    return response


def _payslip(client):
    return client.post(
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


def _close(client):
    response = client.get(
        "/v1/labor/close",
        headers=_auth("owner"),
        params={"store_id": DB_STORE_A, "month": "2026-06"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_a_pending_correction_does_not_change_the_hours_that_are_paid(
    _seed, app_conn_factory, pg_admin
):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    _request_correction(client, _late_day(client, pg_admin))
    created = _payslip(client)
    assert created.status_code == 201, created.text
    assert created.json()["item"]["gross"] < _FULL_DAY_GROSS


def test_an_approved_correction_changes_the_hours_a_new_payslip_is_paid_for(
    _seed, app_conn_factory, pg_admin
):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    correction = _request_correction(client, _late_day(client, pg_admin))
    _decide(client, correction, "approve")
    created = _payslip(client)
    assert created.status_code == 201, created.text
    assert created.json()["item"]["gross"] == _FULL_DAY_GROSS
    # The original attendance row is untouched: only the payroll input is projected.
    original = pg_admin.execute(
        "SELECT actual_in FROM work_sessions WHERE staff_id=%s", (_STAFF,)
    ).fetchone()
    assert original["actual_in"].hour == 10 and original["actual_in"].minute == 12


def test_a_rejected_correction_is_not_applied(_seed, app_conn_factory, pg_admin):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    correction = _request_correction(client, _late_day(client, pg_admin))
    _decide(client, correction, "reject")
    assert _payslip(client).json()["item"]["gross"] < _FULL_DAY_GROSS


def test_a_correction_approved_after_the_payslip_makes_a_new_revision_and_keeps_the_old(
    _seed, app_conn_factory, pg_admin
):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    correction = _request_correction(client, _late_day(client, pg_admin))
    first = _payslip(client)
    assert first.status_code == 201, first.text
    stale_gross = first.json()["item"]["gross"]
    assert stale_gross < _FULL_DAY_GROSS
    # Nothing changed since the draft: asking again is still a conflict.
    assert _payslip(client).status_code == 409

    _decide(client, correction, "approve")
    revised = _payslip(client)
    assert revised.status_code == 201, revised.text
    assert revised.json()["item"]["gross"] == _FULL_DAY_GROSS

    rows = pg_admin.execute(
        "SELECT revision,gross,superseded_at,applied_correction_ids,input_hash FROM payslips "
        "WHERE staff_id=%s ORDER BY revision",
        (_STAFF,),
    ).fetchall()
    assert [row["revision"] for row in rows] == [1, 2]
    assert rows[0]["gross"] == stale_gross and rows[0]["superseded_at"] is not None
    assert rows[1]["gross"] == _FULL_DAY_GROSS and rows[1]["superseded_at"] is None
    assert [str(item) for item in rows[1]["applied_correction_ids"]] == [correction["id"]]
    assert rows[0]["input_hash"] and rows[1]["input_hash"]
    assert rows[0]["input_hash"] != rows[1]["input_hash"]
    assert rows[0]["applied_correction_ids"] == []
    # The list shows the current revision only, and asking again is a conflict again.
    listed = client.get(
        "/v1/labor/payslips",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A, "month": "2026-06"},
    ).json()["items"]
    assert [item["gross"] for item in listed] == [_FULL_DAY_GROSS]
    assert _payslip(client).status_code == 409


def test_the_close_projection_says_whether_the_approved_correction_reached_the_draft(
    _seed, app_conn_factory, pg_admin
):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    correction = _request_correction(client, _late_day(client, pg_admin))
    assert _payslip(client).status_code == 201
    _decide(client, correction, "approve")

    stale = _close(client)
    assert _find(stale, "approved_corrections_applied_to_draft") is False
    stale_draft = _find(stale, "drafts")
    assert not stale_draft or all(row.get("gross") is None for row in stale_draft)

    assert _payslip(client).status_code == 201
    current = _close(client)
    assert _find(current, "approved_corrections_applied_to_draft") is True
    [draft] = _find(current, "drafts")
    assert draft["gross"] == _FULL_DAY_GROSS


def _on_time_day(client, pg_admin, **extra):
    created = client.post(
        "/v1/attendance/sessions", headers=_auth("owner"), json={**_attendance_payload(), **extra}
    )
    assert created.status_code == 201, created.text
    return str(
        pg_admin.execute(
            "SELECT id FROM attendance_records WHERE tenant_id=%s AND store_id=%s AND staff_id=%s",
            (DB_TENANT_A, DB_STORE_A, _STAFF),
        ).fetchone()["id"]
    )


def _correction_of(client, record_id: str, change: dict, key: str) -> dict:
    created = client.post(
        "/v1/attendance/corrections",
        headers=_auth("staff"),
        json={
            "storeId": DB_STORE_A,
            "staffId": _STAFF,
            "originalAttendanceId": record_id,
            "proposedChange": change,
            "reason": "휴게 시간 정정 요청",
            "evidenceRefs": ["evidence:note:1"],
            "idempotencyKey": key,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()


def test_an_approved_break_correction_reduces_the_paid_hours(_seed, app_conn_factory, pg_admin):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    record_id = _on_time_day(client, pg_admin)
    correction = _correction_of(client, record_id, {"breakMinutes": 60}, "break-correction")
    _decide(client, correction, "approve")
    created = _payslip(client)
    assert created.status_code == 201, created.text
    assert created.json()["item"]["gross"] < _FULL_DAY_GROSS


def test_an_approved_time_correction_that_fits_no_single_session_is_refused_not_skipped(
    _seed, app_conn_factory, pg_admin
):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    record_id = _on_time_day(client, pg_admin)
    # The API keeps one session per staff and day, so the second one is stored directly.
    first = pg_admin.execute("SELECT * FROM work_sessions WHERE staff_id=%s", (_STAFF,)).fetchone()
    second = {
        **first,
        "id": str(uuid4()),
        "session_id": "session-2",
        "actual_in": first["actual_in"].replace(hour=19),
        "actual_out": first["actual_out"].replace(hour=20),
    }
    columns = ",".join(second)
    pg_admin.execute(
        f"INSERT INTO work_sessions({columns}) VALUES ({','.join(['%s'] * len(second))})",
        list(second.values()),
    )
    correction = _correction_of(
        client, record_id, {"actualIn": "2026-06-25T09:00:00+00:00"}, "ambiguous-correction"
    )
    _decide(client, correction, "approve")
    refused = _payslip(client)
    assert refused.status_code == 409, refused.text
