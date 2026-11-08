"""다른 매장에도 소속된 구성원을 명부에서 알린다 (P71-F022).

초대를 수락한 사람은 이전 매장 멤버십이 남은 채 새 매장 멤버십을 받는다. 이전 매장 멤버십을
자동으로 끝내지 않는 것은 사람이 정할 일이기 때문이다. 그런데 명부에는 그 사실이 보이지 않아서
이전 매장 점주가 직원이 옮겼는지 알 방법이 없었다. 이 파일은 명부가 다른 활성 매장 소속을
알려 주는지, 그리고 그 정보가 매장 범위를 넘어 새지 않는지를 확인한다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_member_roster_pg import (
    _A2_STAFF,
    _STAFF,
    _STORE_A2,
    _auth,
)
from test.integration.test_member_roster_pg import _seed as _seed  # noqa: F401
from test.integration.test_member_roster_pg import client as client  # noqa: F401

pytestmark = pytest.mark.integration


def _also_in_a2(pg_admin: Any, *, status: str = "active") -> None:
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
        "VALUES (%s, %s, %s, %s, 'staff', %s)",
        (str(uuid4()), DB_TENANT_A, _STAFF, _STORE_A2, status),
    )


def _rows(client: TestClient, token: str) -> list[dict[str, Any]]:
    response = client.get("/v1/control/members", headers=_auth(token))
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def _staff_rows(rows: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    return [row for row in rows if row["name"] == name]


def test_the_owner_sees_which_other_stores_a_member_still_belongs_to(
    client: TestClient, pg_admin: Any
) -> None:
    _also_in_a2(pg_admin)

    rows = _staff_rows(_rows(client, "owner"), "김직원")

    assert len(rows) == 2
    by_store = {row["store_id"]: row for row in rows}
    assert by_store[DB_STORE_A]["other_active_store_count"] == 1
    assert by_store[DB_STORE_A]["other_active_store_names"] == ["2호점"]
    assert by_store[_STORE_A2]["other_active_store_count"] == 1
    assert by_store[_STORE_A2]["other_active_store_names"] == [by_store[DB_STORE_A]["store_name"]]


def test_a_member_of_one_store_has_no_notice(client: TestClient) -> None:
    for token in ("owner", "manager"):
        (row,) = _staff_rows(_rows(client, token), "김직원")
        assert row["other_active_store_count"] == 0
        assert row["other_active_store_names"] == []


def test_a_store_manager_learns_that_there_is_another_store_but_not_which(
    client: TestClient, pg_admin: Any
) -> None:
    _also_in_a2(pg_admin)

    rows = _staff_rows(_rows(client, "manager"), "김직원")

    # 매니저는 자기 매장 행만 본다.
    assert [row["store_id"] for row in rows] == [DB_STORE_A]
    assert rows[0]["other_active_store_count"] == 1
    assert rows[0]["other_active_store_names"] == []


def test_an_ended_membership_in_another_store_is_not_counted(
    client: TestClient, pg_admin: Any
) -> None:
    _also_in_a2(pg_admin, status="inactive")

    for token in ("owner", "manager"):
        rows = [
            row
            for row in _staff_rows(_rows(client, token), "김직원")
            if row["store_id"] == DB_STORE_A
        ]
        assert rows[0]["other_active_store_count"] == 0
    inactive = [
        row for row in _staff_rows(_rows(client, "owner"), "김직원") if row["store_id"] == _STORE_A2
    ]
    assert inactive[0]["other_active_store_count"] == 0


def test_the_notice_never_names_a_member_of_a_different_person(
    client: TestClient, pg_admin: Any
) -> None:
    _also_in_a2(pg_admin)

    (other,) = _staff_rows(_rows(client, "owner"), "박이호")

    assert other["store_id"] == _STORE_A2
    assert other["other_active_store_count"] == 0
    assert _A2_STAFF not in str(other)


def test_two_grants_in_the_same_other_store_count_as_one_store(
    client: TestClient, pg_admin: Any
) -> None:
    _also_in_a2(pg_admin)
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
        "VALUES (%s, %s, %s, %s, 'store_manager', 'active')",
        (str(uuid4()), DB_TENANT_A, _STAFF, _STORE_A2),
    )

    rows = [
        row
        for row in _staff_rows(_rows(client, "owner"), "김직원")
        if row["store_id"] == DB_STORE_A
    ]

    assert rows[0]["other_active_store_count"] == 1
    assert rows[0]["other_active_store_names"] == ["2호점"]
