"""MON-03 전체 루프 — 실 PostgresStateRepository(로컬 storeos-db)로 수집→매칭→초안.

두 경로의 RLS를 실제로 검증한다:
  - 플랫폼 service-role(superuser) 경로 → 전역 grants_catalog(tenant_id NULL) 적재.
    app role은 `tenant_or_global` WITH CHECK 때문에 전역 행을 INSERT할 수 없다(설계).
  - 테넌트 app role + GUC RLS → 전역 카탈로그 read(USING tenant_id IS NULL) + 테넌트 소유
    grant_applications 초안 적재.
DB 미가용 시 graceful skip. fake e2e(test_mon03_loop)와 동일 결과를 실 어댑터로 재현.
"""

from datetime import date

import psycopg
import pytest
from src.application.use_cases.ingest_grants import ingest_grants
from src.application.use_cases.match_and_draft import GrantCandidate, match_and_draft
from src.domain.entities.grant import Grant, TenantProfile
from src.domain.value_objects.driver_data import GrantCatalog

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_TODAY = date(2026, 6, 24)


def _catalog(external_id: str) -> GrantCatalog:
    return GrantCatalog(
        external_id=external_id,
        title=f"소상공인 지원 {external_id}",
        field="음식점",
        apply_start="20260601",
        apply_end="20260627",
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url=f"https://www.bizinfo.go.kr/{external_id}",
        tenant_id=None,
    )


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A1')",
        (DB_STORE_A, DB_TENANT_A),
    )


def test_app_role_cannot_write_global_catalog(_seed, pg_repo, scope_a):
    """전역 행(tenant_id NULL)은 app role로 INSERT 불가 — tenant_or_global WITH CHECK(설계)."""
    with pytest.raises(psycopg.errors.InsufficientPrivilege):  # RLS WITH CHECK 위반
        ingest_grants(
            catalogs=[_catalog("g1")],
            source="bizinfo",
            repo=pg_repo,
            scope=scope_a,
            extracted_at="2026-06-24T00:00:00Z",
        )


def test_mon03_loop_on_real_postgres(_seed, platform_repo, platform_scope, pg_repo, scope_a):
    # Sense: 플랫폼 service-role로 전역 카탈로그 적재(idempotent).
    report = ingest_grants(
        catalogs=[_catalog("g1"), _catalog("g2"), _catalog("g3"), _catalog("g4")],
        source="bizinfo",
        repo=platform_repo,
        scope=platform_scope,
        extracted_at="2026-06-24T00:00:00Z",
    )
    assert report.inserted == 4

    # idempotent: 재수집해도 중복 적재 0(external_id UNIQUE).
    report2 = ingest_grants(
        catalogs=[_catalog("g1"), _catalog("g5")],
        source="bizinfo",
        repo=platform_repo,
        scope=platform_scope,
        extracted_at="2026-06-24T00:00:00Z",
    )
    assert (report2.inserted, report2.skipped) == (1, 1)

    # Orient/Decide: 테넌트 app role이 전역 카탈로그를 read(RLS USING tenant_id IS NULL).
    catalog_rows = pg_repo.query("grants_catalog", {}, scope_a)
    assert {r["external_id"] for r in catalog_rows} == {"g1", "g2", "g3", "g4", "g5"}

    profile = TenantProfile(
        tenant_id=DB_TENANT_A, biz_type="음식점", region="서울", annual_revenue_krw=50_000_000
    )
    candidates = [
        GrantCandidate(
            grant=Grant(
                external_id=r["external_id"],
                title=r["title"],
                eligible_biz_types=(),
                eligible_regions=(),
                max_revenue_krw=None,
                apply_end=r["apply_end"],
                source_url=r["source_url"],
                confidence=float(r["confidence"]),
            ),
            stale=False,
        )
        for r in catalog_rows
    ]
    outcome = match_and_draft(
        profile=profile,
        candidates=candidates,
        store_id=DB_STORE_A,
        repo=pg_repo,
        scope=scope_a,
        today=_TODAY,
        render_draft=lambda g, p: {"fields": {"biz": p.biz_type}},
    )
    assert len(outcome.drafted) == 5
    assert all(r["status"] == "draft" for r in outcome.drafted)

    # 초안이 테넌트 소유로 영속됐는지 app role read로 확인(jsonb draft 포함).
    drafts = pg_repo.query("grant_applications", {"status": "draft"}, scope_a)
    assert len(drafts) == 5
    assert all(d["draft"]["fields"]["biz"] == "음식점" for d in drafts)
