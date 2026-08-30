"""기본 자동화 표 — 매장이 서면 무엇이 저절로 도는가 (PLAN_60 P2.4 · 진단 A3).

## 🔴 왜 이 표가 필요했나

`automation_registry` · 스케줄러 · 워커 · run 팩토리가 전부 서 있는데 **에이전트가 한
번도 돌지 않았다.** 빠진 것은 메커니즘이 아니라 **등록부에 들어갈 행**이었다 —
`automation_registry` 에 행을 넣는 production 경로는 `/v1/automations` 하나인데 웹 BFF
에 그것을 부르는 라우트가 **0건**이고, 실제로 행을 넣은 것은 시연 시드뿐이었다
([[readers-without-a-writer]] 의 또 다른 얼굴: 이번엔 **큐를 채우는 쪽**이 없었다).

## 🔒 표를 도메인에 두는 이유

*"어떤 capability 가 저절로 도는가"* 는 배선이 아니라 **제품 정책**이다. SQL 옆에 두면
다음 사람이 그것을 배선 세부로 읽고 조용히 바꾼다. 여기 두면 카탈로그 천장·cron 문법이
**같은 자리에서** 검사된다.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.capability_catalog import require_capability, risk_tier_exceeds
from src.domain.services.cron_schedule import cron_matches, parse_cron
from src.domain.services.default_automations import (
    DEFAULT_AUTOMATIONS,
    DefaultAutomation,
    default_automation_id,
    validate_default_automations,
)

_TENANT = "11111111-1111-4111-8111-111111111111"
_STORE = "22222222-2222-4222-8222-222222222222"


def test_the_table_is_not_empty_and_declares_only_agent_run_capabilities() -> None:
    """🔒 표가 비면 이 작업 전체가 **아무것도 하지 않는다** — 그리고 조용하다."""

    assert DEFAULT_AUTOMATIONS, "기본 자동화가 0건이면 에이전트는 여전히 안 돈다"
    for item in DEFAULT_AUTOMATIONS:
        definition = require_capability(item.capability)
        assert definition.agent_run_enabled, (
            f"{item.capability} 는 outer graph run 이 막혀 있다 — 등록해도 run 생성에서 거부된다"
        )


def test_every_risk_ceiling_stays_inside_the_capability_catalog() -> None:
    """🔴 천장을 넘으면 등록은 되고 **run 생성에서** 거부된다.

    그 실패는 스케줄러 로그의 자동화 id 하나로만 보이므로, 원인이 *"표의 값이 카탈로그를
    넘었다"* 라는 것을 되짚을 수 없다. 여기서 먼저 빨개진다.
    """

    for item in DEFAULT_AUTOMATIONS:
        ceiling = require_capability(item.capability).max_risk_tier
        assert not risk_tier_exceeds(item.max_action_risk_tier, ceiling), (
            f"{item.capability} 의 기본 위험 상한이 카탈로그 천장({ceiling})을 넘는다"
        )


def test_every_cron_parses_and_actually_fires_at_the_declared_moment() -> None:
    """⚠️ 등록부는 `cron_expr` 를 *"비어 있지 않다"* 만 검사한다 — `"매일 아침"` 도 저장된다.

    파싱만 확인하면 **한 번도 걸리지 않는 표현**을 통과시킨다(`0 9 30 2 *` 는 문법상
    정상이지만 2월 30일이다). 그래서 파싱과 **발화**를 함께 잰다.
    """

    for item in DEFAULT_AUTOMATIONS:
        parse_cron(item.cron_expr)
        moment = datetime(2026, 1, 1, 0, 0)
        # 한 해를 분이 아니라 시간 단위로 훑는다 — 표의 cron 은 전부 정시/반시각이다.
        fired = any(
            cron_matches(item.cron_expr, moment + timedelta(minutes=step))
            for step in range(0, 366 * 24 * 60, 30)
        )
        assert fired, f"{item.capability} 의 cron '{item.cron_expr}' 은 1년 동안 한 번도 안 걸린다"


def test_ids_are_deterministic_per_store_so_provisioning_can_repeat() -> None:
    """🔒 프로비저닝은 **매 sweep 마다** 다시 돈다. id 가 매번 새로우면 등록부가 무한히 자란다."""

    first = default_automation_id(_TENANT, _STORE, "exe01")
    again = default_automation_id(_TENANT, _STORE, "exe01")
    assert first == again
    assert first != default_automation_id(_TENANT, _STORE, "mon03")
    other_store = "33333333-3333-4333-8333-333333333333"
    assert first != default_automation_id(_TENANT, other_store, "exe01")
    other_tenant = "44444444-4444-4444-8444-444444444444"
    assert first != default_automation_id(other_tenant, _STORE, "exe01")


def test_the_same_capability_is_not_declared_twice() -> None:
    """🔴 같은 capability 가 두 줄이면 id 가 겹쳐 **뒤 줄이 조용히 진다**."""

    capabilities = [item.capability for item in DEFAULT_AUTOMATIONS]
    assert len(capabilities) == len(set(capabilities))


def test_validation_rejects_a_capability_outside_the_catalog() -> None:
    """양성 대조 — 검사기가 실제로 무언가를 막는가."""

    with pytest.raises(InvalidValue):
        validate_default_automations(
            (
                DefaultAutomation(
                    capability="no_such_capability",
                    cron_expr="0 9 * * *",
                    max_action_risk_tier=ActionRiskTier.R1,
                    purpose="양성 대조",
                ),
            )
        )


def test_validation_rejects_a_cron_that_never_fires() -> None:
    """⚠️ 문법은 맞는데 2월 30일이다 — 등록되면 **영원히 조용하다**."""

    with pytest.raises(InvalidValue):
        validate_default_automations(
            (
                DefaultAutomation(
                    capability="exe01",
                    cron_expr="0 9 30 2 *",
                    max_action_risk_tier=ActionRiskTier.R1,
                    purpose="양성 대조",
                ),
            )
        )


def test_the_shipped_table_passes_its_own_validator() -> None:
    validate_default_automations()
