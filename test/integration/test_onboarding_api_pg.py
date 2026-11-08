"""온보딩·결제·entitlements HTTP 표면 — 실 PostgreSQL (PLAN_47 1.4 · [D10]).

## 🔒 이 파일이 지키는 것

- **유사 매장은 200 + `similar[]` 다** [D3]. 409 를 쓰면 분점·양수도라는 **정상 경로**를
  막는다. 스키마도 같은 결정을 하고 있다(`ix_stores_similar` NON-UNIQUE) — 여기서
  409 를 쓰면 코드가 스키마의 결정을 뒤집는다.
- **결제 없이는 `commit` 이 안 된다** [D1]. 여기가 뚫리면 D-day 게이트가 무의미해진다.
- **남의 tenant 는 403 이고, 404 와 가르지 않는다** — 가르면 그 매장의 존재가 샌다.
- **`ddayAt` 은 서버가 준다** — 클라이언트가 세면 기기 시계로 유예가 늘어난다.
- **app 롤로 구독을 쓰지 않는다** — `0074` 가 SELECT 만 줬고 그게 게이트의 근거다.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.interfaces.ports.onboarding import PaymentOutcome, PaymentRegistration
from src.domain.services.grace_period import GracePolicy
from src.infrastructure.api.main import create_app
from src.infrastructure.api.onboarding import PostgresOnboardingService
from src.infrastructure.drivers.onboarding_mock import (
    MockMapSearchAdapter,
    MockPaymentGatewayAdapter,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "onboarding-owner"
_STAFF = "onboarding-staff"
_OWNER_B = "onboarding-owner-b"
_PEPPER = "integration-pepper-long-enough"
_DEV_ENV = {"APP_ENV": "dev"}


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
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


@pytest.fixture
def client(_seed, app_conn_factory, admin_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }
    service = PostgresOnboardingService(
        app_conn_factory,
        # 🔒 결제 쓰기만 소유자 롤이다 — `0074` 가 app 롤에 SELECT 만 줬다.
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


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _pay(client: TestClient, token: str = "owner") -> dict:
    return client.post(
        "/v1/billing/subscriptions",
        headers=_auth(token),
        json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
    ).json()


class TestSimilarStoresAreAnswerNotError:
    def test_a_similar_store_comes_back_as_a_field_with_a_200(self, client: TestClient) -> None:
        """🔒 409 를 쓰면 분점·양수도라는 정상 경로를 막는다 (`23` §2.3.1)."""
        body = {"name": "성수점", "address": "서울 성동구 성수동 1"}
        first = client.post("/v1/onboarding/stores", headers=_auth("owner"), json=body)
        assert first.status_code == 200
        assert first.json()["similar"] == []

        second = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={"name": "성수 2호점", "address": "서울성동구 성수동1"},
        )
        # 🔒 같은 주소면 **만들지 않고 묻는다** (PLAN_75). 오류가 아니라 200 + 후보다.
        #    만들고 알리면 '같은 매장' 답에도 초안이 남는데, 그 초안을 지울 경로가 없다.
        assert second.status_code == 200
        assert second.json()["store"] is None
        assert [item["name"] for item in second.json()["similar"]] == ["성수점"]
        listed = client.get("/v1/onboarding/stores", headers=_auth("owner")).json()["items"]
        # 픽스처가 심은 매장(A1)은 빼고, 이 시험이 만든 성수 매장만 센다.
        assert [store["name"] for store in listed if "성수" in store["name"]] == ["성수점"]

    def test_answering_distinct_creates_exactly_one_store(self, client: TestClient) -> None:
        """🔒 '별도 매장' 답은 **그때 1개만** 만든다 — 분점·양수도는 정상 경로다 [D3]."""
        client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={"name": "성수점", "address": "서울 성동구 성수동 1"},
        )
        twin = {"name": "성수 2호점", "address": "서울 성동구 성수동 1"}
        asked = client.post("/v1/onboarding/stores", headers=_auth("owner"), json=twin)
        assert asked.json()["store"] is None

        created = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={**twin, "confirmedDistinct": True},
        )
        assert created.status_code == 200
        assert created.json()["store"]["name"] == "성수 2호점"
        listed = client.get("/v1/onboarding/stores", headers=_auth("owner")).json()["items"]
        assert sorted(store["name"] for store in listed if "성수" in store["name"]) == [
            "성수 2호점",
            "성수점",
        ]

    def test_confirming_distinct_stops_repeating_the_question(self, client: TestClient) -> None:
        body = {"name": "성수점", "address": "서울 성동구 성수동 1"}
        client.post("/v1/onboarding/stores", headers=_auth("owner"), json=body)
        again = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={**body, "name": "성수 2호점", "confirmedDistinct": True},
        )
        assert again.status_code == 200
        assert again.json()["similar"] == []

    def test_similarity_never_crosses_a_tenant(self, client: TestClient) -> None:
        """계정을 가로지르는 중복은 RLS 때문에 보이지 않는다 — 그건 [D4] 소관이다."""
        body = {"name": "성수점", "address": "서울 성동구 성수동 1"}
        client.post("/v1/onboarding/stores", headers=_auth("owner"), json=body)
        other = client.post("/v1/onboarding/stores", headers=_auth("owner-b"), json=body)
        assert other.status_code == 200
        assert other.json()["similar"] == []


def _registration_audits(pg_admin) -> list[dict]:
    rows = pg_admin.execute(
        "SELECT actor_id, target, diff_ref FROM audit_log "
        "WHERE tenant_id=%s AND action='onboarding.store.registered' ORDER BY ts",
        (DB_TENANT_A,),
    ).fetchall()
    return [{**row, "diff": json.loads(row["diff_ref"])} for row in rows]


class TestStoreRegistrationIsAudited:
    """🔒 `32` §7 — 매장 등록은 등록자, 상호·주소·업종, 유사 후보 제시 여부와 응답을 남긴다.

    '별도 매장' 답이 남아야 중복 청구 분쟁에서 고객이 무엇을 보고 무엇을 골랐는지
    재구성할 수 있다. 차단하지 않는 대신 남긴다.
    """

    def test_a_store_without_candidates_is_audited_once(self, client: TestClient, pg_admin) -> None:
        created = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={"name": "성수점", "address": "서울 성동구 성수동 1", "bizType": "cafe"},
        ).json()["store"]

        [audit] = _registration_audits(pg_admin)
        assert audit["target"] == f"store:{created['id']}"
        # 테스트 신원은 UUID 가 아니다 — 열은 비고, 본문이 등록자를 남긴다.
        assert audit["actor_id"] is None
        assert audit["diff"] == {
            "actor_id": _OWNER,
            "actor_role": "owner",
            "name": "성수점",
            "address": "서울 성동구 성수동 1",
            "biz_type": "cafe",
            "similar_presented": False,
            "confirmed_distinct": False,
            "similar_candidates": [],
        }

    def test_asking_leaves_no_audit_and_distinct_records_what_was_shown(
        self, client: TestClient, pg_admin
    ) -> None:
        first = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={"name": "성수점", "address": "서울 성동구 성수동 1"},
        ).json()["store"]
        twin = {"name": "성수 2호점", "address": "서울 성동구 성수동 1"}
        client.post("/v1/onboarding/stores", headers=_auth("owner"), json=twin)
        # 묻기만 한 응답은 매장을 만들지 않았으므로 남길 등록도 없다.
        assert len(_registration_audits(pg_admin)) == 1

        created = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={**twin, "confirmedDistinct": True},
        ).json()["store"]

        audits = _registration_audits(pg_admin)
        assert len(audits) == 2
        assert audits[1]["target"] == f"store:{created['id']}"
        assert audits[1]["diff"]["similar_presented"] is True
        assert audits[1]["diff"]["confirmed_distinct"] is True
        assert audits[1]["diff"]["similar_candidates"] == [
            {
                "id": first["id"],
                "name": "성수점",
                "address": "서울 성동구 성수동 1",
                "reason": "same_address",
            }
        ]


class TestPaymentIsTheGate:
    def test_commit_is_refused_before_payment(self, client: TestClient) -> None:
        """🔒 여기가 뚫리면 D-day 게이트가 통째로 무의미해진다."""
        created = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={"name": "성수점", "address": "서울 성동구 성수동 1"},
        ).json()["store"]
        response = client.post(
            f"/v1/onboarding/stores/{created['id']}/commit", headers=_auth("owner")
        )
        assert response.status_code == 409
        assert response.json()["detail"] == "payment_required"

    def test_commit_still_needs_a_confirmed_map_match(self, client: TestClient, pg_admin) -> None:
        created = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={"name": "성수점", "address": "서울 성동구 성수동 1"},
        ).json()["store"]
        _pay(client)
        # 결제는 됐지만 지도 확정 전이다 — 고른 적 없는 좌표를 확정할 수 없다.
        response = client.post(
            f"/v1/onboarding/stores/{created['id']}/commit", headers=_auth("owner")
        )
        assert response.status_code == 409
        assert response.json()["detail"] == "map_not_confirmed"

    def test_commit_succeeds_once_payment_and_map_are_settled(
        self, client: TestClient, pg_admin
    ) -> None:
        """공허한 통과 방지 — 전부 막는 구현도 위 두 테스트를 통과한다."""
        created = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={"name": "성수점", "address": "서울 성동구 성수동 1"},
        ).json()["store"]
        _pay(client)
        pg_admin.execute(
            "UPDATE stores SET map_state='MATCH_CONFIRMED' WHERE id=%s", (created["id"],)
        )
        response = client.post(
            f"/v1/onboarding/stores/{created['id']}/commit", headers=_auth("owner")
        )
        assert response.status_code == 200
        assert response.json()["onboardingState"] == "STORE_ACTIVE"


class TestBilling:
    def test_a_successful_registration_activates(self, client: TestClient) -> None:
        payload = _pay(client)
        assert payload["state"] == "PAYMENT_ACTIVE"

    def test_an_outage_does_not_activate(self, client: TestClient) -> None:
        """🔒 PG 장애는 카드 거절로 위장하지 않고 재조정 상태로 남긴다."""
        response = client.post(
            "/v1/billing/subscriptions",
            headers=_auth("owner"),
            json={"paymentMethodToken": "tok_unavailable_1", "planRef": "plan_basic"},
        )
        assert response.status_code == 200
        assert response.json()["state"] == "PAYMENT_PENDING"

    def test_billable_stores_counts_only_confirmed_stores(self, client: TestClient) -> None:
        """🔒 과금 대상 = **확정된** 매장 수 (`23` §2.5).

        `count(*)` 로 세면 주소만 적어보고 그만둔 초안까지 청구된다. 시드 매장(A1)은
        지도 미확정 초안이므로 과금 대상이 아니다.
        """
        created = client.post(
            "/v1/onboarding/stores",
            headers=_auth("owner"),
            json={"name": "성수점", "address": "서울 성동구 성수동 1"},
        ).json()["store"]

        # 아직 아무것도 확정하지 않았다 — 초안 둘뿐이다.
        assert _pay(client)["billableStores"] == 0

        # 자동 제시는 생성 응답을 막지 않는다 (`31` §2.2) — 후보는 재조회에서 읽는다.
        listing = client.get("/v1/onboarding/stores", headers=_auth("owner")).json()["items"]
        refetched = next(item for item in listing if item["id"] == created["id"])
        client.post(
            f"/v1/onboarding/stores/{created['id']}/map-confirm",
            headers=_auth("owner"),
            json={"placeRef": refetched["candidates"][0]["placeRef"]},
        )
        # 사용자가 위치를 고른 매장 하나가 과금 대상이 된다.
        assert _pay(client)["billableStores"] == 1

    def test_a_success_without_a_token_does_not_activate(
        self, _seed, app_conn_factory, admin_conn_factory
    ) -> None:
        """🔒 성공이라고만 하고 토큰을 안 준 PG 응답으로 게이트가 열리면 안 된다.

        열리면 **다음 청구가 불가능한 유료 구독**이 서고, 그건 무료 계정을 유료로
        표시하는 것과 같다. `PaymentRegistration.opens_the_gate` 가 성공 **+ 토큰**을
        함께 요구하는 이유이며, 이 테스트는 API 가 그 술어를 실제로 쓰는지를 잰다
        (`outcome` 만 보면 여기서 통과해 버린다 — 뮤테이션 M6 실측으로 발견).
        """

        class _TokenlessGateway:
            def setup(self, *, tenant_id):
                from src.domain.interfaces.ports import PaymentSetup

                return PaymentSetup(vendor="tokenless", customer_key=f"cus-{tenant_id}")

            def register(self, *, tenant_id, payment_method_token, plan_ref):
                return PaymentRegistration(outcome=PaymentOutcome.SUCCEEDED)

            def register_method(self, *, tenant_id, payment_method_token):
                # 🔒 토큰 없이 성공 — `opens_the_gate` 가 이것을 열림으로 읽으면 안 된다.
                return PaymentRegistration(outcome=PaymentOutcome.SUCCEEDED)

            def cancel(self, *, tenant_id, customer_ref):
                return False

        service = PostgresOnboardingService(
            app_conn_factory,
            billing_conn_factory=admin_conn_factory,
            payment_gateway=_TokenlessGateway(),
            map_search=MockMapSearchAdapter(env=_DEV_ENV),
            grace_policy=GracePolicy(),
            phone_pepper=_PEPPER,
        )
        client = TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: ProductIdentity(
                    DB_TENANT_A, _OWNER, "owner", DB_STORE_A
                ),
                onboarding_service=service,
            )
        )
        payment = _pay(client)
        assert payment["state"] == "PAYMENT_PENDING"
        # 그리고 그 상태로는 commit 도 막혀야 한다 — 게이트가 실제로 닫혀 있는지 확인.
        commit = client.post(f"/v1/onboarding/stores/{DB_STORE_A}/commit", headers=_auth("owner"))
        assert commit.status_code == 409
        assert commit.json()["detail"] == "payment_required"

    def test_a_staff_member_cannot_register_payment(self, client: TestClient) -> None:
        response = client.post(
            "/v1/billing/subscriptions",
            headers=_auth("staff"),
            json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
        )
        assert response.status_code == 403


class TestStatus:
    def test_the_server_supplies_the_deadline(self, client: TestClient) -> None:
        """🔒 클라이언트가 세면 기기 시계를 바꿔 유예를 늘릴 수 있다 (`23` §2.1)."""
        payload = client.get("/v1/onboarding/status", headers=_auth("owner")).json()
        deadline = datetime.fromisoformat(payload["ddayAt"])
        assert deadline.tzinfo is not None
        assert deadline > datetime.now(UTC)
        assert payload["daysRemaining"] > 0

    def test_a_trial_workspace_reports_trial(self, client: TestClient) -> None:
        payload = client.get("/v1/onboarding/status", headers=_auth("owner")).json()
        assert payload["workspaceState"] == "WORKSPACE_TRIAL"
        assert payload["billing"]["state"] == "PAYMENT_PENDING"

    def test_paying_moves_the_workspace_to_active(self, client: TestClient) -> None:
        _pay(client)
        payload = client.get("/v1/onboarding/status", headers=_auth("owner")).json()
        assert payload["workspaceState"] == "ONBOARDING_ACTIVE"

    def test_status_only_shows_this_tenants_stores(self, client: TestClient) -> None:
        payload = client.get("/v1/onboarding/status", headers=_auth("owner")).json()
        assert [store["name"] for store in payload["stores"]] == ["A1"]


class TestEntitlements:
    def test_locked_features_are_listed_not_hidden(self, client: TestClient) -> None:
        items = client.get(
            "/v1/me/entitlements", headers=_auth("owner"), params={"storeId": DB_STORE_A}
        ).json()["items"]
        states = {item["feature"]: item["state"] for item in items}
        assert len(states) == 10
        # 매장이 DRAFT 라 결제가 아니라 **사용자가 할 일**이 남았다고 말해야 한다.
        assert states["F05"] == "LOCKED_PENDING"
        assert states["F09"] == "UNLOCKED"

    def test_paying_and_committing_unlocks_the_paid_features(
        self, client: TestClient, pg_admin
    ) -> None:
        _pay(client)
        pg_admin.execute("UPDATE stores SET map_state='MATCH_CONFIRMED' WHERE id=%s", (DB_STORE_A,))
        client.post(f"/v1/onboarding/stores/{DB_STORE_A}/commit", headers=_auth("owner"))
        items = client.get(
            "/v1/me/entitlements", headers=_auth("owner"), params={"storeId": DB_STORE_A}
        ).json()["items"]
        assert {item["feature"]: item["state"] for item in items}["F05"] == "UNLOCKED"

    def test_another_tenants_store_is_forbidden_not_merely_locked(self, client: TestClient) -> None:
        """🔒 전 기능 LOCKED 로 돌려주면 그 매장의 존재와 결제 상태가 샌다."""
        response = client.get(
            "/v1/me/entitlements", headers=_auth("owner"), params={"storeId": DB_STORE_B}
        )
        assert response.status_code == 403


class TestStaffPhone:
    def test_it_reports_the_same_person_without_blocking(
        self, client: TestClient, pg_admin
    ) -> None:
        """[D4] 감지하되 차단하지 않는다 — 막으면 정상 등록을 막는다."""
        for staff_no in ("A01", "B01"):
            pg_admin.execute(
                "INSERT INTO staff(id,tenant_id,staff_id) VALUES (%s,%s,%s)",
                (str(uuid4()), DB_TENANT_A, staff_no),
            )
        first = client.post(
            "/v1/onboarding/staff-phone",
            headers=_auth("owner"),
            json={"staffId": "A01", "phone": "010-1234-5678"},
        )
        assert first.status_code == 200
        assert first.json()["samePersonCandidates"] == []

        second = client.post(
            "/v1/onboarding/staff-phone",
            headers=_auth("owner"),
            json={"staffId": "B01", "phone": "+82 10-1234-5678"},
        )
        # 표기가 달라도 같은 사람으로 잡힌다 — 안 잡히면 주휴수당이 빠진다.
        assert second.status_code == 200
        assert second.json()["samePersonCandidates"] == ["A01"]

    def test_the_hash_never_leaves_the_server(self, client: TestClient, pg_admin) -> None:
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id) VALUES (%s,%s,'A01')",
            (str(uuid4()), DB_TENANT_A),
        )
        payload = client.post(
            "/v1/onboarding/staff-phone",
            headers=_auth("owner"),
            json={"staffId": "A01", "phone": "010-1234-5678"},
        ).json()
        assert set(payload) == {"samePersonCandidates"}

    def test_an_invalid_phone_is_refused(self, client: TestClient, pg_admin) -> None:
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id) VALUES (%s,%s,'A01')",
            (str(uuid4()), DB_TENANT_A),
        )
        response = client.post(
            "/v1/onboarding/staff-phone",
            headers=_auth("owner"),
            json={"staffId": "A01", "phone": "번호없음"},
        )
        assert response.status_code == 422

    def test_a_staff_member_cannot_edit_staff_records(self, client: TestClient) -> None:
        response = client.post(
            "/v1/onboarding/staff-phone",
            headers=_auth("staff"),
            json={"staffId": "A01", "phone": "010-1234-5678"},
        )
        assert response.status_code == 403


class TestRoutesAreActuallyRegistered:
    def test_every_planned_path_is_in_the_openapi_document(self, client: TestClient) -> None:
        """🔒 `app.routes` 가 아니라 `openapi()` 를 본다 — 전자는 이 레포에서 실측상
        경로 수를 잘못 보고한 적이 있다."""
        paths = set(client.app.openapi()["paths"])  # type: ignore[attr-defined]
        assert {
            "/v1/onboarding/status",
            "/v1/onboarding/stores",
            "/v1/onboarding/stores/{store_id}/commit",
            "/v1/billing/subscriptions",
            "/v1/me/entitlements",
            "/v1/onboarding/staff-phone",
        } <= paths
