"""급여 시급은 점주가 확정한 값을 따른다 (P71-F021 · F023).

점주가 초대에서 시급을 확정하면 `staff.hourly_wage_krw` 에 저장된다. 급여 초안을 만들 때 요청 본문의
시급이 그 값과 다르면 서버가 거절해야 한다. 확정 시급이 없는 직원은 기존처럼 요청 시급을 받는다.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_employee_operations_api_pg import _STAFF, _attendance_payload, _auth
from test.integration.test_employee_operations_api_pg import _seed as _seed  # noqa: F401
from test.integration.test_payslip_amount_gate_pg import _MATCHING_BUNDLE, _client

pytestmark = pytest.mark.integration


def _worked_day(client):
    created = client.post(
        "/v1/attendance/sessions", headers=_auth("owner"), json=_attendance_payload()
    )
    assert created.status_code == 201, created.text


def _payslip(client, wage: int):
    return client.post(
        "/v1/labor/payslips",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "staffId": _STAFF,
            "month": "2026-06",
            "hourlyWage": wage,
            "rateSetRef": "2026-01-01",
        },
    )


def _confirm_wage(pg_admin, wage: int | None) -> None:
    # The operations seed has no staff row, so create the one the owner would have confirmed.
    pg_admin.execute(
        "INSERT INTO staff(id,tenant_id,staff_id,name,role,employment_status,self_consent_ref,"
        "is_minor,hire_date,hourly_wage_krw) "
        "VALUES (%s,%s,%s,'직원','staff','employed','consent:test',false,'2026-01-01',%s) "
        "ON CONFLICT (tenant_id,staff_id) DO UPDATE SET hourly_wage_krw=EXCLUDED.hourly_wage_krw",
        (str(uuid4()), DB_TENANT_A, _STAFF, wage),
    )


def test_a_request_wage_that_differs_from_the_confirmed_wage_is_refused(
    _seed, app_conn_factory, pg_admin
):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    _worked_day(client)
    _confirm_wage(pg_admin, 11000)
    refused = _payslip(client, 15000)
    assert refused.status_code == 409, refused.text
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM payslips WHERE staff_id=%s", (_STAFF,)
        ).fetchone()["n"]
        == 0
    )
    # Control: the confirmed wage itself is accepted, so the refusal is about the mismatch.
    accepted = _payslip(client, 11000)
    assert accepted.status_code == 201, accepted.text


def test_a_staff_member_without_a_confirmed_wage_still_uses_the_request_wage(
    _seed, app_conn_factory, pg_admin
):
    client = _client(app_conn_factory, lambda: _MATCHING_BUNDLE)
    _worked_day(client)
    _confirm_wage(pg_admin, None)
    assert _payslip(client, 12345).status_code == 201
