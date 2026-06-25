"""MON-03 라이브 end-to-end — 실 기업마당 API → 실 PG 전역 카탈로그 적재.

ingest_bizinfo_grants(composition)로 기업마당에서 실제 공고를 수집해 전역 grants_catalog에
적재한다. BIZINFO_CRTFC_KEY(실 키) 또는 로컬 PG가 없으면 graceful skip(CI-safe). 네트워크·
운영 키가 둘 다 있을 때만 도는 스모크라 일상 회귀에는 영향이 없다.
"""

import os

import pytest

pytestmark = pytest.mark.integration

_KEY = os.environ.get("BIZINFO_CRTFC_KEY")


@pytest.mark.skipif(not _KEY, reason="BIZINFO_CRTFC_KEY 미설정 — 라이브 수집 skip")
def test_ingest_bizinfo_grants_live_to_real_pg(platform_repo, platform_scope, pg_repo, scope_a):
    from src.infrastructure.composition import ingest_bizinfo_grants

    report = ingest_bizinfo_grants(
        repo=platform_repo,
        scope=platform_scope,
        extracted_at="2026-06-25T00:00:00Z",
        rows=10,
        max_pages=1,
    )
    # 실 공고가 1건 이상 적재된다(전역, tenant_id NULL).
    assert report.inserted >= 1  # type: ignore[attr-defined]

    # 테넌트 app role이 전역 카탈로그를 read(RLS USING tenant_id IS NULL).
    rows = pg_repo.query("grants_catalog", {}, scope_a)
    assert len(rows) == report.inserted  # type: ignore[attr-defined]
    assert all(r["source"] == "bizinfo" for r in rows)
