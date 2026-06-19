"""판매량 수집 use case + 입력 품질 평가 (PLAN_05B Phase 2 · SPEC §9.3).

Phase 1은 USER-INPUT 판매량, POS 연동은 Phase 2(`source="pos"`). `sales` 엔티티에 테넌트
스코프로 적재(RLS). 품질 score는 도메인 `input_quality_score`로 결정(원가 결측·POS 부재 반영).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import uuid4

from src.domain.interfaces.ports import Row, StateRepository, TenantScope
from src.domain.services.margin_calc import input_quality_score


@dataclass(frozen=True)
class SaleLine:
    """메뉴별 판매량 1건."""

    menu_id: str
    units_sold: int


@dataclass(frozen=True)
class SalesReport:
    """판매량 적재 결과."""

    inserted: int
    sales_from_pos: bool
    rows: tuple[Row, ...]


def ingest_sales(
    *,
    sales: Sequence[SaleLine],
    repo: StateRepository,
    scope: TenantScope,
    source: str = "input",
) -> SalesReport:
    """판매량을 `sales`에 적재. source는 'input'(USER) 또는 'pos'(Phase 2)."""
    rows: list[Row] = []
    for line in sales:
        row: Row = {
            "id": str(uuid4()),
            "tenant_id": scope.tenant_id,
            "menu_id": line.menu_id,
            "units_sold": line.units_sold,
            "source": source,
        }
        rows.append(repo.insert("sales", row, scope))
    return SalesReport(inserted=len(rows), sales_from_pos=source == "pos", rows=tuple(rows))


def assess_input_quality(
    *, repo: StateRepository, scope: TenantScope, sales_from_pos: bool
) -> float:
    """등록된 메뉴 원가 완성도 + 판매량 출처로 입력 품질 score[0,1] 산출."""
    rows = repo.query("menu_costs", {}, scope)
    priced = sum(1 for row in rows if row.get("priced"))
    return input_quality_score(
        total_menus=len(rows), menus_priced=priced, sales_from_pos=sales_from_pos
    )
