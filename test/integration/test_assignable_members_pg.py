"""업무를 **누구에게** 지시할 수 있는가 (PLAN_54 C5 Phase 6).

## 🔴 무엇이 있었나 (실측 2026-08-23)

`POST /v1/staff-tasks` 는 `assigneeId` 를 요구하고, 백엔드는 그것을 이렇게 검사한다:

    SELECT 1 FROM tenant_memberships
    WHERE tenant_id=%s AND store_id=%s AND user_id=%s AND status='active'

즉 `assigneeId` = **인증 주체 id**(`tenant_memberships.user_id`)다. 그런데 그 값을 화면에
알려 주는 엔드포인트가 **하나도 없었다.**

가장 가까운 것이 C4 Phase 6 의 구성원 명부인데, 그것은 **일부러** 빼고 있다:

    🔒 인증 `actor_id` 를 싣지 않는다. 화면이 필요로 하는 것은 "이게 나인가" 뿐이고
       그 판정(`is_self`)은 여기서 끝낸다.

그 판단은 그 화면에 대해서는 옳다. 그래서 **명부를 넓히지 않는다** — 넓히면 id 가 필요 없는
소비자에게까지 id 가 간다. 대신 목적이 다른 좁은 문을 낸다: *"이 매장에서 업무를 받을 수
있는 사람"*.

## 🔒 이 파일이 고정하는 핵심

**돌려준 id 는 그대로 지시에 쓸 수 있어야 한다.** 목록을 만드는 규칙과 지시를 받는 규칙이
어긋나면 증상이 둘 다 나쁘다 — 좁으면 고를 수 있는 사람이 조용히 사라지고, 넓으면 폼을 다
채운 뒤에 403 을 본다. 그래서 **돌려준 전원**을 실제로 지시에 꽂아 본다.

이 레포는 같은 병을 이미 겪었다 — 모든 동의에 철회 버튼을 달았는데 백엔드는 본인만
허용해서 100% 실패하는 버튼이 됐다([[ui-capability-vs-backend-authority]]).
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.control_plane import PostgresControlPlaneService
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operations import PostgresOperationsService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-7777-4777-8777-777777777777"
_OWNER = "assign-owner-a"
_HQ = "assign-hq-a"
_MANAGER = "assign-manager-a"
_STAFF = "assign-staff-a"
_STAFF_LEFT = "assign-staff-gone"
_AUDITOR = "assign-auditor-a"
_A2_STAFF = "assign-staff-a2"
_TENANT_B_OWNER = "assign-owner-b"


@pytest.fixture
def client(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "hq": ProductIdentity(DB_TENANT_A, _HQ, "hq_admin"),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _TENANT_B_OWNER, "owner", DB_STORE_B),
    }

    def resolve(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown test token") from exc

    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=resolve,
        control_plane_service=PostgresControlPlaneService(app_conn_factory),
        operations_service=PostgresOperationsService(app_conn_factory),
    )
    return TestClient(app)


@pytest.fixture
def _seed(seed_tenants, pg_admin):
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, '2호점')",
        (_STORE_A2, DB_TENANT_A),
    )
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner", "active"),
        (DB_TENANT_A, _HQ, None, "hq_admin", "active"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager", "active"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff", "active"),
        # 🔒 나간 사람. 백엔드가 `status='active'` 를 요구하므로 목록에도 없어야 한다.
        (DB_TENANT_A, _STAFF_LEFT, DB_STORE_A, "staff", "revoked"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor", "active"),
        (DB_TENANT_A, _A2_STAFF, _STORE_A2, "staff", "active"),
        (DB_TENANT_B, _TENANT_B_OWNER, DB_STORE_B, "owner", "active"),
    )
    for tenant_id, user_id, store_id, role, status in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (str(uuid4()), tenant_id, user_id, store_id, role, status),
        )
    for staff_id, name in ((_STAFF, "김직원"), (_A2_STAFF, "박이호"), (_MANAGER, "이매니저")):
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,role,employment_status) "
            "VALUES (%s,%s,%s,%s,'staff','employed')",
            (str(uuid4()), DB_TENANT_A, staff_id, name),
        )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _assignables(client: TestClient, token: str, store_id: str) -> list[dict[str, Any]]:
    response = client.get(
        f"/v1/control/assignable-members?storeId={store_id}", headers=_auth(token)
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert isinstance(items, list)
    return items


def test_the_owner_can_learn_who_may_receive_work(client):
    """🔴 이 값이 없어서 업무 지시 화면을 만들 수 없었다."""

    items = _assignables(client, "owner", DB_STORE_A)

    assert {str(item["assignee_id"]) for item in items} == {_OWNER, _MANAGER, _STAFF}, items
    # 이름은 초대 수락이 만든 `staff` 행에서 온다. 점주에게는 그 행이 없다 — **없음을
    # 지어내지 않는다**(null 이지 빈 문자열이 아니다).
    by_id = {str(item["assignee_id"]): item for item in items}
    assert by_id[_STAFF]["name"] == "김직원"
    assert by_id[_OWNER]["name"] is None
    assert by_id[_STAFF]["role"] == "staff"
    # 🔒 이름 없는 자리를 역할 배지로 메우면 선택지에 "ADMIN · 본사" 가 사람처럼 뜬다.
    #    자기 자신은 화면이 "나" 라고 부를 수 있어야 한다.
    assert by_id[_OWNER]["is_self"] is True
    assert by_id[_STAFF]["is_self"] is False


def test_every_returned_member_is_actually_assignable(client):
    """🔒 **이것이 이 파일의 핵심이다.**

    목록을 만드는 규칙과 `_require_active_store_member` 가 어긋나면, 화면은 고를 수 있는데
    저장이 403 이 된다. 폼을 다 채운 뒤에야 나오므로 사용자에게는 원인이 안 보인다.
    그래서 **전원**을 실제로 꽂아 본다 — 표본이 아니라 전수다.
    """

    items = _assignables(client, "owner", DB_STORE_A)
    assert items, "열거가 0건이면 아래 순회는 무엇이든 통과한다"

    for item in items:
        created = client.post(
            "/v1/staff-tasks",
            headers=_auth("owner"),
            json={
                "storeId": DB_STORE_A,
                "assigneeId": item["assignee_id"],
                "title": f"마감 청소 — {item['assignee_id']}",
            },
        )
        assert created.status_code == 201, (
            f"목록이 준 {item['assignee_id']!r} 를 지시에 쓸 수 없다: {created.text}"
        )


def test_a_revoked_member_cannot_be_handed_work(client):
    """⬜ 양성 대조 — 위 검사는 목록이 **좁아도** 통과한다. 빠진 사람이 실제로 거부되는지를
    반대편에서 확인한다. 나간 사람이 목록에 남으면 지시가 허공으로 간다.
    """

    assert _STAFF_LEFT not in {
        str(item["assignee_id"]) for item in _assignables(client, "owner", DB_STORE_A)
    }

    refused = client.post(
        "/v1/staff-tasks",
        headers=_auth("owner"),
        json={"storeId": DB_STORE_A, "assigneeId": _STAFF_LEFT, "title": "마감 청소"},
    )

    assert refused.status_code == 403, refused.text


def test_an_auditor_is_left_out_on_purpose(client):
    """⬜ **등재된 좁힘.** 이 목록은 백엔드가 받아 주는 것보다 **일부러 좁다.**

    `_require_active_store_member` 는 매장의 active 멤버면 감사자도 통과시킨다 — 즉
    감사자에게 지시를 만드는 것은 **가능하다**(아래에서 201 로 확인한다). 그런데
    `update_staff_task` 의 `TASK_UPDATE_ROLES` 에 감사자가 없어서 **본인이 그 업무를
    영원히 끝낼 수 없다.** 만들 수는 있는데 끝낼 수 없는 일을 고르게 두지 않는다.

    🔒 그래서 이 파일의 핵심 검사(*"돌려준 전원은 지시할 수 있다"*)는 **한 방향만**
       주장한다. 반대 방향을 함께 주장하면 이 좁힘이 위반이 된다 — 여기서 이유와 함께
       등재해 두면, 감사자를 넣기로 결정이 바뀔 때 이 테스트가 그 자리를 지목한다.
    """

    assert _AUDITOR not in {
        str(item["assignee_id"]) for item in _assignables(client, "owner", DB_STORE_A)
    }

    # 백엔드는 받아 준다 — 목록이 좁은 것이지 저장이 막힌 것이 아니다.
    created = client.post(
        "/v1/staff-tasks",
        headers=_auth("owner"),
        json={"storeId": DB_STORE_A, "assigneeId": _AUDITOR, "title": "마감 청소"},
    )
    assert created.status_code == 201, created.text

    # 🔒 그리고 그 감사자는 자기 업무를 진행할 수 없다 — 이것이 좁힌 이유다.
    stuck = client.patch(
        f"/v1/staff-tasks/{created.json()['item']['id']}",
        headers=_auth("auditor"),
        json={"status": "done"},
    )
    assert stuck.status_code == 403, stuck.text


def test_a_manager_sees_only_their_own_store(client):
    """🔒 볼 수 있는 범위를 **지시할 수 있는 범위**에 맞춘다 (명부와 같은 규칙)."""

    assert {str(item["assignee_id"]) for item in _assignables(client, "manager", DB_STORE_A)} == {
        _OWNER,
        _MANAGER,
        _STAFF,
    }

    denied = client.get(
        f"/v1/control/assignable-members?storeId={_STORE_A2}", headers=_auth("manager")
    )

    assert denied.status_code == 403, denied.text


def test_the_hq_admin_reaches_every_store(client):
    """⬜ 양성 대조 — 위 403 이 *"매장 범위"* 때문인지 *"항상 막힘"* 인지 가른다."""

    assert {str(item["assignee_id"]) for item in _assignables(client, "hq", _STORE_A2)} == {
        _A2_STAFF
    }


@pytest.mark.parametrize("token", ["staff", "auditor"])
def test_people_who_cannot_assign_work_cannot_read_the_list(client, token):
    """직원이 동료 목록을 받아 갈 이유가 없다 — 지시를 낼 수 없는 역할이다."""

    response = client.get(
        f"/v1/control/assignable-members?storeId={DB_STORE_A}", headers=_auth(token)
    )

    assert response.status_code == 403, response.text


def test_another_tenants_store_is_invisible(client):
    """🔒 `403` 을 정확히 요구한다 — `in {403, 404}` 로 두면 **라우트가 없어도** 통과한다.

    (이 레포에서 실제로 그렇게 공허하게 통과한 검사가 있었다.)
    """

    response = client.get(
        f"/v1/control/assignable-members?storeId={DB_STORE_B}", headers=_auth("owner")
    )

    assert response.status_code == 403, response.text
