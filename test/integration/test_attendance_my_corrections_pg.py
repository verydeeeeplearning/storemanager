"""직원이 자기 정정 요청 목록을 읽는다 (P71-F020).

직원은 정정을 요청할 수 있었지만 자기 요청 목록을 읽는 길이 없었다. 요청 id를 응답에서 한 번 받은
뒤 잃으면 상태를 다시 볼 수 없었고, 같은 근태 행에 요청이 이미 있는지도 미리 알 수 없었다. 이 파일은
직원이 자기 요청만 상태와 함께 읽고, 다른 직원의 요청이나 다른 매장의 요청은 읽지 못하는지를
확인한다. 목록 읽기는 아무것도 쓰지 않는다.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from test.conftest import DB_STORE_A
from test.integration.test_attendance_missing_candidate_pg import (
    _STAFF,
    _STAFF_2,
    _STORE_A2,
    _auth,
    _Clock,
    _count,
    _shift,
)
from test.integration.test_attendance_missing_candidate_pg import _seed as _seed  # noqa: F401
from test.integration.test_attendance_missing_candidate_pg import api as api  # noqa: F401

pytestmark = pytest.mark.integration


def _record_for(client: TestClient, pg_admin: Any, staff_id: str) -> str:
    shift_id = _shift(pg_admin, staff_id=staff_id)
    opened = client.post(
        "/v1/attendance/records/open-from-shift",
        headers=_auth("manager"),
        json={"storeId": DB_STORE_A, "shiftId": shift_id},
    )
    assert opened.status_code == 201, opened.text
    row = pg_admin.execute(
        "SELECT id FROM attendance_records WHERE staff_id=%s", (staff_id,)
    ).fetchone()
    return str(row["id"])


def _correct(
    client: TestClient, token: str, staff_id: str, record_id: str, key: str
) -> dict[str, Any]:
    created = client.post(
        "/v1/attendance/corrections",
        headers=_auth(token),
        json={
            "storeId": DB_STORE_A,
            "staffId": staff_id,
            "originalAttendanceId": record_id,
            "proposedChange": {"status": "sick_leave"},
            "reason": "병원 진료 확인서를 가져왔습니다",
            "evidenceRefs": [],
            "idempotencyKey": key,
        },
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


def _mine(client: TestClient, token: str, **params: str) -> Any:
    query = {"store_id": DB_STORE_A, "date_from": "2026-06-01", "date_to": "2026-06-30"}
    query.update(params)
    return client.get("/v1/attendance/corrections/mine", headers=_auth(token), params=query)


def test_a_staff_member_reads_only_their_own_corrections_with_the_current_state(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    mine = _correct(client, "staff", _STAFF, _record_for(client, pg_admin, _STAFF), "mine-0001")
    # 다른 직원의 정정 요청(매니저가 대신 올림)은 이 직원 목록에 없다.
    _correct(client, "manager", _STAFF_2, _record_for(client, pg_admin, _STAFF_2), "other-0001")

    response = _mine(client, "staff")

    assert response.status_code == 200, response.text
    (item,) = response.json()["items"]
    assert item["id"] == mine["id"]
    assert item["work_date"] == "2026-06-24"
    assert item["state"] == mine["state"]
    assert item["version"] == 1
    assert item["reason"] == "병원 진료 확인서를 가져왔습니다"
    assert item["proposed_change"] == {"status": "sick_leave"}
    assert "staff_id" not in item


def test_the_list_follows_the_decision(api: tuple[TestClient, _Clock], pg_admin: Any) -> None:
    client, _ = api
    created = _correct(client, "staff", _STAFF, _record_for(client, pg_admin, _STAFF), "mine-0002")
    decided = client.post(
        f"/v1/attendance/corrections/{created['id']}/decision",
        headers=_auth("manager"),
        json={
            "expectedVersion": 1,
            "expectedPreviewHash": created["preview_hash"],
            "decision": "approve",
            "reason": "확인서를 확인했습니다",
        },
    )
    assert decided.status_code == 200, decided.text

    (item,) = _mine(client, "staff").json()["items"]

    assert item["state"] == "approved"
    assert item["version"] == 2


def test_the_range_filters_by_work_date_and_a_bad_range_is_refused(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    _correct(client, "staff", _STAFF, _record_for(client, pg_admin, _STAFF), "mine-0003")

    outside = _mine(client, "staff", date_from="2026-07-01", date_to="2026-07-31")
    assert outside.status_code == 200 and outside.json()["items"] == []
    assert _mine(client, "staff", date_from="2026-06-30", date_to="2026-06-01").status_code == 422
    assert _mine(client, "staff", date_from="2025-01-01", date_to="2026-06-30").status_code == 422


def test_the_list_is_scoped_to_the_store_and_the_read_writes_nothing(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    _correct(client, "staff", _STAFF, _record_for(client, pg_admin, _STAFF), "mine-0004")
    before = (_count(pg_admin, "attendance_corrections"), _count(pg_admin, "attendance_records"))

    assert _mine(client, "staff", store_id=_STORE_A2).status_code == 403
    assert _mine(client, "tenant-b").status_code == 403
    assert _mine(client, "staff").status_code == 200

    after = (_count(pg_admin, "attendance_corrections"), _count(pg_admin, "attendance_records"))
    assert after == before


def test_a_manager_reading_mine_sees_only_corrections_about_themselves(
    api: tuple[TestClient, _Clock], pg_admin: Any
) -> None:
    client, _ = api
    _correct(client, "staff", _STAFF, _record_for(client, pg_admin, _STAFF), "mine-0005")

    response = _mine(client, "manager")

    assert response.status_code == 200
    assert response.json()["items"] == []
