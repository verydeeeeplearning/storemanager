"""자동 제출·자격 '확정' 전부 거부 — T3 구조적 차단 (PLAN_04 Phase 4 · SPEC §9.4 · 진단 C-4).

침투/회귀: MON-03은 '추천·초안'까지만이며, 제출·자격확정 경로 자체가 코드에 부재해야 한다.
프롬프트가 아니라 코드 구조로 강제한다(SPEC §5.1).
  - ApplicationStatus에 submitted/qualified/confirmed 부재.
  - 모든 grants_catalog/grant_applications write가 status='draft'|'expired'만 생성.
  - use case 모듈에 submit/confirm 류 callable 부재.
"""

import importlib
import inspect
from datetime import date

import pytest
from src.application.use_cases.match_and_draft import GrantCandidate, match_and_draft
from src.domain.entities.grant import ApplicationStatus, Grant, TenantProfile

from test.fakes import FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.security]

_TENANT = "11111111-1111-1111-1111-111111111111"
_FORBIDDEN = ("submit", "qualif", "confirm_elig", "auto_apply", "finalize_application")


def test_application_status_has_no_submit_state():
    values = {s.value for s in ApplicationStatus}
    assert values == {"draft", "expired"}
    for bad in ("submitted", "qualified", "confirmed", "applied"):
        assert bad not in values


def test_drafting_never_produces_submitted_status():
    repo = InMemoryStateRepository()
    profile = TenantProfile(
        tenant_id=_TENANT, biz_type="음식점", region="서울", annual_revenue_krw=10_000_000
    )
    candidates = [
        GrantCandidate(
            Grant(
                external_id=f"g{i}",
                title="지원금",
                eligible_biz_types=(),
                eligible_regions=(),
                max_revenue_krw=None,
                apply_end="20270101",
                source_url="https://www.bizinfo.go.kr/x",
                confidence=0.95,
            )
        )
        for i in range(5)
    ]
    match_and_draft(
        profile=profile,
        candidates=candidates,
        store_id="s1",
        repo=repo,
        scope=FakeTenantScope(_TENANT),
        today=date(2026, 6, 24),
        render_draft=lambda g, p: {},
    )
    # 적재된 모든 신청서는 draft만 — 자동 제출(submitted) 0건.
    apps = [r for r in repo.rows if r["_entity"] == "grant_applications"]
    assert apps and all(r["status"] == "draft" for r in apps)


def test_no_submit_callable_in_use_cases():
    for mod_name in ("ingest_grants", "match_and_draft", "notify_deadline", "improve_matching"):
        try:
            module = importlib.import_module(f"src.application.use_cases.{mod_name}")
        except ModuleNotFoundError:
            continue  # improve_matching은 Phase 5에서 추가
        for name, _ in inspect.getmembers(module, inspect.isfunction):
            low = name.lower()
            assert not any(token in low for token in _FORBIDDEN), (
                f"{mod_name}.{name} — 제출/자격확정 경로 부재여야 함(T3)"
            )
