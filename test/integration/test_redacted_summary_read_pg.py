"""PLAN_50 Phase 2 — 정제 요약 **읽기** (실 Postgres).

## 🔴 이 파일의 핵심 계약은 "없어도 200" 이다

에이전트 경로가 만드는 참조는 **전부 dangling** 이다 — `incidents.py:607` 이
`redacted:{dedupe_key}` 를 만드는데 그 값은 UUID 가 아니라 이 저장소를 가리키지 못한다.
없는 참조를 404 로 주면 화면이 그것을 실패로 그리고, **정상 사고가 통째로 고장으로 보인다**
(PLAN_50 D-4).

"요약이 아직 없다" 는 사고의 **정상 상태**다. 오류가 아니다.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.redacted_summaries import PostgresRedactedSummaryService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "read-owner"
_STAFF = "read-staff"
_AUDITOR = "read-auditor"
_MANAGER_B = "read-manager-b"
_STORE_A2 = "55555555-5555-4555-8555-555555555555"
_MANAGER_A2 = "read-manager-a2"

_BODY = "3번 냉장고에서 물이 새고 있습니다. 바닥에 물이 고였습니다."


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1'),(%s,%s,'A2'),(%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, _STORE_A2, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor, store_id, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        # 🔒 같은 테넌트의 **다른 매장** 매니저 — 테넌트 격리만으로는 막히지 않는 자리다.
        (DB_TENANT_A, _MANAGER_A2, _STORE_A2, "store_manager"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor, store_id, role),
        )


@pytest.fixture
def client(_seed, app_conn_factory) -> TestClient:
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "manager-a2": ProductIdentity(DB_TENANT_A, _MANAGER_A2, "store_manager", _STORE_A2),
        "manager-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            redacted_summary_service=PostgresRedactedSummaryService(app_conn_factory),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _record(client: TestClient, token: str = "staff", store_id: str = DB_STORE_A) -> str:
    response = client.post(
        "/v1/redacted-summaries",
        json={
            "storeId": store_id,
            "purpose": "incident_summary",
            "body": _BODY,
            "idempotencyKey": f"intake-{uuid4()}",
        },
        headers=_auth(token),
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


class TestTheSummaryComesBack:
    def test_the_stored_text_is_readable(self, client: TestClient) -> None:
        """🔒 이 저장소가 존재하는 이유 — 점주가 **사고가 무엇인지** 알 수 있어야 한다."""
        summary_id = _record(client)

        response = client.get(f"/v1/redacted-summaries/{summary_id}", headers=_auth("owner"))

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["resolved"] is True
        assert body["body"] == _BODY
        assert body["storeId"] == DB_STORE_A
        assert body["purpose"] == "incident_summary"
        # 작성자 **역할**은 준다. 누가 썼는지(actor_id)는 주지 않는다 — 사고 경위를
        # 이해하는 데 필요한 것은 "직원이 적었다" 까지다.
        assert body["authorRole"] == "staff"
        assert "authorId" not in body

    def test_an_auditor_may_read_but_not_write(self, client: TestClient) -> None:
        """🔒 읽기 역할이 쓰기보다 넓다 — 감사자는 경위를 확인해야 한다."""
        summary_id = _record(client)

        assert (
            client.get(f"/v1/redacted-summaries/{summary_id}", headers=_auth("auditor")).status_code
            == 200
        )
        write = client.post(
            "/v1/redacted-summaries",
            json={
                "storeId": DB_STORE_A,
                "purpose": "incident_summary",
                "body": _BODY,
                "idempotencyKey": f"intake-{uuid4()}",
            },
            headers=_auth("auditor"),
        )
        assert write.status_code == 403, write.text


class TestAMissingSummaryIsNotAnError:
    """🔴 **D-4.** 없는 참조를 404 로 주면 정상 사고가 고장으로 보인다."""

    def test_an_unknown_uuid_resolves_to_false_with_200(self, client: TestClient) -> None:
        response = client.get(f"/v1/redacted-summaries/{uuid4()}", headers=_auth("owner"))

        assert response.status_code == 200, response.text
        assert response.json()["resolved"] is False

    def test_a_non_uuid_reference_also_resolves_to_false(self, client: TestClient) -> None:
        """🔒 **에이전트가 만드는 참조가 정확히 이 모양이다.**

        `incidents.py:607` 의 `redacted:{dedupe_key}` 는 UUID 가 아니다. 여기서 422 를 내면
        에이전트가 만든 사고가 **전부** 오류로 보인다 — dangling 을 허용하기로 한 D-4 의
        의미가 사라진다.
        """
        response = client.get(
            "/v1/redacted-summaries/dedupe-key-not-a-uuid", headers=_auth("owner")
        )

        assert response.status_code == 200, response.text
        assert response.json()["resolved"] is False

    def test_the_unresolved_answer_is_not_vacuous(self, client: TestClient) -> None:
        """공허한 통과 방지 — 같은 엔드포인트가 실재하는 요약에는 `True` 를 준다."""
        summary_id = _record(client)
        assert (
            client.get(f"/v1/redacted-summaries/{summary_id}", headers=_auth("owner")).json()[
                "resolved"
            ]
            is True
        )


class TestTheStoreBoundaryHolds:
    def test_another_tenant_cannot_read_it(self, client: TestClient) -> None:
        summary_id = _record(client)

        response = client.get(f"/v1/redacted-summaries/{summary_id}", headers=_auth("manager-b"))

        # 🔒 **403 이 아니라 "없음" 이다.** 남의 테넌트에는 그 id 가 존재하지 않는 것과
        #    같아야 한다 — 403 을 주면 "그 id 는 실재한다" 가 샌다.
        assert response.status_code == 200, response.text
        assert response.json()["resolved"] is False

    def test_a_manager_of_another_store_in_the_same_tenant_is_denied(
        self, client: TestClient
    ) -> None:
        """🔴 **테넌트 격리만으로는 막히지 않는 자리다.**

        같은 테넌트라 RLS 를 통과하고 `tenant_id` 조건도 통과한다. 매장 범위를 다시 보지
        않으면 2호점 매니저가 1호점 사고 경위를 읽는다.
        """
        summary_id = _record(client)

        response = client.get(f"/v1/redacted-summaries/{summary_id}", headers=_auth("manager-a2"))

        assert response.status_code == 403, response.text

    def test_staff_cannot_read_another_stores_summary(self, client: TestClient) -> None:
        """직원은 자기 매장 밖으로 못 나간다 — 쓰기와 같은 규칙."""
        summary_id = _record(client, token="manager-a2", store_id=_STORE_A2)

        response = client.get(f"/v1/redacted-summaries/{summary_id}", headers=_auth("staff"))

        assert response.status_code == 403, response.text
