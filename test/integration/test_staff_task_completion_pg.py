"""P71-F022 직원 할 일 완료 기록을 실제 PostgreSQL 에서 확인한다.

요청(점주가 배정)과 수행(직원이 완료로 표시)을 구별해 남기는지, 본인 할 일만 완료할 수
있는지, 점주 화면의 읽기 경로가 같은 상태를 보는지를 확인한다.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operations import PostgresOperationsService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-3333-3333-3333-333333333333"
_OWNER = "owner-a"
_MANAGER_A2 = "manager-a2"
_STAFF = "staff-a"
_OTHER_STAFF = "staff-a-other"
_STAFF_A2 = "staff-a2"
_MANAGER_B = "manager-b"
_STAFF_B = "staff-b"
_DUE_AT = "2026-06-25T05:00:00Z"
_BUSINESS_DATE = "2026-06-25"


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
        (DB_TENANT_A, _MANAGER_A2, _STORE_A2, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _OTHER_STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _STAFF_A2, _STORE_A2, "staff"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
        (DB_TENANT_B, _STAFF_B, DB_STORE_B, "staff"),
    )
    for tenant_id, user_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s, %s, %s, %s, %s, 'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )


class _Clock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current


@pytest.fixture
def api(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager-a2": ProductIdentity(DB_TENANT_A, _MANAGER_A2, "store_manager", _STORE_A2),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "other-staff": ProductIdentity(DB_TENANT_A, _OTHER_STAFF, "staff", DB_STORE_A),
        "manager-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
    }
    clock = _Clock(datetime(2026, 6, 25, 10, 0, tzinfo=UTC))
    service = PostgresOperationsService(app_conn_factory, now=clock)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        operations_service=service,
    )
    return TestClient(app), clock


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _assign(client, token: str, *, store_id: str, assignee: str, title: str) -> str:
    response = client.post(
        "/v1/staff-tasks",
        headers=_auth(token),
        json={"storeId": store_id, "assigneeId": assignee, "title": title, "dueAt": _DUE_AT},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["item"]["id"])


def _complete(client, token: str, task_id: str):
    return client.patch(f"/v1/staff-tasks/{task_id}", headers=_auth(token), json={"status": "done"})


def _row(pg_admin, task_id: str) -> dict:
    return pg_admin.execute(
        "SELECT status, completed_at, completed_by FROM staff_tasks WHERE id=%s", (task_id,)
    ).fetchone()


def _status(pg_admin, task_id: str) -> str:
    # 완료 열 없이 읽는다. 거절 시험은 상태만 보면 충분하다(완료 열은 상태가 done 일 때만
    # 값을 가질 수 있다는 제약이 별도로 지킨다).
    return pg_admin.execute("SELECT status FROM staff_tasks WHERE id=%s", (task_id,)).fetchone()[
        "status"
    ]


def _daily_task(client, token: str, task_id: str) -> dict:
    response = client.get(
        "/v1/operations/daily-status",
        headers=_auth(token),
        params={"store_id": DB_STORE_A, "date": _BUSINESS_DATE},
    )
    assert response.status_code == 200, response.text
    envelope = response.json()
    matches = [item for item in envelope["data"]["tasks"] if item["id"] == task_id]
    assert len(matches) == 1
    return matches[0]


def _overdue_refs(client, token: str) -> list[str]:
    response = client.get(
        "/v1/operations/daily-status",
        headers=_auth(token),
        params={"store_id": DB_STORE_A, "date": _BUSINESS_DATE},
    )
    return [item["source_ref"] for item in response.json()["data"]["owner_exceptions"]]


def test_daily_status_card_id_is_the_staff_task_id(api, pg_admin):
    client, _ = api
    task_id = _assign(client, "owner", store_id=DB_STORE_A, assignee=_STAFF, title="오픈 점검")

    card = _daily_task(client, "staff", task_id)

    assert card["id"] == task_id
    assert card["status"] == "todo"
    assert card["completed_at"] is None
    assert card["completed_by"] is None


def test_staff_completion_records_who_and_when_and_owner_sees_it(api, pg_admin):
    client, clock = api
    task_id = _assign(client, "owner", store_id=DB_STORE_A, assignee=_STAFF, title="오픈 점검")
    assert f"state:staff_tasks:{task_id}" in _overdue_refs(client, "owner")

    clock.current = datetime(2026, 6, 25, 11, 30, tzinfo=UTC)
    response = _complete(client, "staff", task_id)

    assert response.status_code == 200, response.text
    item = response.json()["item"]
    assert item["status"] == "done"
    assert item["completed_by"] == _STAFF
    assert item["completed_at"].startswith("2026-06-25T11:30:00")
    stored = _row(pg_admin, task_id)
    assert stored["status"] == "done"
    assert stored["completed_by"] == _STAFF
    assert stored["completed_at"] == clock.current

    listed = client.get(
        "/v1/staff-tasks", headers=_auth("owner"), params={"storeId": DB_STORE_A}
    ).json()["items"]
    owner_row = next(row for row in listed if row["id"] == task_id)
    assert owner_row["status"] == "done"
    assert owner_row["completed_by"] == _STAFF

    owner_card = _daily_task(client, "owner", task_id)
    staff_card = _daily_task(client, "staff", task_id)
    for card in (owner_card, staff_card):
        assert card["status"] == "done"
        assert card["assignee_id"] == _STAFF
        assert card["completed_by"] == _STAFF
        assert card["completed_at"].startswith("2026-06-25T11:30:00")
    assert f"state:staff_tasks:{task_id}" not in _overdue_refs(client, "owner")


def test_repeated_completion_is_idempotent_and_keeps_the_first_record(api, pg_admin):
    client, clock = api
    task_id = _assign(client, "owner", store_id=DB_STORE_A, assignee=_STAFF, title="오픈 점검")
    clock.current = datetime(2026, 6, 25, 11, 30, tzinfo=UTC)
    first = _complete(client, "staff", task_id)
    assert first.status_code == 200
    first_stored = _row(pg_admin, task_id)

    clock.current = clock.current + timedelta(hours=2)
    second = _complete(client, "staff", task_id)

    assert second.status_code == 200
    assert second.json()["item"]["status"] == "done"
    assert _row(pg_admin, task_id) == first_stored


def test_owner_marking_done_on_behalf_is_distinguishable_from_staff_completion(api, pg_admin):
    client, _ = api
    task_id = _assign(client, "owner", store_id=DB_STORE_A, assignee=_STAFF, title="마감 점검")

    response = _complete(client, "owner", task_id)

    assert response.status_code == 200
    stored = _row(pg_admin, task_id)
    assert stored["status"] == "done"
    assert stored["completed_by"] == _OWNER
    assert stored["completed_by"] != _STAFF


def test_reopening_clears_the_completion_record(api, pg_admin):
    client, _ = api
    task_id = _assign(client, "owner", store_id=DB_STORE_A, assignee=_STAFF, title="오픈 점검")
    assert _complete(client, "staff", task_id).status_code == 200

    reopened = client.patch(
        f"/v1/staff-tasks/{task_id}", headers=_auth("owner"), json={"status": "todo"}
    )

    assert reopened.status_code == 200
    stored = _row(pg_admin, task_id)
    assert stored["status"] == "todo"
    assert stored["completed_at"] is None
    assert stored["completed_by"] is None


def test_staff_cannot_complete_another_staffs_task(api, pg_admin):
    client, _ = api
    task_id = _assign(client, "owner", store_id=DB_STORE_A, assignee=_OTHER_STAFF, title="남의 일")

    response = _complete(client, "staff", task_id)

    assert response.status_code == 403
    assert _status(pg_admin, task_id) == "todo"


def test_staff_cannot_complete_a_task_in_another_store(api, pg_admin):
    client, _ = api
    task_id = _assign(
        client, "manager-a2", store_id=_STORE_A2, assignee=_STAFF_A2, title="다른 매장 일"
    )

    response = _complete(client, "staff", task_id)

    assert response.status_code == 403
    assert _status(pg_admin, task_id) == "todo"


def test_staff_cannot_complete_a_task_of_another_tenant(api, pg_admin):
    client, _ = api
    task_id = _assign(
        client, "manager-b", store_id=DB_STORE_B, assignee=_STAFF_B, title="다른 회사 일"
    )

    response = _complete(client, "staff", task_id)

    assert 400 <= response.status_code < 500
    assert _status(pg_admin, task_id) == "todo"


def test_staff_cannot_complete_an_unknown_task(api):
    client, _ = api

    response = _complete(client, "staff", str(uuid4()))

    assert response.status_code == 422


def test_staff_whose_membership_ended_cannot_complete_the_task(api, pg_admin):
    client, _ = api
    task_id = _assign(client, "owner", store_id=DB_STORE_A, assignee=_STAFF, title="오픈 점검")
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='ended' WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, _STAFF),
    )

    response = _complete(client, "staff", task_id)

    assert response.status_code == 403
    assert _status(pg_admin, task_id) == "todo"


def test_completion_columns_cannot_describe_an_open_task(pg_admin, _seed):
    task_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO staff_tasks(id, tenant_id, store_id, assignee_id, title, status) "
        "VALUES (%s, %s, %s, %s, 'x', 'todo')",
        (task_id, DB_TENANT_A, DB_STORE_A, _STAFF),
    )

    with pytest.raises(psycopg.errors.CheckViolation):
        pg_admin.execute(
            "UPDATE staff_tasks SET completed_at=now(), completed_by=%s WHERE id=%s",
            (_STAFF, task_id),
        )
    with pytest.raises(psycopg.errors.CheckViolation):
        pg_admin.execute(
            "UPDATE staff_tasks SET status='done', completed_by=%s WHERE id=%s",
            (_STAFF, task_id),
        )


def _as_direct_staff(pg_admin, actor: str) -> None:
    """Supabase JWT 직접 경로로 직원이 접속한 상황을 만든다(트랜잭션 안에서만 유효)."""
    claims = json.dumps({"sub": actor, "app_metadata": {"tenant_id": DB_TENANT_A, "role": "staff"}})
    pg_admin.execute("SET LOCAL ROLE authenticated")
    pg_admin.execute("SELECT set_config('request.jwt.claims', %s, true)", (claims,))


def test_direct_staff_update_cannot_forge_who_completed_the_task(pg_admin, _seed):
    task_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO staff_tasks(id, tenant_id, store_id, assignee_id, title, status) "
        "VALUES (%s, %s, %s, %s, 'x', 'todo')",
        (task_id, DB_TENANT_A, DB_STORE_A, _STAFF),
    )

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with pg_admin.transaction():
            _as_direct_staff(pg_admin, _STAFF)
            pg_admin.execute(
                "UPDATE staff_tasks SET status='done', completed_at=now(), completed_by=%s "
                "WHERE id=%s",
                (_OWNER, task_id),
            )

    with pg_admin.transaction():
        _as_direct_staff(pg_admin, _STAFF)
        pg_admin.execute(
            "UPDATE staff_tasks SET status='done', completed_at=now(), completed_by=%s WHERE id=%s",
            (_STAFF, task_id),
        )
    assert _row(pg_admin, task_id)["completed_by"] == _STAFF
