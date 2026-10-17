"""매장 등록 화면이 보내는 업종이 업종 기본 구성까지 닿는가 — 실 PostgreSQL (P71-F052).

## 🔴 무엇이 끊겨 있었나

등록 폼은 `bizType` 을 보내지 않았고, 서버도 받은 `bizType` 을 `stores` 에 쓰지 않았다
(`StoreCreateBody.biz_type` 은 선언만 있고 읽는 곳이 0). 그래서 제품 화면으로 만든 매장은
`biz_type` 이 NULL 이었고, 주기 프로비저너는 로그 한 줄만 남기고 업종 기본 구성을
건너뛰었다([[readers-without-a-writer]]).

## 🔒 이 파일이 재는 것

*"저장된다"* 에서 멈추지 않는다. 등록 API -> 결제 -> 지도 확정 -> 확정(commit) -> **실제
프로비저너**가 임시 기준 8항목을 심는 데까지 관통한다. 업종을 고르지 않은 매장의 기존
동작(NULL 로 남고 *업종을 모르는 매장* 으로 집계)도 함께 고정한다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.grace_period import GracePolicy
from src.infrastructure.api.main import create_app
from src.infrastructure.api.onboarding import PostgresOnboardingService
from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults
from src.infrastructure.drivers.onboarding_mock import (
    MockMapSearchAdapter,
    MockPaymentGatewayAdapter,
)
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.automation_provisioning import AutomationProvisioner

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_OWNER = "industry-owner"
_STAFF = "industry-staff"
_PEPPER = "integration-pepper-long-enough"
_DEV_ENV = {"APP_ENV": "dev"}
_BODY = {"name": "성수점", "address": "서울 성동구 성수동 1"}


@pytest.fixture
def client(pg_admin, app_conn_factory, admin_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES (%s,%s,'A1','STORE_DRAFT')",
        (DB_STORE_A, DB_TENANT_A),
    )
    for actor, role in ((_OWNER, "owner"), (_STAFF, "staff")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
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


def _auth(token: str = "owner") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register(client: TestClient, **extra: Any) -> str:
    response = client.post("/v1/onboarding/stores", headers=_auth(), json={**_BODY, **extra})
    assert response.status_code == 200, response.text
    return str(response.json()["store"]["id"])


def _activate(client: TestClient, pg_admin: Any, store_id: str) -> None:
    paid = client.post(
        "/v1/billing/subscriptions",
        headers=_auth(),
        json={"paymentMethodToken": "tok_ok", "planRef": "plan_basic"},
    )
    assert paid.json()["state"] == "PAYMENT_ACTIVE"
    pg_admin.execute("UPDATE stores SET map_state='MATCH_CONFIRMED' WHERE id=%s", (store_id,))
    committed = client.post(f"/v1/onboarding/stores/{store_id}/commit", headers=_auth())
    assert committed.json()["onboardingState"] == "STORE_ACTIVE"


def _provisioner(app_conn_factory: Any, admin_conn_factory: Any) -> AutomationProvisioner:
    return AutomationProvisioner(
        tenant_ids=lambda: [DB_TENANT_A],
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        scope_for=GucTenantScope,
        credential_version="industry-v1",
        catalog=JsonIndustryDefaults(),
        standards_writer=PostgresStandardsWriter(admin_conn_factory),
    )


def _biz_type(pg_admin: Any, store_id: str) -> str | None:
    row = pg_admin.execute("SELECT biz_type FROM stores WHERE id=%s", (store_id,)).fetchone()
    return None if row is None else row["biz_type"]


class TestTheChosenIndustryIsStored:
    def test_the_industry_in_the_request_is_written_to_the_store(
        self, client: TestClient, pg_admin
    ) -> None:
        """🔴 받기만 하고 쓰지 않으면 화면이 아무리 보내도 NULL 이다."""
        store_id = _register(client, bizType="cafe")

        assert _biz_type(pg_admin, store_id) == "cafe"

    def test_no_industry_keeps_the_column_empty(self, client: TestClient, pg_admin) -> None:
        """🔒 기존 동작 유지 - 고르지 않으면 NULL 이다. 임의 기본값을 채우지 않는다."""
        store_id = _register(client)

        assert _biz_type(pg_admin, store_id) is None

    def test_a_blank_industry_is_treated_as_not_chosen(self, client: TestClient, pg_admin) -> None:
        """공백 문자열이 빈 값으로 저장되면 *고르지 않음* 과 *빈 값을 고름* 이 구별되지 않는다."""
        store_id = _register(client, bizType="   ")

        assert _biz_type(pg_admin, store_id) is None


class TestTheChosenIndustryReachesTheStandards:
    def test_a_store_registered_with_cafe_gets_its_provisional_standards(
        self, client: TestClient, pg_admin, app_conn_factory, admin_conn_factory
    ) -> None:
        """🥇 관통 시험 - 등록 API로 만든 매장이 실제 프로비저너 순회에서 8항목을 받는다."""
        store_id = _register(client, bizType="cafe")
        _activate(client, pg_admin, store_id)

        report = _provisioner(app_conn_factory, admin_conn_factory).provision_once()

        assert report["standards"] == 8
        assert report["stores_without_industry"] == 0
        # `/standards` 가 임시 기준으로 보여 주는 행이다 - 이 매장의 항목이고 전부 provisional 이다.
        planted = pg_admin.execute(
            "SELECT count(*) AS total, count(*) FILTER (WHERE provisional) AS provisional "
            "FROM operation_template_items WHERE tenant_id=%s AND store_id=%s",
            (DB_TENANT_A, store_id),
        ).fetchone()
        assert (planted["total"], planted["provisional"]) == (8, 8)

    def test_a_store_registered_without_industry_still_gets_nothing(
        self, client: TestClient, pg_admin, app_conn_factory, admin_conn_factory
    ) -> None:
        """양성 대조 - 업종을 고르지 않은 매장은 이전처럼 건너뛰고 집계에 남는다."""
        store_id = _register(client)
        _activate(client, pg_admin, store_id)

        report = _provisioner(app_conn_factory, admin_conn_factory).provision_once()

        assert report["standards"] == 0
        assert report["stores_without_industry"] == 1
        planted = pg_admin.execute(
            "SELECT count(*) AS n FROM operation_template_items WHERE tenant_id=%s AND store_id=%s",
            (DB_TENANT_A, store_id),
        ).fetchone()
        assert planted["n"] == 0


class TestTheIndustryVocabularyIsServed:
    def test_the_options_are_the_catalog_vocabulary(self, client: TestClient) -> None:
        response = client.get("/v1/onboarding/industries", headers=_auth())

        assert response.status_code == 200
        assert response.json() == {"items": [{"value": "cafe", "label": "카페"}]}

    def test_the_options_need_a_signed_in_identity(self, client: TestClient) -> None:
        assert client.get("/v1/onboarding/industries").status_code in (401, 403)

    def test_the_route_is_in_the_openapi_document(self, client: TestClient) -> None:
        paths = set(client.app.openapi()["paths"])  # type: ignore[attr-defined]

        assert "/v1/onboarding/industries" in paths
