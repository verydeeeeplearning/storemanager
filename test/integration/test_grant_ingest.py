"""기업마당/K-Startup/crawl 수집 → grants_catalog 전역 적재 (PLAN_04 Phase 2 · SPEC §9.4).

GREEN:
  - GrantCatalog → 전역 카탈로그(tenant_id NULL) 적재, source_url·공고ID·추출일·confidence 저장.
  - 동일 공고 재수집 idempotent(중복 적재 0).
  - 소스유형→trust/injection_policy 기본값(T5-F4): crawl 저신뢰 → quarantine 강등.
  - (DB) migration 0005 메타 컬럼 존재 + external_id UNIQUE 중복 거부 — Postgres 미가용 시 skip.
"""

import uuid

import pytest
from src.application.use_cases.ingest_grants import ingest_grants
from src.domain.value_objects.driver_data import GrantCatalog

from test.fakes import InMemoryStateRepository

pytestmark = [pytest.mark.integration]

_EXTRACTED_AT = "2026-06-19T00:00:00Z"


def _catalog(external_id: str, **kw) -> GrantCatalog:
    base = dict(
        external_id=external_id,
        title="소상공인 지원",
        field="음식점",
        apply_start="20260601",
        apply_end="20260701",
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url="https://www.bizinfo.go.kr/x",
        tenant_id=None,
    )
    base.update(kw)
    return GrantCatalog(**base)  # type: ignore[arg-type]


def _scope():
    from test.fakes import FakeTenantScope

    return FakeTenantScope("11111111-1111-1111-1111-111111111111")


def test_ingest_global_with_metadata():
    repo = InMemoryStateRepository()
    report = ingest_grants(
        catalogs=[_catalog("g1"), _catalog("g2")],
        source="bizinfo",
        repo=repo,
        scope=_scope(),
        extracted_at=_EXTRACTED_AT,
    )
    assert report.inserted == 2 and report.skipped == 0
    row = report.rows[0]
    # 전역 카탈로그 + 추적 메타.
    assert row["tenant_id"] is None
    assert row["external_id"] == "g1"
    assert row["source_url"] == "https://www.bizinfo.go.kr/x"
    assert row["extracted_at"] == _EXTRACTED_AT
    assert row["confidence"] == pytest.approx(0.95)  # bizinfo official
    assert row["source_type"] == "official_api"
    assert row["trust_level"] == "official"
    assert row["injection_policy"] == "allow"


def test_ingest_is_idempotent_on_external_id():
    repo = InMemoryStateRepository()
    scope = _scope()
    first = ingest_grants(
        catalogs=[_catalog("g1"), _catalog("g2")],
        source="bizinfo",
        repo=repo,
        scope=scope,
        extracted_at=_EXTRACTED_AT,
    )
    # 재수집(같은 공고 + 신규 1건) → 기존 2건 스킵, 신규 1건만 적재.
    second = ingest_grants(
        catalogs=[_catalog("g1"), _catalog("g2"), _catalog("g3")],
        source="bizinfo",
        repo=repo,
        scope=scope,
        extracted_at=_EXTRACTED_AT,
    )
    assert first.inserted == 2
    assert second.inserted == 1 and second.skipped == 2
    catalog_rows = [r for r in repo.rows if r["_entity"] == "grants_catalog"]
    assert len(catalog_rows) == 3  # 중복 적재 없음


def test_kstartup_secondary_trust_and_confidence():
    repo = InMemoryStateRepository()
    report = ingest_grants(
        catalogs=[_catalog("k1")],
        source="kstartup",
        repo=repo,
        scope=_scope(),
        extracted_at=_EXTRACTED_AT,
    )
    row = report.rows[0]
    assert row["source_type"] == "driver_normalized"
    assert row["trust_level"] == "curated"
    assert row["confidence"] == pytest.approx(0.85)


def test_crawl_low_confidence_quarantines():
    repo = InMemoryStateRepository()
    report = ingest_grants(
        catalogs=[_catalog("c1")],
        source="local_crawl",
        repo=repo,
        scope=_scope(),
        extracted_at=_EXTRACTED_AT,
        low_confidence=True,
    )
    row = report.rows[0]
    # 저신뢰 crawl: sanitize → quarantine 강등 + confidence 강등.
    assert row["injection_policy"] == "quarantine"
    assert row["confidence"] == pytest.approx(0.25)  # 0.5 * 0.5


def test_grants_catalog_ddl_and_unique(pg_admin):
    """migration 0005 메타 컬럼 + external_id UNIQUE (DB 미가용 시 conftest가 skip)."""
    import psycopg

    gid1, gid2 = str(uuid.uuid4()), str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO grants_catalog(id, tenant_id, external_id, title, source_url, "
        "source_type, trust_level, injection_policy, confidence, ttl_days, extracted_at) "
        "VALUES (%s, NULL, 'pblanc-1', 't', 'u', 'official_api', 'official', 'allow', "
        "0.95, 2, now())",
        (gid1,),
    )
    # 같은 external_id 재적재 → UNIQUE 위반(idempotent 보장의 DB 백스톱).
    with pytest.raises(psycopg.errors.UniqueViolation):
        pg_admin.execute(
            "INSERT INTO grants_catalog(id, tenant_id, external_id) VALUES (%s, NULL, 'pblanc-1')",
            (gid2,),
        )
