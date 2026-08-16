"""지도 후보 제시·확정 — 실 PostgreSQL (PLAN_49 M2 · `31` §2 · `23` §2.3.2).

## 🔒 이 파일이 지키는 것

- **제시는 자동, 확정은 사용자다** (`31` §3 규칙 7 · ADR-05). 서버는 후보를 만들 뿐
  고르지 않는다. 그래서 `map_state` 는 자동으로 `MATCH_CONFIRMED` 에 닿지 않는다.
- **본 적 없는 후보는 확정할 수 없다.** 임의 `placeRef` 를 받으면 제시된 적 없는 좌표가
  매장에 박히고, 그건 자동 확정 금지를 사용자 입력으로 우회하는 것과 같다.
- **지도 실패가 등록을 되돌리지 않는다.** 지도는 등록의 전제가 아니라 다음 단계다 —
  여기서 예외를 올리면 지도 API 장애가 곧 **가입 중단**이 된다.
- **후보는 갈아 끼운다.** 다시 검색했다는 것은 앞 목록이 틀렸다는 뜻이다. 누적하면
  틀린 후보가 화면에 남고, 그중 하나를 고르면 그게 확정된다.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.interfaces.ports.onboarding import MapCandidate
from src.domain.services.grace_period import GracePolicy
from src.infrastructure.api.main import create_app
from src.infrastructure.api.onboarding import PostgresOnboardingService
from src.infrastructure.drivers.onboarding_mock import (
    MockMapSearchAdapter,
    MockPaymentGatewayAdapter,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "map-owner"
_STAFF = "map-staff"
_OWNER_B = "map-owner-b"
_PEPPER = "integration-pepper-long-enough"
_DEV_ENV = {"APP_ENV": "dev"}


class _ScriptedMap:
    """질의별 응답을 지정하는 지도 어댑터. 기본은 0건."""

    def __init__(self, answers: dict[str, tuple[MapCandidate, ...]] | None = None) -> None:
        self.answers = answers or {}
        self.queries: list[str] = []

    def search(self, *, query: str, limit: int = 5) -> tuple[MapCandidate, ...]:
        self.queries.append(query)
        return self.answers.get(query, ())


class _BrokenMap:
    def search(self, *, query: str, limit: int = 5) -> tuple[MapCandidate, ...]:
        raise RuntimeError("map upstream is down")


def _candidate(ref: str) -> MapCandidate:
    return MapCandidate(place_ref=ref, name=f"{ref} 매장", address="서울 성동구 성수동 1")


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
        "VALUES (%s,%s,'A1','STORE_DRAFT'),(%s,%s,'B1','STORE_DRAFT')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor, store_id, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_B, _OWNER_B, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor, store_id, role),
        )
    return True


def _client(app_conn_factory, admin_conn_factory, map_search) -> TestClient:
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }
    service = PostgresOnboardingService(
        app_conn_factory,
        billing_conn_factory=admin_conn_factory,
        payment_gateway=MockPaymentGatewayAdapter(env=_DEV_ENV),
        map_search=map_search,
        grace_policy=GracePolicy(),
        phone_pepper=_PEPPER,
    )
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            onboarding_service=service,
        )
    )


def _auth(token: str = "owner") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _post_store(client: TestClient, *, name: str = "성수점", address: str = "서울 성동구 성수동 1"):
    """생성 응답 그 자체. 🔒 이 시점에는 지도 검색이 **아직 안 돌았다** (`31` §2.2)."""
    response = client.post(
        "/v1/onboarding/stores", headers=_auth(), json={"name": name, "address": address}
    )
    assert response.status_code == 200, response.text
    return response.json()["store"]


def _refetch(client: TestClient, store_id: str):
    listing = client.get("/v1/onboarding/stores", headers=_auth())
    assert listing.status_code == 200, listing.text
    found = [item for item in listing.json()["items"] if item["id"] == store_id]
    assert found, f"{store_id} 가 목록에 없다"
    return found[0]


def _create(client: TestClient, *, name: str = "성수점", address: str = "서울 성동구 성수동 1"):
    """생성 **후 재조회**. 자동 제시는 응답을 막지 않으므로 결과는 다음 조회에서 보인다."""
    return _refetch(client, _post_store(client, name=name, address=address)["id"])


class TestTheResponseIsNotBlocked:
    """`31` §2.2 — *"지도 검색은 응답을 막지 않는 백그라운드 작업이다"*.

    🔒 동기로 두면 지도 API 지연이 곧 **가입 화면의 지연**이 된다. 신규 가입은 이탈이
       가장 심한 구간이라, 여기서 초 단위를 잃는 것은 그냥 사용자를 잃는 것이다.
    """

    def test_the_create_response_does_not_carry_candidates_yet(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        immediate = _post_store(client)

        assert immediate["mapState"] == "MATCH_PENDING"
        assert immediate["candidates"] == []
        assert immediate["mapSearchAttempted"] is False

    def test_the_listing_can_also_say_the_search_never_ran(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """🔒 **목록 질의도** "아직 안 돌았다"를 말할 수 있어야 한다.

        생성 응답(`_store_by_id`)과 목록(`_stores`)은 **다른 SQL** 이다. 위 테스트가
        `False` 를 확인하는 곳은 생성 응답뿐이고, 목록은 검색이 끝난 뒤라 언제나 `True`
        였다 — 그래서 목록 쪽 투영을 `true` 상수로 바꿔도 스위트가 통과했다(뮤테이션 A4).

        정작 화면이 폴링 여부를 정하며 보는 것은 **목록**이다. 목록이 항상 "시도했다"고
        답하면 스켈레톤이 한 번도 뜨지 않고, 검색 중인 매장이 **못 찾은 매장**으로 보인다.

        시드 매장은 배경 작업을 거치지 않고 들어온 행이라 그 상태를 그대로 재현한다 —
        가져오기로 만든 매장, 그리고 예약 직후 프로세스가 죽은 경우가 실제로 이 모습이다.
        """
        client = _client(app_conn_factory, admin_conn_factory, _ScriptedMap())

        assert _refetch(client, DB_STORE_A)["mapSearchAttempted"] is False

    def test_the_search_still_runs_without_the_user_asking(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """🔒 공허한 통과 방지 — 비동기로 옮긴 것이 **안 하는 것**이 되면 안 된다."""
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        store = _refetch(client, _post_store(client)["id"])

        assert store["mapState"] == "MATCH_SUGGESTED"
        assert store["candidates"], "배경 작업이 돌지 않았다 — 비동기가 곧 미실행이 됐다"
        assert store["mapSearchAttempted"] is True

    def test_a_failed_search_is_still_marked_as_attempted(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """🔒 실패해도 시도 스탬프는 찍힌다 — 안 찍으면 화면이 **영원히 폴링**한다.

        `MATCH_PENDING` 하나로는 "아직 안 돌았다"와 "돌았는데 실패했다"가 구분되지 않는다.
        """
        client = _client(app_conn_factory, admin_conn_factory, _BrokenMap())
        store = _refetch(client, _post_store(client)["id"])

        assert store["mapState"] == "MATCH_PENDING"
        assert store["mapSearchAttempted"] is True, "실패가 무한 폴링이 된다"

    def test_finding_nothing_is_also_attempted(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        client = _client(app_conn_factory, admin_conn_factory, _ScriptedMap())
        store = _refetch(client, _post_store(client)["id"])

        assert store["mapState"] == "MATCH_PENDING"
        assert store["candidates"] == []
        assert store["mapSearchAttempted"] is True


class TestAutomaticSuggestion:
    def test_creating_a_store_suggests_candidates_without_user_action(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """`31` §2.1 M0 — *"사용자 조작 없이 즉시 실행"*."""
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        store = _create(client)

        assert store["mapState"] == "MATCH_SUGGESTED"
        assert len(store["candidates"]) >= 2, "후보가 한 건이면 UI 가 확정으로 취급하기 쉽다"
        assert {c["origin"] for c in store["candidates"]} == {"AUTO_ADDRESS"}

    def test_it_falls_back_to_the_trade_name_when_the_address_finds_nothing(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """`31` §2.1 — *"주소 있으면 주소검색 우선 → 부족 시 상호검색"*."""
        scripted = _ScriptedMap({"연남점": (_candidate("by-name"),)})
        client = _client(app_conn_factory, admin_conn_factory, scripted)

        store = _create(client, name="연남점", address="서울 마포구 연남동 9")

        assert scripted.queries == ["서울 마포구 연남동 9", "연남점"]
        assert [c["origin"] for c in store["candidates"]] == ["AUTO_NAME"]

    def test_zero_candidates_is_not_an_error(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """신축·미등록 상가가 실제로 있다. 그때 사용자는 직접 검색한다."""
        client = _client(app_conn_factory, admin_conn_factory, _ScriptedMap())
        store = _create(client)

        assert store["mapState"] == "MATCH_PENDING"
        assert store["candidates"] == []

    def test_a_map_outage_does_not_undo_the_registration(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """🔒 지도 장애가 곧 가입 중단이 되면 안 된다."""
        client = _client(app_conn_factory, admin_conn_factory, _BrokenMap())
        store = _create(client)

        assert store["id"]
        assert store["mapState"] == "MATCH_PENDING"
        assert client.get("/v1/onboarding/stores", headers=_auth()).json()["items"]


class TestUserSearch:
    def test_a_user_search_promotes_results_to_candidates(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        scripted = _ScriptedMap({"성수동 카페": (_candidate("picked-1"), _candidate("picked-2"))})
        client = _client(app_conn_factory, admin_conn_factory, scripted)
        store = _create(client)

        response = client.post(
            f"/v1/onboarding/stores/{store['id']}/map-search",
            headers=_auth(),
            json={"query": "성수동 카페"},
        )

        assert response.status_code == 200
        body = response.json()
        # 🔒 승격이지 확정이 아니다 — 확인 단계로 **복귀**한다 (`31` §3 규칙 7).
        assert body["mapState"] == "MATCH_SUGGESTED"
        assert body["mapPlaceRef"] is None
        assert [c["placeRef"] for c in body["candidates"]] == ["picked-1", "picked-2"]
        assert {c["origin"] for c in body["candidates"]} == {"USER_SEARCH"}

    def test_searching_again_replaces_the_previous_candidates(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """🔒 누적하면 틀린 후보가 남고, 그중 하나를 고르면 그게 확정된다."""
        scripted = _ScriptedMap(
            {
                "첫 검색": (_candidate("old-1"), _candidate("old-2")),
                "두 번째": (_candidate("new-1"),),
            }
        )
        client = _client(app_conn_factory, admin_conn_factory, scripted)
        store = _create(client)

        client.post(
            f"/v1/onboarding/stores/{store['id']}/map-search",
            headers=_auth(),
            json={"query": "첫 검색"},
        )
        body = client.post(
            f"/v1/onboarding/stores/{store['id']}/map-search",
            headers=_auth(),
            json={"query": "두 번째"},
        ).json()

        assert [c["placeRef"] for c in body["candidates"]] == ["new-1"]

    def test_a_staff_member_cannot_move_the_store_location(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        store = _create(client)

        response = client.post(
            f"/v1/onboarding/stores/{store['id']}/map-search",
            headers=_auth("staff"),
            json={"query": "아무거나"},
        )
        assert response.status_code == 403


class TestConfirmation:
    def test_confirming_a_presented_candidate_pins_the_store(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        store = _create(client)
        chosen = store["candidates"][1]["placeRef"]

        body = client.post(
            f"/v1/onboarding/stores/{store['id']}/map-confirm",
            headers=_auth(),
            json={"placeRef": chosen},
        ).json()

        assert body["mapState"] == "MATCH_CONFIRMED"
        assert body["mapPlaceRef"] == chosen

    def test_an_unpresented_place_ref_cannot_be_confirmed(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """🔒 제시된 적 없는 좌표가 매장에 박히면 ADR-05 를 입력으로 우회한 것이다."""
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        store = _create(client)

        response = client.post(
            f"/v1/onboarding/stores/{store['id']}/map-confirm",
            headers=_auth(),
            json={"placeRef": "somewhere-i-invented"},
        )
        assert response.status_code == 422

        after = client.get("/v1/onboarding/stores", headers=_auth()).json()["items"]
        assert [item["mapState"] for item in after if item["id"] == store["id"]] == [
            "MATCH_SUGGESTED"
        ]

    def test_confirming_before_any_suggestion_is_blocked(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """후보를 본 적이 없으면 고를 것도 없다 — 상태머신이 막는다 (`24` §4)."""
        client = _client(app_conn_factory, admin_conn_factory, _ScriptedMap())
        store = _create(client)
        assert store["mapState"] == "MATCH_PENDING"

        response = client.post(
            f"/v1/onboarding/stores/{store['id']}/map-confirm",
            headers=_auth(),
            json={"placeRef": "anything"},
        )
        assert response.status_code == 409

    def test_another_tenant_cannot_touch_the_store(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """🔒 403 과 404 를 가르지 않는다 — 가르면 그 매장의 존재가 샌다."""
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        store = _create(client)

        for path, payload in (
            ("map-search", {"query": "x"}),
            ("map-confirm", {"placeRef": store["candidates"][0]["placeRef"]}),
        ):
            response = client.post(
                f"/v1/onboarding/stores/{store['id']}/{path}",
                headers=_auth("owner-b"),
                json=payload,
            )
            assert response.status_code == 403, path

    def test_candidates_do_not_leak_across_tenants(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        _create(client)

        others = client.get("/v1/onboarding/stores", headers=_auth("owner-b")).json()["items"]
        assert all(item["candidates"] == [] for item in others)


class TestTheGateStillHolds:
    def test_confirming_the_map_does_not_unlock_paid_features(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """🔒 지도 확정은 D-day 게이트가 아니다 — 결제 없이는 commit 이 막힌다 [D1]."""
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        store = _create(client)
        client.post(
            f"/v1/onboarding/stores/{store['id']}/map-confirm",
            headers=_auth(),
            json={"placeRef": store["candidates"][0]["placeRef"]},
        )

        response = client.post(f"/v1/onboarding/stores/{store['id']}/commit", headers=_auth())
        assert response.status_code == 409
        assert response.json()["detail"] == "payment_required"

    def test_the_full_slice_reaches_store_active(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """M2 Exit — 등록 → 지도 확정 → 결제 → commit 이 실제로 관통한다."""
        client = _client(app_conn_factory, admin_conn_factory, MockMapSearchAdapter(env=_DEV_ENV))
        store = _create(client)
        client.post(
            f"/v1/onboarding/stores/{store['id']}/map-confirm",
            headers=_auth(),
            json={"placeRef": store["candidates"][0]["placeRef"]},
        )
        paid = client.post(
            "/v1/billing/subscriptions",
            headers=_auth(),
            json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
        ).json()
        assert paid["state"] == "PAYMENT_ACTIVE"

        committed = client.post(
            f"/v1/onboarding/stores/{store['id']}/commit", headers=_auth()
        ).json()
        assert committed["onboardingState"] == "STORE_ACTIVE"
        assert committed["mapState"] == "MATCH_CONFIRMED"

        entitlements = client.get(
            "/v1/me/entitlements", headers=_auth(), params={"storeId": store["id"]}
        ).json()
        unlocked = {
            item["feature"] for item in entitlements["items"] if item["state"] == "UNLOCKED"
        }
        assert unlocked, "결제·확정이 끝났는데 열린 기능이 하나도 없다"
