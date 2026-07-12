"""판매량 수집 use case + 입력 품질 평가 (PLAN_05B Phase 2 · SPEC §9.3).

Phase 1은 USER-INPUT 판매량, POS 연동은 Phase 2(`source="pos"`). `sales` 엔티티에 테넌트
스코프로 적재(RLS). 품질 score는 도메인 `input_quality_score`로 결정(원가 결측·POS 부재 반영).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import uuid4

from src.domain.errors import CrossTenantAccess
from src.domain.interfaces.ports import (
    PolicySnapshot,
    Row,
    SalesSourcePort,
    StateRepository,
    TenantScope,
)
from src.domain.services.margin_calc import input_quality_score


@dataclass(frozen=True)
class SaleLine:
    """메뉴별 판매량 1건."""

    menu_id: str
    units_sold: int
    amount_krw: int = 0
    store_id: str | None = None
    sold_at: str | None = None
    source_row_id: str | None = None


@dataclass(frozen=True)
class SalesReport:
    """판매량 적재 결과."""

    inserted: int
    sales_from_pos: bool
    rows: tuple[Row, ...]
    snapshot_row: Row | None = None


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
            "qty": line.units_sold,
            "amount": line.amount_krw,
            "store_id": line.store_id,
            "sold_at": line.sold_at,
            "business_date": line.sold_at,
            "source_row_id": line.source_row_id,
            "source": source,
        }
        rows.append(repo.insert("sales", row, scope))
    return SalesReport(inserted=len(rows), sales_from_pos=source == "pos", rows=tuple(rows))


def ingest_sales_from_source(
    *,
    source: SalesSourcePort,
    repo: StateRepository,
    scope: TenantScope,
    period_start: str,
    period_end: str,
    credential_ref: str,
    policy: PolicySnapshot | None = None,
) -> SalesReport:
    """POS/카드사 소스(SalesSourcePort)에서 매출을 수집해 `sales`에 적재(source='pos').

    [Phase2 실POS] per-menu 소스(토스플레이스)는 메뉴별 라인을 그대로 적재하고, aggregate 소스
    (CODEF)는 라인이 없어 0건 적재되되 총액은 스냅샷에 보존된다. 포트(SalesSourcePort·
    StateRepository)에만 의존한다(Clean Arch — 드라이버는 composition root에서 주입).
    """
    snapshot = source.fetch(
        tenant_id=scope.tenant_id,
        period_start=period_start,
        period_end=period_end,
        credential_ref=credential_ref,
        policy=policy,
    )
    if snapshot.tenant_id != scope.tenant_id:
        raise CrossTenantAccess(
            f"매출 스냅샷 tenant 불일치: scope={scope.tenant_id}, snapshot={snapshot.tenant_id}"
        )
    snapshot_row = repo.insert(
        "sales_snapshots",
        {
            "id": str(uuid4()),
            "tenant_id": scope.tenant_id,
            "store_id": snapshot.store_id,
            "source": snapshot.source,
            "period_start": snapshot.period_start,
            "period_end": snapshot.period_end,
            "total_sales_krw": snapshot.total_sales_krw,
            "currency": snapshot.currency,
            "captured_at": snapshot.captured_at or None,
            "raw_ref": snapshot.raw_ref,
            "source_url": snapshot.source_url,
        },
        scope,
    )
    lines = [
        SaleLine(
            menu_id=line.menu_id,
            units_sold=line.units_sold,
            amount_krw=line.amount_krw,
            store_id=snapshot.store_id,
            sold_at=line.business_date,
            source_row_id=line.source_row_id,
        )
        for line in snapshot.lines
    ]
    report = ingest_sales(sales=lines, repo=repo, scope=scope, source="pos")
    return SalesReport(
        inserted=report.inserted,
        sales_from_pos=True,
        rows=report.rows,
        snapshot_row=snapshot_row,
    )


def assess_input_quality(
    *, repo: StateRepository, scope: TenantScope, sales_from_pos: bool
) -> float:
    """등록된 메뉴 원가 완성도 + 판매량 출처로 입력 품질 score[0,1] 산출."""
    rows = repo.query("menu_costs", {}, scope)
    priced = sum(1 for row in rows if row.get("priced"))
    return input_quality_score(
        total_menus=len(rows), menus_priced=priced, sales_from_pos=sales_from_pos
    )
