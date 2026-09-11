"""결제수단 등록 · 현재 구독 조회 — 실 PostgreSQL (PLAN_49 M3 · `23` §2.5).

## 🔒 이 파일이 지키는 것

- **결제수단 등록은 활성화가 아니다** [D1]. 카드를 꽂는 것과 구독이 서는 것은 다른
  사건이다. 여기서 `PAYMENT_ACTIVE` 가 되면 카드만 등록해도 유료 기능이 열리고
  D-day 게이트가 통째로 무의미해진다. **이 파일의 가장 중요한 단언이다.**
- **카드 교체가 서비스 중단이 아니다.** 이미 ACTIVE 인 사용자가 카드를 바꾸면 구독은
  그대로 ACTIVE 다.
- **다음 청구일을 지어내지 않는다.** PG 가 모르면 `null` 이다 — 그럴듯한 날짜를 넣으면
  실제 청구와 어긋나는 약속을 점주에게 한다.
- **장애와 거절을 가른다.** PG 에 못 닿은 것은 사용자가 할 일이 없고, 거절은 카드를
  바꾸면 된다. 같은 화면으로 처리하면 장애 중에 "카드를 확인하세요"를 띄운다.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.grace_period import GracePolicy
from src.infrastructure.api.main import create_app
from src.infrastructure.api.onboarding import PostgresOnboardingService
from src.infrastructure.drivers.onboarding_mock import (
    MockMapSearchAdapter,
    MockPaymentGatewayAdapter,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "billing-owner"
_STAFF = "billing-staff"
_OWNER_B = "billing-owner-b"
_PEPPER = "integration-pepper-long-enough"
_DEV_ENV = {"APP_ENV": "dev"}


@pytest.fixture
def client(pg_admin, app_conn_factory, admin_conn_factory):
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
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }
    service = PostgresOnboardingService(
        app_conn_factory,
        billing_conn_factory=admin_conn_factory,
        payment_gateway=MockPaymentGatewayAdapter(env=_DEV_ENV),
        map_search=MockMapSearchAdapter(env=_DEV_ENV),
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


def _refetch(client: TestClient, store_id: str) -> dict:
    """자동 지도 제시는 생성 응답을 막지 않는다 (`31` §2.2) — 후보는 재조회에서 읽는다."""
    listing = client.get("/v1/onboarding/stores", headers=_auth())
    assert listing.status_code == 200, listing.text
    found = [item for item in listing.json()["items"] if item["id"] == store_id]
    assert found, f"{store_id} 가 목록에 없다"
    return found[0]


def _auth(token: str = "owner") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _current(client: TestClient, token: str = "owner") -> dict:
    response = client.get("/v1/billing/subscriptions/current", headers=_auth(token))
    assert response.status_code == 200, response.text
    return response.json()


def _register_method(client: TestClient, token_value: str = "tok_ok", who: str = "owner") -> dict:
    return client.post(
        "/v1/billing/payment-methods",
        headers=_auth(who),
        json={"paymentMethodToken": token_value},
    ).json()


class TestCurrentSubscription:
    def test_no_subscription_reads_as_unpaid(self, client: TestClient) -> None:
        """🔒 없음을 열림으로 읽으면 게이트가 무의미해진다."""
        assert _current(client) == {
            "state": "PAYMENT_PENDING",
            "billableStores": 0,
            "planRef": None,
            "hasPaymentMethod": False,
            "nextBillingAt": None,
            # 토스 연동(2026-09-04) — 결제창을 열기 전에 받는 것. dev 는 모의 벤더다.
            "paymentVendor": "mock",
            "paymentCustomerKey": "mock-cus-11111111-1111-1111-1111-111111111111",
            "billingRevision": 0,
            "operationKind": None,
            "operationState": "IDLE",
            "pendingChargeCount": 0,
            "adjustmentRequiredCount": 0,
            "recentCharges": [],
        }

    def test_it_reflects_an_active_subscription(self, client: TestClient) -> None:
        client.post(
            "/v1/billing/subscriptions",
            headers=_auth(),
            json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
        )
        current = _current(client)
        assert current["state"] == "PAYMENT_ACTIVE"
        assert current["planRef"] == "plan_basic"
        assert current["hasPaymentMethod"] is True

    def test_the_next_billing_date_is_not_invented(self, client: TestClient) -> None:
        """🔒 PG 가 모르면 `null` 이다 — 그럴듯한 날짜는 지키지 못할 약속이다."""
        client.post(
            "/v1/billing/subscriptions",
            headers=_auth(),
            json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
        )
        assert _current(client)["nextBillingAt"] is None

    def test_another_tenant_sees_its_own_subscription(self, client: TestClient) -> None:
        client.post(
            "/v1/billing/subscriptions",
            headers=_auth(),
            json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
        )
        assert _current(client, "owner-b")["state"] == "PAYMENT_PENDING"


class TestRegisteringAMethodDoesNotOpenTheGate:
    def test_registering_a_card_stores_it_without_activating(self, client: TestClient) -> None:
        """🔒 **이 파일에서 가장 중요한 단언이다.** 카드만 꽂아도 열리면 D1 이 무너진다."""
        body = _register_method(client)

        assert body["hasPaymentMethod"] is True
        assert body["state"] == "PAYMENT_PENDING"
        assert _current(client)["state"] == "PAYMENT_PENDING"

    def test_registering_a_second_time_still_does_not_activate(self, client: TestClient) -> None:
        """🔒 **갱신 분기**(`ON CONFLICT DO UPDATE`)도 활성화하지 않는다.

        최초 등록만 검사하면 INSERT 경로만 타고 UPDATE 경로는 **한 번도 실행되지 않는다**.
        뮤테이션 테스트가 정확히 이 공백을 잡아냈다 — 갱신 절에 `state='PAYMENT_ACTIVE'`
        를 심었는데 기존 테스트가 전부 통과했다.
        """
        first = _register_method(client)
        assert first["state"] == "PAYMENT_PENDING"

        second = _register_method(client, "tok_a_different_card")

        assert second["state"] == "PAYMENT_PENDING"
        assert second["hasPaymentMethod"] is True
        assert _current(client)["state"] == "PAYMENT_PENDING"

    def test_a_stored_card_still_cannot_commit_a_store(self, client: TestClient) -> None:
        """게이트가 실제로 닫혀 있는지 — 상태 문자열이 아니라 **동작**으로 확인한다."""
        _register_method(client)

        store = client.post(
            "/v1/onboarding/stores",
            headers=_auth(),
            json={"name": "성수점", "address": "서울 성동구 성수동 1"},
        ).json()["store"]
        # 자동 제시는 응답 뒤에 온다 (`31` §2.2) — 후보는 재조회에서 읽는다.
        store = _refetch(client, store["id"])
        client.post(
            f"/v1/onboarding/stores/{store['id']}/map-confirm",
            headers=_auth(),
            json={"placeRef": store["candidates"][0]["placeRef"]},
        )

        response = client.post(f"/v1/onboarding/stores/{store['id']}/commit", headers=_auth())
        assert response.status_code == 409
        assert response.json()["detail"] == "payment_required"

    def test_changing_the_card_does_not_cancel_an_active_subscription(
        self, client: TestClient
    ) -> None:
        """🔒 카드 교체가 서비스 중단이 되면 안 된다."""
        client.post(
            "/v1/billing/subscriptions",
            headers=_auth(),
            json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
        )
        assert _current(client)["state"] == "PAYMENT_ACTIVE"

        body = _register_method(client, "tok_another_card")

        assert body["state"] == "PAYMENT_ACTIVE"
        assert _current(client)["state"] == "PAYMENT_ACTIVE"


class TestFailuresAreDistinguished:
    def test_a_declined_card_says_so(self, client: TestClient) -> None:
        body = _register_method(client, "tok_decline_me")

        assert body["hasPaymentMethod"] is False
        assert body["declineReason"] == "mock_declined"
        assert _current(client)["hasPaymentMethod"] is False

    def test_an_outage_is_not_reported_as_a_decline(self, client: TestClient) -> None:
        """🔒 장애 중에 점주에게 "카드를 확인하세요"를 띄우면 안 된다."""
        body = _register_method(client, "tok_unavailable_now")

        assert body["hasPaymentMethod"] is False
        assert body["declineReason"] is None

    def test_a_failed_registration_leaves_no_payment_method(self, client: TestClient) -> None:
        """공허한 통과 방지 — 성공 경로에서는 실제로 저장된다."""
        _register_method(client, "tok_decline_me")
        assert _current(client)["hasPaymentMethod"] is False

        _register_method(client, "tok_ok")
        assert _current(client)["hasPaymentMethod"] is True


class TestBillableStoresFollowRegistration:
    """🔒 **추가 매장 등록은 구독 변경을 동반한다** (`42` §4 · PLAN_49 M5).

    갱신하지 않으면 두 번째 매장부터 과금 대상 수가 영원히 늘지 않는다 — 무료로 쓰이는
    매장이 생기고, 그 사실은 청구서에서도 드러나지 않는다(안 늘어난 채로 나가므로).
    """

    def _register_and_confirm(self, client: TestClient, name: str, address: str) -> str:
        store = client.post(
            "/v1/onboarding/stores",
            headers=_auth(),
            json={"name": name, "address": address, "confirmedDistinct": True},
        ).json()["store"]
        # 자동 제시는 응답 뒤에 온다 (`31` §2.2) — 후보는 재조회에서 읽는다.
        store = _refetch(client, store["id"])
        client.post(
            f"/v1/onboarding/stores/{store['id']}/map-confirm",
            headers=_auth(),
            json={"placeRef": store["candidates"][0]["placeRef"]},
        )
        return str(store["id"])

    def test_committing_a_second_store_raises_the_billable_count(self, client: TestClient) -> None:
        first = self._register_and_confirm(client, "성수점", "서울 성동구 성수동 1")
        client.post(
            "/v1/billing/subscriptions",
            headers=_auth(),
            json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
        )
        client.post(f"/v1/onboarding/stores/{first}/commit", headers=_auth())
        assert _current(client)["billableStores"] == 1

        second = self._register_and_confirm(client, "연남점", "서울 마포구 연남동 9")
        client.post(f"/v1/onboarding/stores/{second}/commit", headers=_auth())

        assert _current(client)["billableStores"] == 2

    def test_syncing_the_count_does_not_change_the_subscription_state(
        self, client: TestClient
    ) -> None:
        """🔒 매장 하나 추가가 결제 게이트를 통과하는 문이 되면 안 된다."""
        first = self._register_and_confirm(client, "성수점", "서울 성동구 성수동 1")
        client.post(
            "/v1/billing/subscriptions",
            headers=_auth(),
            json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
        )
        client.post(f"/v1/onboarding/stores/{first}/commit", headers=_auth())

        before = _current(client)
        second = self._register_and_confirm(client, "연남점", "서울 마포구 연남동 9")
        client.post(f"/v1/onboarding/stores/{second}/commit", headers=_auth())
        after = _current(client)

        assert before["state"] == after["state"] == "PAYMENT_ACTIVE"
        assert after["planRef"] == before["planRef"]
        # 공허한 통과 방지 — 실제로 수가 늘긴 했다.
        assert after["billableStores"] > before["billableStores"]


class TestSyncingTheCountIsNotAGate:
    """🔒 과금 수 갱신은 **어디서 불려도** 구독 상태를 바꾸지 않는다.

    지금은 `commit_store` 만 이것을 부르고 그 경로가 이미 `PAYMENT_ACTIVE` 를 요구하므로,
    상태를 덮어써도 **현재 호출 그래프에서는 무해하다** — 뮤테이션이 살아남아 그 사실을
    알려줬다. 그런데 무해함이 호출처의 우연이면 호출처가 하나 늘 때 깨진다.
    그래서 호출처를 거치지 않고 **연산 자체**를 직접 재서 못박는다.
    """

    def test_it_never_changes_the_subscription_state(
        self, pg_admin, app_conn_factory, admin_conn_factory
    ) -> None:
        pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state,billable_stores) "
            "VALUES (%s,%s,'PAYMENT_PENDING',0)",
            (str(uuid4()), DB_TENANT_A),
        )
        service = PostgresOnboardingService(
            app_conn_factory,
            billing_conn_factory=admin_conn_factory,
            payment_gateway=MockPaymentGatewayAdapter(env=_DEV_ENV),
            map_search=MockMapSearchAdapter(env=_DEV_ENV),
            grace_policy=GracePolicy(),
            phone_pepper=_PEPPER,
        )
        identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)

        service._sync_billable_stores(identity, 3)

        row = pg_admin.execute(
            "SELECT state, billable_stores FROM billing_subscriptions WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()
        # 공허한 통과 방지 — 수는 실제로 갱신됐다.
        assert row["billable_stores"] == 3
        # 🔒 그런데 게이트는 그대로 닫혀 있다.
        assert row["state"] == "PAYMENT_PENDING"


class TestAuthorization:
    def test_a_staff_member_cannot_register_a_payment_method(self, client: TestClient) -> None:
        response = client.post(
            "/v1/billing/payment-methods",
            headers=_auth("staff"),
            json={"paymentMethodToken": "tok_ok"},
        )
        assert response.status_code == 403

    def test_the_card_token_never_comes_back(self, client: TestClient) -> None:
        """🔒 PG 토큰도 응답에 싣지 않는다 — 화면이 필요로 하는 것은 "있다/없다" 뿐이다."""
        body = _register_method(client)
        assert "tok_ok" not in str(body)
        assert "customerRef" not in body and "pgCustomerRef" not in body
        assert "customerRef" not in str(_current(client))
