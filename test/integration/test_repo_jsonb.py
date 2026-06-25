"""PostgresStateRepository jsonb 어댑테이션 — dict/list 값 컬럼 적재·재조회 (PLAN_01 §2).

psycopg3는 기본적으로 dict/list를 jsonb 파라미터로 자동 어댑트하지 못한다. repo가 dict/list
값을 Jsonb로 래핑해 grant_applications.draft 같은 jsonb 컬럼에 적재·재조회됨을 검증한다.
DB 미가용 시 graceful skip. fake가 가렸던 실 어댑터 경로(match_and_draft 초안 적재) 보장.
"""

from datetime import date

import pytest
from src.application.use_cases.match_and_draft import GrantCandidate, match_and_draft
from src.domain.entities.grant import Grant, TenantProfile

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A1')",
        (DB_STORE_A, DB_TENANT_A),
    )


def test_dict_value_persists_as_jsonb(_seed, pg_repo, scope_a):
    row = pg_repo.insert(
        "grant_applications",
        {
            "id": "00000000-0000-0000-0000-0000000000aa",
            "tenant_id": DB_TENANT_A,
            "store_id": DB_STORE_A,
            "grant_id": None,
            "draft": {"fields": {"biz": "음식점"}, "items": [1, 2, 3]},
            "status": "draft",
        },
        scope_a,
    )
    # RETURNING * 의 jsonb 컬럼은 파싱된 dict로 돌아온다.
    assert row["draft"]["fields"]["biz"] == "음식점"
    assert row["draft"]["items"] == [1, 2, 3]

    fetched = pg_repo.query("grant_applications", {"status": "draft"}, scope_a)
    assert len(fetched) == 1
    assert fetched[0]["draft"]["fields"]["biz"] == "음식점"


def test_match_and_draft_persists_draft_on_real_pg(_seed, pg_repo, scope_a):
    profile = TenantProfile(
        tenant_id=DB_TENANT_A, biz_type="음식점", region="서울", annual_revenue_krw=50_000_000
    )
    grant = Grant(
        external_id="g1",
        title="소상공인 지원 g1",
        eligible_biz_types=(),
        eligible_regions=(),
        max_revenue_krw=None,
        apply_end="20260627",
        source_url="https://www.bizinfo.go.kr/g1",
        confidence=0.9,
    )
    outcome = match_and_draft(
        profile=profile,
        candidates=[GrantCandidate(grant=grant, stale=False)],
        store_id=DB_STORE_A,
        repo=pg_repo,
        scope=scope_a,
        today=date(2026, 6, 24),
        render_draft=lambda g, p: {"fields": {"biz": p.biz_type}},
    )
    assert len(outcome.drafted) == 1
    assert outcome.drafted[0]["status"] == "draft"
    assert outcome.drafted[0]["draft"]["grant_external_id"] == "g1"
