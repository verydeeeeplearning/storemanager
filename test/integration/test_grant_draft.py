"""테넌트 프로필 → 매칭 + 신청서 초안(L1) (PLAN_04 Phase 3 · SPEC §9.4).

GREEN:
  - 적격 공고 → 초안(status='draft', L1) 적재 + confidence 저장.
  - 비적격/마감경과 제외.
  - stale 또는 저신뢰 → degraded(추천만, 초안 차단).
  - 제출/자격확정 경로 부재(T3): SUBMITTED 상태 없음, submit 함수 부재.
"""

from datetime import date

import pytest
from src.application.use_cases import match_and_draft as mod
from src.application.use_cases.match_and_draft import (
    GrantCandidate,
    match_and_draft,
)
from src.domain.entities.grant import ApplicationStatus, Grant, TenantProfile

from test.fakes import FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.integration]

_TENANT = "11111111-1111-1111-1111-111111111111"
_TODAY = date(2026, 6, 24)


def _grant(external_id="g1", **kw) -> Grant:
    base = dict(
        external_id=external_id,
        title="소상공인 지원금",
        eligible_biz_types=("음식점",),
        eligible_regions=("서울",),
        max_revenue_krw=100_000_000,
        apply_end="20260701",
        source_url="https://www.bizinfo.go.kr/x",
        confidence=0.9,
    )
    base.update(kw)
    return Grant(**base)  # type: ignore[arg-type]


def _profile() -> TenantProfile:
    return TenantProfile(
        tenant_id=_TENANT, biz_type="음식점", region="서울", annual_revenue_krw=50_000_000
    )


def _run(candidates):
    repo = InMemoryStateRepository()
    outcome = match_and_draft(
        profile=_profile(),
        candidates=candidates,
        store_id="s1",
        repo=repo,
        scope=FakeTenantScope(_TENANT),
        today=_TODAY,
        render_draft=lambda g, p: {"fields": {"biz": p.biz_type}},
    )
    return repo, outcome


def test_eligible_grant_produces_l1_draft_with_confidence():
    repo, outcome = _run([GrantCandidate(_grant())])
    assert len(outcome.drafted) == 1
    row = outcome.drafted[0]
    assert row["tenant_id"] == _TENANT
    assert row["status"] == "draft"
    assert row["draft"]["confidence"] == 0.9  # confidence 저장(진단 §C-2)
    assert row["draft"]["autonomy_level"] == "L1"  # L1 고정
    assert row["draft"]["grant_external_id"] == "g1"


def test_ineligible_and_expired_excluded():
    repo, outcome = _run(
        [
            GrantCandidate(_grant("ok")),
            GrantCandidate(_grant("no-biz", eligible_biz_types=("제조업",))),
            GrantCandidate(_grant("expired", apply_end="20260101")),
        ]
    )
    ids = [r["draft"]["grant_external_id"] for r in outcome.drafted]
    assert ids == ["ok"]


def test_stale_or_low_confidence_degraded_only():
    repo, outcome = _run(
        [
            GrantCandidate(_grant("stale"), stale=True),
            GrantCandidate(_grant("low", confidence=0.4)),
            GrantCandidate(_grant("good")),
        ]
    )
    drafted_ids = [r["draft"]["grant_external_id"] for r in outcome.drafted]
    degraded_ids = [g.external_id for g in outcome.degraded]
    assert drafted_ids == ["good"]
    assert sorted(degraded_ids) == ["low", "stale"]  # 적격이나 초안 차단 → 추천만


def test_t3_no_submit_path():
    # ApplicationStatus에 제출/확정 상태 부재.
    names = {s.name for s in ApplicationStatus}
    assert names == {"DRAFT", "EXPIRED"}
    assert "SUBMITTED" not in names and "QUALIFIED" not in names
    # use case 모듈에 제출/확정 함수 부재(구조적 차단).
    assert not hasattr(mod, "submit_application")
    assert not hasattr(mod, "confirm_eligibility")
