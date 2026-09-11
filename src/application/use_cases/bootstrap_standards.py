"""신규 매장에 업종 기본값을 심는다 (PLAN_61 Phase 6.9).

🔴 **이것이 Phase 5.16 이 등재한 공백의 반대편이다.** Phase 5 가 근거 평면을 *읽는 쪽*을
만들었고 여기가 *쓰는 쪽*이다. 이것 없이 5 만 끝내면 평면이 비어 있고, 화면은
*"아직 없습니다"* 를 그리는데 그것이 **정상 저하처럼 보인다**([[readers-without-a-writer]]).

## 🔒 삽입이 아니라 **수렴**이다

`AutomationProvisioner` 와 같은 자리에서 주기적으로 돈다. 두 번째 실행이 행을 늘리면
매일 늘어난다. 그래서 `template_id` 를 결정론적으로 만들고(같은 매장·같은 주기 →
같은 id) 쓰기는 전부 멱등이다.

## 🔴 모르는 업종은 **조용히 아무것도 안 한다**

기준이 0인 것이 이 제품의 정상 상태(M0)다. 여기서 예외를 던지면 아직 카탈로그가 없는
업종의 매장 등록이 통째로 fail-closed 된다. 관측이 쌓이면 `OBSERVED` 가 자란다(6.3).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.domain.entities.work_plan import WorkPlan

if TYPE_CHECKING:
    from src.domain.interfaces.ports import IndustryDefaultsPort, WorkPlanWriterPort
    from src.domain.value_objects.industry_default import IndustryDefault

#: 🔒 결정론적 `template_id` 의 namespace. 같은 매장·같은 주기는 언제나 같은 id 가 되어야
#:    두 번째 실행이 새 선언을 만들지 않는다.
_NAMESPACE = uuid.UUID("6b1f0d3a-0000-4000-8000-000000000061")

#: 선언을 심은 주체. 🔒 사람 id 를 쓰지 않는다 — 나중에 *"누가 이 기준을 넣었나"* 를 물을 때
#:    *"우리가 업종 기본값으로 깔았다"* 가 답이어야 한다.
PLANTED_BY = "industry-defaults"

_TIMEZONE = "Asia/Seoul"
_CALENDAR_RULE = "daily"


def bootstrap_standards(
    *,
    tenant_id: str,
    store_id: str,
    industry: str,
    catalog: IndustryDefaultsPort,
    writer: WorkPlanWriterPort,
    at: datetime | None = None,
) -> tuple[str, ...]:
    """업종 기본값을 `provisional=True` 로 심는다. 반환 = 심은 `item_id` 전부.

    `at`은 최초 삽입의 효력시각이다. 재시도는 처음 저장된 시각을 유지하며,
    호출 시각 차이로 같은 기본값을 다른 선언으로 취급하지 않는다([[clock-dependent-defects]]).
    """
    defaults = catalog.load(industry)
    if not defaults:
        return ()

    effective_from = at or datetime.now(UTC)
    by_kind: dict[str, list[IndustryDefault]] = {}
    for default in defaults:
        by_kind.setdefault(default.operation_kind, []).append(default)

    planted: list[str] = []
    for operation_kind, group in sorted(by_kind.items()):
        plan = WorkPlan(
            template_id=str(uuid.uuid5(_NAMESPACE, f"{tenant_id}:{store_id}:{operation_kind}")),
            tenant_id=tenant_id,
            store_id=store_id,
            operation_kind=operation_kind,
            version=1,
            effective_from=effective_from,
            timezone=_TIMEZONE,
            calendar_rule=_CALENDAR_RULE,
            items=tuple(default.as_item() for default in group),
            created_by=PLANTED_BY,
        )
        planted.extend(writer.plant(plan, preserve_initial_effective_from=True))
    return tuple(planted)
