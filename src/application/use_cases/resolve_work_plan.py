"""선언 해소 use case — 매장이 브랜드 선언을 상속한다 (PLAN_61 Phase 1).

매장 선언이 있으면 그것, 없으면 브랜드 선언. 🥇 **어느 층위가 이겼는지를 함께 돌려준다** —
오버라이드가 보이지 않으면 본사가 *"왜 내 표준이 안 도는지"* 를 물을 때 답할 데이터가 없다.

포트에만 의존한다(Clean Arch).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.domain.entities.work_plan import WorkPlan, WorkScope
from src.domain.interfaces.ports import WorkPlanRepositoryPort


@dataclass(frozen=True)
class ResolvedPlan:
    """해소 결과. `overridden` 은 **브랜드 선언이 있는데도** 매장 것이 이겼다는 뜻이다."""

    plan: WorkPlan
    layer: WorkScope
    overridden: bool


def resolve_work_plan(
    *,
    repo: WorkPlanRepositoryPort,
    tenant_id: str,
    store_id: str,
    operation_kind: str,
    at: datetime,
) -> ResolvedPlan | None:
    """이 매장에 지금 적용되는 선언. 없으면 `None`."""
    brand = repo.find(tenant_id=tenant_id, store_id=None, operation_kind=operation_kind, at=at)
    store = repo.find(tenant_id=tenant_id, store_id=store_id, operation_kind=operation_kind, at=at)

    if store is not None:
        # 🔒 브랜드가 없으면 오버라이드가 아니다 — 덮을 것이 없었다. 이 구별이 없으면
        #    본사 표준이 없는 테넌트의 모든 선언이 '오버라이드' 로 보이고 목록이 무의미해진다.
        return ResolvedPlan(plan=store, layer=WorkScope.STORE, overridden=brand is not None)
    if brand is not None:
        return ResolvedPlan(plan=brand, layer=WorkScope.BRAND, overridden=False)
    return None
