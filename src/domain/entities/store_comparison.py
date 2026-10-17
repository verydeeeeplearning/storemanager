"""같은 기간으로 고정한 지점 비교 규칙 (P71-F044).

매장 지표는 기간 단위로 모은다. 한 번의 비교는 하나의 기간만 쓰고, 그 기간에 세 지표가
모두 있는 매장만 비교 대상으로 삼는다. 자료가 없거나 일부만 있는 매장은 비교에서
빼되 응답에서는 숨기지 않고 '자료 없음' 또는 '일부 없음'으로 남긴다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal

from src.domain.entities.phase2_growth import StoreKpi, make_monitor_snapshot
from src.domain.errors import InvalidValue

#: 지표 이름이 곧 단위를 정한다. 매장마다 단위가 달라질 수 없다.
METRIC_UNITS: dict[str, str] = {
    "fulfillment_rate": "ratio",
    "sales_krw": "KRW",
    "claims": "count",
}
REQUIRED_METRICS: tuple[str, ...] = tuple(METRIC_UNITS)

DataState = Literal["ok", "partial", "no_data"]


@dataclass(frozen=True)
class ComparisonPeriod:
    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise InvalidValue("비교 기간의 끝이 시작보다 빠를 수 없다")


@dataclass(frozen=True)
class StoreComparisonCell:
    store_id: str
    comparable: bool
    data_state: DataState
    health_score: float | None
    fulfillment_rate: float | None
    sales_krw: int | None
    claims: int | None
    missing_metrics: tuple[str, ...]


@dataclass(frozen=True)
class StoreComparison:
    tenant_id: str
    period: ComparisonPeriod | None
    cells: tuple[StoreComparisonCell, ...]
    total_sales_krw: int | None

    @property
    def comparable_store_count(self) -> int:
        return sum(1 for cell in self.cells if cell.comparable)

    @property
    def excluded_store_count(self) -> int:
        return sum(1 for cell in self.cells if not cell.comparable)


def build_store_comparison(
    tenant_id: str,
    store_ids: Iterable[str],
    period: ComparisonPeriod | None,
    values: Mapping[str, Mapping[str, float]],
) -> StoreComparison:
    """요청 범위의 모든 매장에 셀을 만들고, 비교 가능한 매장만 합계에 넣는다.

    `values`는 매장별로 그 기간에 측정된 지표 값이다. 요청 범위 밖의 매장 값은 무시한다.
    """
    scoped = sorted(set(store_ids))
    comparable_kpis = tuple(
        StoreKpi(
            tenant_id,
            store_id,
            float(values[store_id]["fulfillment_rate"]),
            int(values[store_id]["sales_krw"]),
            int(values[store_id]["claims"]),
        )
        for store_id in scoped
        if all(metric in values.get(store_id, {}) for metric in REQUIRED_METRICS)
    )
    heatmap = {
        cell.store_id: cell for cell in make_monitor_snapshot(tenant_id, comparable_kpis).cells
    }
    cells: list[StoreComparisonCell] = []
    for store_id in scoped:
        measured = values.get(store_id, {})
        missing = tuple(metric for metric in REQUIRED_METRICS if metric not in measured)
        if not missing:
            health = heatmap[store_id]
            cells.append(
                StoreComparisonCell(
                    store_id,
                    True,
                    "ok",
                    health.health_score,
                    health.fulfillment_rate,
                    health.sales_krw,
                    health.claims,
                    (),
                )
            )
            continue
        cells.append(
            StoreComparisonCell(
                store_id,
                False,
                "no_data" if len(missing) == len(REQUIRED_METRICS) else "partial",
                None,
                float(measured["fulfillment_rate"]) if "fulfillment_rate" in measured else None,
                int(measured["sales_krw"]) if "sales_krw" in measured else None,
                int(measured["claims"]) if "claims" in measured else None,
                missing,
            )
        )
    total = sum(kpi.sales_krw for kpi in comparable_kpis) if comparable_kpis else None
    return StoreComparison(tenant_id, period, tuple(cells), total)
