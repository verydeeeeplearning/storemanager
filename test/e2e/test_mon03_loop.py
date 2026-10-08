"""MON-03 운영 루프 — 수집→매칭→초안→알림 (PLAN_04 Phase 5 · SPEC §6.3).

GREEN: 기업마당 수집(전역 적재) → 테넌트 매칭 → 초안(L1) → 마감 알림.
(수령 성공/실패 telemetry → 매칭 개선 '제안' 구간은 PLAN_70 Phase 2 에서 지웠다.)
"""

from datetime import date, datetime

import pytest
from src.application.use_cases.ingest_grants import ingest_grants
from src.application.use_cases.match_and_draft import GrantCandidate, match_and_draft
from src.application.use_cases.notify_deadline import DeadlineCandidate, sweep_grant_deadlines
from src.domain.entities.grant import Grant, TenantProfile
from src.domain.services.korea_time import KST
from src.domain.value_objects.driver_data import GrantCatalog

from test.fakes import FakeTenantScope, InMemoryStateRepository
from test.support.deadline_store import InMemoryDeadlineStore

pytestmark = [pytest.mark.e2e_loop]

_TENANT = "11111111-1111-1111-1111-111111111111"
_TODAY = date(2026, 6, 24)


def _catalog(external_id: str) -> GrantCatalog:
    return GrantCatalog(
        external_id=external_id,
        title=f"소상공인 지원 {external_id}",
        field="음식점",
        apply_start="20260601",
        apply_end="20260627",  # D-3
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url=f"https://www.bizinfo.go.kr/{external_id}",
        tenant_id=None,
    )


def _project(row: dict) -> GrantCandidate:
    """카탈로그 행 → 매칭 후보(eligibility는 best-effort 개방 — Learn이 정교화)."""
    grant = Grant(
        external_id=row["external_id"],
        title=row["title"],
        eligible_biz_types=(),
        eligible_regions=(),
        max_revenue_krw=None,
        apply_end=row["apply_end"],
        source_url=row["source_url"],
        confidence=row["confidence"],
    )
    return GrantCandidate(grant=grant, stale=False)


def test_mon03_full_loop():
    repo = InMemoryStateRepository()
    scope = FakeTenantScope(_TENANT)
    profile = TenantProfile(
        tenant_id=_TENANT, biz_type="음식점", region="서울", annual_revenue_krw=50_000_000
    )

    # Sense: 기업마당 수집 → 전역 카탈로그 적재(idempotent).
    report = ingest_grants(
        catalogs=[_catalog("g1"), _catalog("g2"), _catalog("g3"), _catalog("g4")],
        source="bizinfo",
        repo=repo,
        scope=scope,
        extracted_at="2026-06-24T00:00:00Z",
    )
    assert report.inserted == 4

    # Orient/Decide: 매칭 + 초안(L1).
    candidates = [_project(r) for r in report.rows]
    outcome = match_and_draft(
        profile=profile,
        candidates=candidates,
        store_id="s1",
        repo=repo,
        scope=scope,
        today=_TODAY,
        render_draft=lambda g, p: {"fields": {"biz": p.biz_type}},
    )
    assert len(outcome.drafted) == 4
    assert all(r["status"] == "draft" for r in outcome.drafted)

    # Act: 마감 임박(D-3) 알림 - 하루 1회 점검이 매장 s1 의 후보 4건에 앱 안 알림을 한 번씩 만든다.
    store = InMemoryDeadlineStore(
        [
            DeadlineCandidate(
                store_id="s1",
                grant_id=r["external_id"],
                title=r["title"],
                apply_end=r["apply_end"],
                eligibility="pass",
            )
            for r in report.rows
        ]
    )
    now = datetime(2026, 6, 24, 10, 0, tzinfo=KST)
    sweep = sweep_grant_deadlines(tenant_id=_TENANT, now=now, candidates=store, log=store)
    assert sweep.alerts == 4  # 전부 D-3
    assert {alert.days_left for alert in store.alerts} == {3}
    # 같은 날 점검이 한 번 더 돌아도 알림은 늘지 않는다.
    again = sweep_grant_deadlines(tenant_id=_TENANT, now=now, candidates=store, log=store)
    assert again.skipped_reason == "already_swept"
    assert len(store.alerts) == 4
