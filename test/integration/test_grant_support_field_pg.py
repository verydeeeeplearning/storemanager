"""기업마당 지원분야 오분류 수리를 실제 PG 와 읽기 API 에서 확인한다 (P71-F030 후보 2, 과제 2).

1. 수집한 공고의 지원분야가 `biz_type` 이 아니라 `support_field` 에 저장된다.
2. 그 공고를 다른 업종 매장이 열어도 `fail` 이 아니라 `unknown`(확인 필요)이다.
3. 이미 적재된 옛 행(지원분야가 `biz_type` 에 들어간 행)은 migration 0217 이 값을 버리지 않고
   `support_field` 로 옮긴다. 업종 축을 읽었다고 표시된 행은 건드리지 않는다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.ingest_grants import ingest_grants
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.value_objects.driver_data import GrantCatalog
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_OWNER = "support-field-owner"
_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0217_plan71_grant_support_field.sql"
)


def _catalog(external_id: str, field: str) -> GrantCatalog:
    return GrantCatalog(
        external_id=external_id,
        title=f"{field} 지원 공고",
        field=field,
        apply_start="2026-07-01",
        apply_end="2026-07-30",
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url="https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do",
    )


@pytest.fixture
def seeded(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,biz_type,region,annual_revenue_krw,"
        "employee_count,onboarding_state) VALUES (%s,%s,'A','음식점','서울',50000000,4,"
        "'STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
        "VALUES (%s,%s,'PAYMENT_ACTIVE','support-field-test-contract',1)",
        (str(uuid4()), DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )
    identities = {"owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)}
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            grant_service=PostgresGrantService(app_conn_factory, clock=lambda: _NOW),
        )
    )
    return client, pg_admin


def test_an_ingested_support_field_is_stored_apart_from_the_trade_restriction(
    seeded, platform_repo, platform_scope
):
    _, admin = seeded
    ingest_grants(
        catalogs=[_catalog("SF-1", "금융")],
        source="bizinfo",
        repo=platform_repo,
        scope=platform_scope,
        extracted_at=_NOW.isoformat(),
    )

    row = admin.execute(
        "SELECT biz_type,support_field,requirement_axes_extracted "
        "FROM grants_catalog WHERE external_id='SF-1'"
    ).fetchone()
    assert row["biz_type"] is None
    assert row["support_field"] == "금융"
    assert row["requirement_axes_extracted"] == []


def test_a_store_of_another_trade_sees_unknown_not_fail(seeded, platform_repo, platform_scope):
    client, _ = seeded
    ingest_grants(
        catalogs=[_catalog("SF-1", "금융"), _catalog("SF-2", "기술")],
        source="bizinfo",
        repo=platform_repo,
        scope=platform_scope,
        extracted_at=_NOW.isoformat(),
    )

    response = client.get(
        "/v1/grants/matches",
        headers={"Authorization": "Bearer owner"},
        params={"store_id": DB_STORE_A},
    )

    assert response.status_code == 200
    items = {item["external_id"]: item for item in response.json()["data"]["items"]}
    assert set(items) == {"SF-1", "SF-2"}
    for item in items.values():
        assert item["eligibility_status"] == "unknown"
        assert item["draft_allowed"] is False
        assert "biz_type" in item["unknown_rules"]


def test_migration_moves_old_support_field_values_and_keeps_declared_trade_rows(seeded):
    _, admin = seeded
    admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'other')",
        ("bbbbbbbb-0000-0000-0000-00000000000b",),
    )
    old_style = "63000000-0000-0000-0000-000000000001"
    declared = "63000000-0000-0000-0000-000000000002"
    tenant_row = "63000000-0000-0000-0000-000000000003"
    for row_id, external_id, tenant_id, biz_type, axes in (
        (old_style, "OLD-1", None, "금융", "[]"),
        (declared, "OLD-2", None, "음식점", '["biz_type"]'),
        (tenant_row, "OLD-3", "bbbbbbbb-0000-0000-0000-00000000000b", "내부분류", "[]"),
    ):
        admin.execute(
            "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,biz_type,"
            "requirement_axes_extracted) VALUES (%s,%s,%s,'t','bizinfo',%s,%s::jsonb)",
            (row_id, tenant_id, external_id, biz_type, axes),
        )

    admin.execute(_MIGRATION.read_text(encoding="utf-8"))

    rows = {
        r["external_id"]: r
        for r in admin.execute(
            "SELECT external_id,biz_type,support_field FROM grants_catalog "
            "WHERE external_id LIKE 'OLD-%'"
        ).fetchall()
    }
    assert (rows["OLD-1"]["biz_type"], rows["OLD-1"]["support_field"]) == (None, "금융")
    assert (rows["OLD-2"]["biz_type"], rows["OLD-2"]["support_field"]) == ("음식점", None)
    assert (rows["OLD-3"]["biz_type"], rows["OLD-3"]["support_field"]) == ("내부분류", None)
