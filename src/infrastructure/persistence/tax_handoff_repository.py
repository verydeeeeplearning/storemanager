"""P71-F027 `TaxHandoffSource`의 PostgreSQL 구현.

일별 숫자는 마진 화면과 **같은 함수**(`PostgresFinanceService.margins_from_cursor`와
`_read_inputs`/`_normalize_sales`)로 만든다. 같은 기간의 매출과 직접 재료비가 화면과 파일에서
다를 수 없게 하려는 것이며, 판매 원천 우선순위(P71-F051)도 `_read_inputs` 안에서 이미 적용된다.

모든 읽기는 한 트랜잭션 안에서 테넌트 범위(RLS GUC)를 적용하고, 같은 트랜잭션에서 역할, 매장
범위, 유료 기능(F05)을 확인한다. 어디에도 쓰지 않는다.

매입은 입고 기록(`order_arrival_events`) 수량에 발주 제안의 단가를 곱한 값이다. 공급자 청구서나
세금계산서 금액이 아니므로 산정 기준 열에 그렇게 밝힌다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.interfaces.ports import TaxHandoffActor
from src.domain.services.korea_time import KST
from src.domain.services.tax_handoff import (
    DayFigures,
    ExcludedMenu,
    FixedCostSetting,
    HandoffInput,
    MenuFigure,
    PurchaseFigure,
)
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]

#: 입력이 빠졌다는 뜻이 아닌 경고. 완료 판정에서 제외한다.
_NON_GAP_WARNING_PREFIXES = (
    "stale_",  # 지난 날짜는 항상 오래된 입력이다. 세무 자료의 결함이 아니다.
    "sales_amount_differs_from_configured_price:",  # 파일의 대조 금액 점검이 따로 다룬다.
)
_NON_GAP_WARNINGS = frozenset({"incomplete_inputs_totals_cover_included_lines_only"})


def _day_status(data: Any) -> str:
    if data.calculation_status == "blocked":
        return "blocked"
    relevant = [
        warning
        for warning in data.accuracy_warnings
        if warning not in _NON_GAP_WARNINGS and not warning.startswith(_NON_GAP_WARNING_PREFIXES)
    ]
    return "partial" if data.missing_fields or relevant else "complete"


def _menu_figure(line: Any) -> MenuFigure:
    per_unit = line.variable_cost_krw
    return MenuFigure(
        menu_id=line.menu_id,
        name=line.name,
        units_sold=line.units_sold,
        sales_krw=line.sales_krw,
        direct_cost_krw=line.direct_ingredient_cost_krw,
        variable_cost_krw=None if per_unit is None else per_unit * line.units_sold,
        refs=tuple(line.sales_input_refs),
    )


class PostgresTaxHandoffSource:
    def __init__(self, conn_factory: ConnFactory, *, finance: PostgresFinanceService) -> None:
        self._connect = conn_factory
        self._finance = finance

    def load(
        self, actor: TaxHandoffActor, *, store_id: str, period_start: date, period_end: date
    ) -> HandoffInput:
        with self._connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            GucTenantScope(actor.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.load_from_cursor(
                    cur, actor, store_id=store_id, period_start=period_start, period_end=period_end
                )

    def load_from_cursor(
        self,
        cur: Any,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        period_start: date,
        period_end: date,
    ) -> HandoffInput:
        """준비본 저장소가 소유한 동일 snapshot에서 기존 계산을 재사용합니다."""
        identity = ProductIdentity(actor.tenant_id, actor.actor_id, actor.role, actor.store_id)  # type: ignore[arg-type]
        days: list[DayFigures] = []
        day = period_start
        while day <= period_end:
            days.append(self._day(cur, identity, store_id, day))
            day += timedelta(days=1)
        purchases = self._purchases(cur, identity, store_id, period_start, period_end)
        fixed = self._fixed_cost(cur, identity, store_id, period_end)
        return HandoffInput(
            store_id=store_id,
            period_start=period_start,
            period_end=period_end,
            days=tuple(days),
            purchases=purchases,
            fixed_cost=fixed,
        )

    def _day(self, cur: Any, identity: ProductIdentity, store_id: str, day: date) -> DayFigures:
        envelope = self._finance.margins_from_cursor(
            cur, identity, store_id=store_id, business_date=day
        )
        data = envelope.data
        # 금액 열 합계와 원가 없는 메뉴의 수량은 마진 읽기 모델에 없으므로, 같은 입력 함수로 읽는다.
        _, sales_rows = self._finance._read_inputs(cur, identity, store_id, day)
        units_by_menu, _, _, _, _ = self._finance._normalize_sales(sales_rows)
        usable = [
            row
            for row in sales_rows
            if not self._finance._is_pos_quality_blocked(row)
            and str(row.get("menu_id") or "").strip()
            and (row.get("units_sold") if row.get("units_sold") is not None else row.get("qty"))
            is not None
        ]
        with_amount = [row for row in usable if row.get("amount") is not None]
        observed = (
            None
            if not with_amount
            else int(sum((Decimal(str(row["amount"])) for row in with_amount), Decimal(0)))
        )
        return DayFigures(
            business_date=day,
            status=_day_status(data),  # type: ignore[arg-type]
            menus=tuple(_menu_figure(line) for line in data.lines),
            excluded_menus=tuple(
                ExcludedMenu(menu_id=menu_id, units_sold=units_by_menu.get(menu_id, 0))
                for menu_id in data.excluded_menu_ids
            ),
            observed_amount_krw=observed,
            amount_missing_row_count=len(usable) - len(with_amount),
            missing_fields=tuple(data.missing_fields),
            warnings=tuple(data.accuracy_warnings),
        )

    @staticmethod
    def _purchases(
        cur: Any, identity: ProductIdentity, store_id: str, start: date, end: date
    ) -> tuple[PurchaseFigure, ...]:
        cur.execute(
            "SELECT e.id::text AS id, e.arrived_at, e.event_type, e.received_lines, "
            "e.evidence_ref, v.supplier_id, v.item_lines "
            "FROM order_arrival_events e JOIN order_proposal_versions v "
            "ON v.tenant_id=e.tenant_id AND v.store_id=e.store_id "
            "AND v.proposal_id=e.proposal_id AND v.version=e.proposal_version "
            "WHERE e.tenant_id=%s AND e.store_id=%s "
            "AND timezone('Asia/Seoul', e.arrived_at)::date BETWEEN %s AND %s "
            "ORDER BY e.arrived_at, e.id",
            (identity.tenant_id, store_id, start, end),
        )
        figures: list[PurchaseFigure] = []
        for row in cur.fetchall():
            cost_by_sku = {
                str(line["sku"]): line.get("unit_cost_krw") for line in row["item_lines"]
            }
            arrived_on = row["arrived_at"].astimezone(KST).date()
            for line in row["received_lines"]:
                sku = str(line["sku"])
                cost = cost_by_sku.get(sku)
                figures.append(
                    PurchaseFigure(
                        arrived_on=arrived_on,
                        supplier_id=str(row["supplier_id"]),
                        sku=sku,
                        unit=str(line["unit"]),
                        quantity=int(line["quantity"]),
                        unit_cost_krw=None if cost is None else int(cost),
                        event_type=str(row["event_type"]),
                        evidence_ref=str(row["evidence_ref"]),
                    )
                )
        return tuple(figures)

    @staticmethod
    def _fixed_cost(
        cur: Any, identity: ProductIdentity, store_id: str, as_of: date
    ) -> FixedCostSetting | None:
        # 정렬은 마진 화면의 고정비 읽기(`_read_contribution_inputs`)와 같다.
        cur.execute(
            "SELECT monthly_fixed_cost_krw, operating_days_per_month, effective_from "
            "FROM store_fixed_costs WHERE tenant_id=%s AND store_id=%s AND effective_from<=%s "
            "ORDER BY effective_from DESC, created_at DESC, id DESC LIMIT 1",
            (identity.tenant_id, store_id, as_of),
        )
        row = cur.fetchone()
        if row is None:
            return None
        days = row["operating_days_per_month"]
        return FixedCostSetting(
            monthly_fixed_cost_krw=int(row["monthly_fixed_cost_krw"]),
            operating_days_per_month=None if days is None else int(days),
            effective_from=row["effective_from"],
        )
