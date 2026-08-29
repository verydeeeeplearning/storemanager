"""매장이 서면 저절로 도는 자동화 — **제품 정책 표** (PLAN_60 P2.4 · 진단 A3).

## 🔴 메커니즘은 다 있었는데 큐가 비어 있었다

`automation_registry`(0024) · 스케줄러(P2.7) · `AutomationEventWorker` · run 팩토리 ·
`/tick` 이 전부 서 있었다. 그런데 **에이전트가 한 번도 돌지 않았다.** 실측하면 이유가
단순하다:

| 무엇 | production 경로 |
|---|---|
| `automation_registry` 에 행을 넣는다 | `POST /v1/automations` — **웹 BFF 에 부르는 라우트 0건** |
| `proactive_service_principals` 에 행을 넣는다 | **0건** (시연 시드뿐) |

즉 [[readers-without-a-writer]] 의 반대편이다 — 이번엔 읽는 쪽(스케줄러)이 방금 생겼고
**채우는 쪽**이 없었다. 그리고 부재의 증상은 오류가 아니라 *"발화 0건"* 이라, 정상적으로
한가한 분과 **구별되지 않는다.**

## 🔒 왜 표가 도메인에 있나

*"어떤 capability 가 저절로 도는가 · 언제"* 는 배선 세부가 아니라 **제품 정책**이다.
프로비저너의 SQL 옆에 두면 다음 사람이 그것을 구현 세부로 읽고 조용히 바꾼다. 여기 두면
카탈로그 천장(`max_risk_tier`)과 cron 문법이 **같은 자리에서** 검사된다.

## 🔒 시각은 서울이다

스케줄러가 `datetime.now(KST)` 로 재고 배포 Scheduler 도 `--time-zone "Asia/Seoul"` 이다.
아래 시각은 전부 KST 로 읽는다 — UTC 로 재면 KST 00~09시에만 하루가 밀려 **낮에
확인하면 영원히 정상**으로 보인다([[timezone-boundary-defects]]).

## ⚠️ 여기 없는 capability 는 **의도된 부재**다

- `lab01` — 노무사 Ed25519 검수 게이트(D1). 임의로 켜지 않는다.
- `peo01` — 근무표는 결정론 경로가 소유한다(제품 준비 → `create_product_workflow`).
  `test_prepared_decision_consumer.py` 가 그 부재를 지킨다.
- `peo02` — 지시 매핑이 문구뿐이다(PLAN_55 T4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.capability_catalog import (
    require_agent_run_capability,
    risk_tier_exceeds,
)
from src.domain.services.cron_schedule import cron_matches, parse_cron

__all__ = [
    "DEFAULT_AUTOMATIONS",
    "DefaultAutomation",
    "default_automation_id",
    "validate_default_automations",
]


@dataclass(frozen=True)
class DefaultAutomation:
    """등록부 한 줄이 될 기본값."""

    capability: str
    cron_expr: str
    max_action_risk_tier: ActionRiskTier
    purpose: str
    """사람이 읽는 한 줄. 등록부의 `created_by` 근거 문자열에 실린다."""


DEFAULT_AUTOMATIONS: tuple[DefaultAutomation, ...] = (
    DefaultAutomation(
        capability="exe01",
        # 🔒 매일 오전 9시 30분(KST) — 점주가 오픈 준비를 하는 시간대다. 그보다 이르면
        #    전날 마감 자료가 아직 안 들어와 있고, 늦으면 장사 중에 알림이 온다.
        cron_expr="30 9 * * *",
        max_action_risk_tier=ActionRiskTier.R3,
        purpose="매일 아침 점검 현황을 훑고 빠진 것을 알린다",
    ),
    DefaultAutomation(
        capability="mon03",
        # 🔴 **매일이 아니라 주 1회다.** 공고는 주 단위로 갱신되는데 매일 돌리면 같은
        #    공고로 매일 알림이 간다 — 그러면 점주가 알림함 자체를 안 보게 된다.
        cron_expr="0 10 * * 1",
        max_action_risk_tier=ActionRiskTier.R3,
        purpose="주 1회 지원사업 공고를 조사해 해당되는 것만 올린다",
    ),
)


def default_automation_id(tenant_id: str, store_id: str, capability: str) -> str:
    """이 매장·capability 의 **고정** 자동화 id.

    🔒 프로비저닝은 sweep 마다 다시 돈다. 여기서 `uuid4` 를 쓰면 등록부가 매분 한 줄씩
    자라고, 그 행들이 전부 enabled 라 **같은 일을 하는 run 이 분마다 하나씩** 생긴다.
    """

    return str(
        uuid5(NAMESPACE_URL, f"store-os:default-automation:{tenant_id}:{store_id}:{capability}")
    )


def validate_default_automations(
    table: tuple[DefaultAutomation, ...] | None = None,
) -> tuple[DefaultAutomation, ...]:
    """표가 실제로 발화 가능한지 검사한다 — 등록 **전에** 빨개지도록.

    🔴 세 가지를 각각 본다. 하나만 보면 나머지 둘은 등록까지 통과했다가 **다른 자리에서**
    다른 얼굴로 실패한다: 카탈로그 위반은 run 생성에서, 문법 오류는 스케줄러 로그에서,
    *"문법은 맞지만 안 걸리는 표현"* 은 **아무 데서도** 실패하지 않는다.
    """

    items = DEFAULT_AUTOMATIONS if table is None else table
    seen: set[str] = set()
    for item in items:
        if item.capability in seen:
            raise InvalidValue(f"default automation {item.capability} is declared twice")
        seen.add(item.capability)
        definition = require_agent_run_capability(item.capability)
        if risk_tier_exceeds(item.max_action_risk_tier, definition.max_risk_tier):
            raise InvalidValue(
                f"default automation {item.capability} exceeds the capability risk ceiling"
            )
        parse_cron(item.cron_expr)
        if not _fires_within_a_year(item.cron_expr):
            raise InvalidValue(f"default automation {item.capability} has a cron that never fires")
    return tuple(items)


def _fires_within_a_year(cron_expr: str) -> bool:
    """⚠️ 문법이 맞아도 `0 9 30 2 *`(2월 30일)는 **영원히** 안 걸린다.

    30분 간격으로 훑는다 — 표의 cron 은 전부 정시/반시각이므로 이 간격으로 충분하고,
    분 단위로 훑으면 검사 하나가 50만 회 반복이 된다.
    """

    moment = datetime(2026, 1, 1, 0, 0)
    step = timedelta(minutes=30)
    for _ in range(366 * 48):
        if cron_matches(cron_expr, moment):
            return True
        moment += step
    return False
