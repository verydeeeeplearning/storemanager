"""구성원 명부 — **누가 합류했는지 볼 수 있는가** (PLAN_54 C4 Phase 6).

## 무엇이 있었나 (실측 2026-08-23)

C4 Phase 2 가 초대 링크를 열어 사람이 실제로 합류할 수 있게 됐다. 그런데 **합류한 사람을
보는 경로가 없었다.** 있는 것은 `GET /v1/control/memberships` 하나인데, 그것은 명부가
아니다:

    WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active'
                          ^^^^^^^^^^^^^^^^^^^^^^^^  호출자 자신

🔒 **그래서 그 엔드포인트를 넓히지 않는다.** 소비자(`StaffAccount`)가 *"내 역할과 소속"*
   으로 쓰고 있고, 그 화면의 의미가 자기 것만 온다는 사실에 기대어 있다. 넓히면 점주의
   "내 계정" 화면에 남의 이름이 뜬다. 명부는 **별도 엔드포인트**다.

## 이 파일이 고정하는 것

  · 명부는 **테넌트 전체**를 보여 준다(자기 자신만이 아니다).
  · 점주는 `staff` 행이 **없다** — 가입이 만드는 것은 멤버십뿐이다. INNER JOIN 을 쓰면
    점주가 **자기 명부에서 사라진다.**
  · 매니저는 **자기 매장만** 본다. 초대할 수 있는 범위와 볼 수 있는 범위를 맞춘다.
  · 직원·감사자는 못 본다 — 동료 명부는 그들의 일이 아니다.
  · 응답에 **인증 `actor_id` 를 싣지 않는다.** 화면이 필요로 하는 것은 "이게 나인가"
    뿐이고, 그 판정은 서버가 한다.
"""

from __future__ import annotations

from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.control_plane import PostgresControlPlaneService
from src.infrastructure.api.main import create_app
from src.infrastructure.api.product_approvals import PostgresProductApprovalService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-6666-4666-8666-666666666666"
_OWNER = "owner-a"
_HQ = "hq-a"
_MANAGER = "manager-a"
_STAFF = "staff-a"
_AUDITOR = "auditor-a"
_A2_STAFF = "staff-a2"
_TENANT_B_OWNER = "owner-b"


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
    service = PostgresControlPlaneService(app_conn_factory)

    def resolve(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown test token") from exc

    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=resolve,
        control_plane_service=service,
        product_approval_service=PostgresProductApprovalService(app_conn_factory),
    )
    return TestClient(app)


@pytest.fixture
def _seed(seed_tenants, pg_admin):
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, '2호점')",
        (_STORE_A2, DB_TENANT_A),
    )
    memberships = (
        # 🔒 점주는 가입 시점에 `store_id` 가 NULL 이다(매장이 아직 없다). 여기서는 매장을
        #    고른 뒤의 점주를 그리므로 STORE_A 를 준다 — NULL 범위는 `hq` 가 맡는다.
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _HQ, None, "hq_admin"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_A, _A2_STAFF, _STORE_A2, "staff"),
        (DB_TENANT_B, _TENANT_B_OWNER, DB_STORE_B, "owner"),
    )
    for tenant_id, user_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s, %s, %s, %s, %s, 'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )
    # 🔴 **`staff` 행은 초대 수락이 만든다.** 점주·본사는 그 경로로 들어오지 않았으므로
    #    행이 없다 — 실제 DB 에서도 그렇다(실측: 멤버십 1행, staff 0행).
    for staff_id, name in ((_STAFF, "김직원"), (_A2_STAFF, "박이호"), (_MANAGER, "이매니저")):
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,role,employment_status) "
            "VALUES (%s,%s,%s,%s,'staff','employed')",
            (str(uuid4()), DB_TENANT_A, staff_id, name),
        )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _roster(client: TestClient, token: str) -> list[dict[str, object]]:
    response = client.get("/v1/control/members", headers=_auth(token))
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert isinstance(items, list)
    return items


def _stores(client: TestClient, token: str) -> list[dict[str, object]]:
    response = client.get("/v1/stores", headers=_auth(token))
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert isinstance(items, list)
    return items


def test_the_roster_shows_everyone_not_just_the_caller(client):
    """🔴 이것이 없어서 점주는 **자기 워크스페이스에 누가 있는지** 볼 수 없었다."""

    roster = _roster(client, "owner")

    assert len(roster) == 6, f"테넌트 A 의 멤버십 6행이 다 나와야 한다: {roster}"
    assert {str(item["role"]) for item in roster} == {
        "owner",
        "hq_admin",
        "store_manager",
        "staff",
        "auditor",
    }

    # 🔒 양성 대조 — 기존 자기범위 엔드포인트는 **여전히 1행**이다. 둘이 같아지면
    #    `StaffAccount`("내 역할과 소속")가 남의 이름을 그린다.
    mine = client.get("/v1/control/memberships", headers=_auth("owner"))
    assert len(mine.json()["items"]) == 1


def test_the_owner_appears_even_without_a_staff_row(client):
    """🔴 `staff` 를 INNER JOIN 하면 **점주가 자기 명부에서 사라진다.**

    가입이 만드는 것은 멤버십 한 행뿐이고 `staff` 행은 **초대 수락**이 만든다. 점주는 그
    경로로 들어오지 않았다. 사라진 결과는 오류가 아니라 *"목록에 내가 없다"* 라는 조용한
    이상이라 화면만 보면 원인을 못 찾는다.
    """

    roster = _roster(client, "owner")
    owner = next(item for item in roster if item["role"] == "owner")

    assert owner["is_self"] is True
    assert owner["name"] is None, "점주에게 없는 이름을 지어내지 않는다"

    # 🔒 양성 대조 — 이름이 있는 사람은 실제로 이름이 실린다. 이게 없으면 위 단언은
    #    "JOIN 이 통째로 죽어도 통과" 한다.
    staff = next(item for item in roster if item["role"] == "staff" and item["is_self"] is False)
    assert staff["name"] in {"김직원", "박이호"}


def test_the_roster_carries_the_store_a_member_belongs_to(client):
    """매장 이름이 없으면 다점포 점주는 **누가 어느 가게 사람인지** 모른다."""

    roster = _roster(client, "owner")

    by_role = {str(item["role"]): item for item in roster}
    assert by_role["store_manager"]["store_name"] == "A1"
    assert by_role["hq_admin"]["store_id"] is None, "테넌트 전역 멤버십은 매장이 없다"
    assert by_role["hq_admin"]["store_name"] is None

    a2 = next(item for item in roster if item["store_id"] == _STORE_A2)
    assert a2["store_name"] == "2호점"


def test_the_roster_stops_at_the_tenant_boundary(client):
    """🔒 명부는 사람 목록이다 — 새면 다른 사업자의 직원 이름이 넘어간다."""

    assert all(item["name"] != "김직원" for item in _roster(client, "tenant-b"))
    assert len(_roster(client, "tenant-b")) == 1

    # 🔒 양성 대조 — A 쪽에서는 그 사람이 실제로 보인다(질의 자체가 죽은 게 아니다).
    assert any(item["name"] == "김직원" for item in _roster(client, "owner"))


def test_a_store_manager_sees_only_their_own_store(client):
    """볼 수 있는 범위를 **초대할 수 있는 범위**에 맞춘다.

    매니저는 자기 매장에 직원을 부를 수 있으므로 거기 누가 있는지 알아야 한다 — 중복
    초대를 막는 것이 그 화면의 일이다. 반대로 다른 매장 직원·점주 계정까지 보이는 것은
    무엇으로도 정당화되지 않는 확대다.
    """

    roster = _roster(client, "manager")

    assert {item["store_id"] for item in roster} == {DB_STORE_A}
    assert all(item["name"] != "박이호" for item in roster), "2호점 직원이 새어 나왔다"

    # 🔒 양성 대조 — 점주에게는 그 사람이 보인다. 매니저 목록이 그냥 좁은 게 아니라
    #    **매니저라서** 좁은 것임을 이 대조가 보인다.
    assert any(item["name"] == "박이호" for item in _roster(client, "owner"))


def test_scope_partition_is_explicit_for_hq_owner_manager_staff_and_auditor(client):
    """IAM-03: tenant-wide and store-bound roles have different store sets.

    The roster is readable only by admins/managers, so `/v1/stores` is the positive
    scope surface for staff and auditors.  Keeping both surfaces here prevents a
    future role-table change from widening one while the other stays narrow.
    """

    expected = {
        "owner": {DB_STORE_A, _STORE_A2},
        "hq": {DB_STORE_A, _STORE_A2},
        "manager": {DB_STORE_A},
        "staff": {DB_STORE_A},
        "auditor": {DB_STORE_A},
        "tenant-b": {DB_STORE_B},
    }

    for token, store_ids in expected.items():
        assert {str(item["id"]) for item in _stores(client, token)} == store_ids

    # A manager's roster follows the same store boundary as their store list.
    assert {item["store_id"] for item in _roster(client, "manager")} == {DB_STORE_A}
    # HQ is tenant-wide even though its membership row has no store_id.
    assert {item["store_id"] for item in _roster(client, "hq")} == {
        DB_STORE_A,
        _STORE_A2,
        None,
    }


def test_other_store_and_other_tenant_lifecycle_requests_have_zero_effect(client):
    """IAM-03: a scope miss is a hard denial and leaves the target unchanged."""

    before = _roster(client, "owner")
    other_store_member = next(item for item in before if item["name"] == "박이호")
    response = client.post(
        f"/v1/control/members/{other_store_member['id']}/end",
        headers=_auth("manager"),
        json={"reason": "타 매장 종료 시도"},
    )
    assert response.status_code == 403, response.text

    # A tenant-B principal cannot even address a tenant-A membership id.
    response = client.post(
        f"/v1/control/members/{other_store_member['id']}/end",
        headers=_auth("tenant-b"),
        json={"reason": "타 테넌트 종료 시도"},
    )
    assert response.status_code == 404, response.text

    after = _roster(client, "owner")
    unchanged = next(item for item in after if item["id"] == other_store_member["id"])
    assert unchanged["status"] == "active"


def test_last_tenant_owner_cannot_be_ended_from_the_roster(client):
    """IAM-03: owner protection counts people, not duplicate grant rows."""

    owner = next(item for item in _roster(client, "owner") if item["role"] == "owner")
    response = client.post(
        f"/v1/control/members/{owner['id']}/end",
        headers=_auth("owner"),
        json={"reason": "마지막 owner 종료 시도"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "last_tenant_owner"

    still_active = next(item for item in _roster(client, "owner") if item["id"] == owner["id"])
    assert still_active["status"] == "active"


def test_group_brand_transfer_fields_and_roles_are_not_an_implicit_scope_change(client):
    """IAM-03: Group/brand transfer needs a separately approved contract."""

    member = next(item for item in _roster(client, "owner") if item["name"] == "김직원")
    base = {"expectedRole": "staff", "role": "staff", "reason": "조직 범위 확인"}

    unsupported_role = client.post(
        f"/v1/control/members/{member['id']}/role",
        headers=_auth("owner"),
        json={**base, "role": "group_admin"},
    )
    assert unsupported_role.status_code == 422, unsupported_role.text

    unsupported_transfer = client.post(
        f"/v1/control/members/{member['id']}/role",
        headers=_auth("owner"),
        json={**base, "brandId": "brand-transfer", "groupId": "group-transfer"},
    )
    assert unsupported_transfer.status_code == 422, unsupported_transfer.text

    unchanged = next(item for item in _roster(client, "owner") if item["id"] == member["id"])
    assert unchanged["role"] == "staff" and unchanged["status"] == "active"


def test_the_caller_always_sees_themselves(client, pg_admin):
    """🔒 매장 범위로 좁힐 때 **본인 행이 빠질 수 있다.**

    매니저 멤버십은 `store_id` 가 NULL 일 수 있고(초대 경로는 항상 채우지만 제약이 막지
    않는다), 그러면 매장 필터가 자기 행까지 걸러 낸다. 결과는 **"구성원 0명"** 이고,
    화면은 그것을 *"정상이 아닙니다"* 로 그린다 — 멀쩡한 매니저에게 고장 신호를 준다.

    명부에 최소한 본인이 있어야 그 0명 문구가 실제 이상 신호로 쓰인다.
    """

    pg_admin.execute(
        "UPDATE tenant_memberships SET store_id=NULL WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, _MANAGER),
    )

    roster = _roster(client, "manager")

    assert len(roster) == 1, f"매장 없는 매니저가 자기 자신도 못 본다: {roster}"
    assert roster[0]["is_self"] is True


def test_staff_and_auditors_cannot_read_the_roster(client):
    """동료 명부는 직원의 일이 아니다 — 근무표에서 필요한 것은 이미 따로 준다."""

    for token in ("staff", "auditor"):
        response = client.get("/v1/control/members", headers=_auth(token))
        assert response.status_code == 403, f"{token} 가 명부를 읽었다"


def test_the_payload_never_carries_the_auth_actor_id(client):
    """🔒 화면이 필요한 것은 *"이게 나인가"* 뿐이고 그 판정은 **서버가** 한다.

    인증 주체 id 를 브라우저로 내보내면 명부가 계정 식별자 목록이 된다 — 이 레포는
    트레이스에서도 `actor_id` 를 내보내지 않는다(`test_trace_schema`).
    """

    roster = _roster(client, "owner")

    for item in roster:
        assert _OWNER not in str(list(item.values())), f"actor_id 가 실렸다: {item}"
        assert "user_id" not in item

    assert sum(1 for item in roster if item["is_self"]) == 1, (
        "'나' 는 정확히 하나여야 한다 — 0이면 화면이 나를 못 찾고, 둘이면 남을 나라고 한다"
    )


def test_ended_membership_remains_visible_as_inactive(client) -> None:
    """PLAN_66 IAM-01 replaces the missing-writer sensor with its real API consumer."""
    before = _roster(client, "owner")
    member = next(row for row in before if row["name"] == "김직원")
    response = client.post(
        f"/v1/control/members/{member['id']}/end",
        headers=_auth("owner"),
        json={"reason": "매장 소속 종료"},
    )
    assert response.status_code == 200, response.text
    after = _roster(client, "owner")
    ended = next(row for row in after if row["id"] == member["id"])
    assert ended["status"] == "inactive"
    assert len(after) == len(before)
