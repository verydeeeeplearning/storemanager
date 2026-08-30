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


_SCANNED_MODULES = ("ingest_grants", "match_and_draft", "notify_deadline", "improve_matching")


def _offending_callables(module, mod_name: str) -> list[str]:
    """모듈의 함수 이름에서 금지 토큰을 찾는다. 반환 = 위반 목록(스캔한 함수 수는 별도)."""
    return [
        f"{mod_name}.{name}"
        for name, _ in inspect.getmembers(module, inspect.isfunction)
        if any(token in name.lower() for token in _FORBIDDEN)
    ]


def test_no_submit_callable_in_use_cases():
    offenders: list[str] = []
    scanned = 0
    for mod_name in _SCANNED_MODULES:
        # 🔒 여기서 `except ModuleNotFoundError: continue` 를 쓰지 않는다. 원래 그렇게
        #    적혀 있었고(improve_matching 이 Phase 5 예정이었다) 그 모듈은 이미 들어왔다.
        #    남겨 두면 **네 모듈이 전부 사라져도 이 테스트는 통과한다** — 이름이 바뀌는
        #    리팩터 하나로 T3 강제가 조용히 0건이 된다.
        module = importlib.import_module(f"src.application.use_cases.{mod_name}")
        scanned += len(inspect.getmembers(module, inspect.isfunction))
        offenders.extend(_offending_callables(module, mod_name))

    assert scanned >= len(_SCANNED_MODULES), (
        f"함수를 {scanned}개만 훑었다 — 모듈이 비었거나 전부 클래스 메서드로 옮겨갔다. "
        "그러면 아래 단언은 **아무것도 검사하지 않으면서** 통과한다"
    )
    assert not offenders, f"{offenders} — 제출/자격확정 경로 부재여야 함(T3)"


def test_the_token_scan_would_catch_a_submit_callable():
    """🔒 양성 대조 — 금지 토큰 검사가 **실제로 발화한다**.

    위 테스트는 `not offenders` 다. 토큰 목록이 비거나 매칭이 망가지면 위반이 들어와도
    초록이고, 그때 *"위반 없음"* 과 *"검사 못 함"* 이 같은 모양으로 보인다.
    """
    import types

    planted = types.ModuleType("planted")
    planted.submit_application = lambda: None  # type: ignore[attr-defined]
    planted.render_draft = lambda: None  # type: ignore[attr-defined]

    caught = _offending_callables(planted, "planted")
    assert caught == ["planted.submit_application"], (
        f"심어 둔 제출 함수를 못 잡았거나 합법 함수를 잘못 잡았다: {caught}"
    )
