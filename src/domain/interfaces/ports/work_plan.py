"""선언 저장소 포트 (PLAN_61 Phase 1).

`WorkPlan` 을 층위(브랜드 / 매장)별로 찾는다. 상속·오버라이드 **판단은 use case 의 일**이고
이 포트는 *"그 층위에 선언이 있는가"* 만 답한다 — 저장소가 정책을 알면 저장소를 바꿀 때
정책이 함께 바뀐다.

🔒 entities 는 `TYPE_CHECKING` 안에서만 import 한다(레포 관례 — `assistant.py`·`state_runtime.py`).
런타임 import 로 두면 `ports` ↔ `entities` 순환이 생기는데, 그 순환은 테스트가 entities 를
먼저 import 하면 **재현되지 않아** 초록으로 지나간다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from datetime import datetime

    from src.domain.entities.work_plan import WorkPlan


@runtime_checkable
class WorkPlanRepositoryPort(Protocol):
    """한 층위의 선언을 찾는다. 없으면 `None` — 🔒 빈 선언을 지어내지 않는다."""

    def find(
        self,
        *,
        tenant_id: str,
        store_id: str | None,
        operation_kind: str,
        at: datetime,
    ) -> WorkPlan | None:
        """`at` 시점에 발효 중인 선언. `store_id=None` 이면 브랜드 층위를 찾는다."""
        ...
