"""매장 지표를 같은 기간 하나로 읽는 규칙 (P71 fixops 과제 2).

F044(`store_comparison`)는 한 번의 비교에 기간 하나만 쓴다. 브리핑 요약과 대시보드는
같은 `store_metrics` 에서 매장 지표를 읽으면서 매장·지표별 최신 행을 각자 골랐고, 그 결과
기간이 다른 값이 한 매장의 현재 값처럼 함께 나왔다. 이 모듈은 기간을 고르는 규칙과 그 기간의
행을 읽는 질의를 한 곳에 둔다.

기간 선택 규칙은 `PostgresInternalOperationsService.monitor_snapshot` 과 같다. 권한 범위 안에서
지표가 있는 가장 최근 기간 하나를 고르고, 그 기간에 측정된 행만 쓴다. 기간 표현식은
`internal_operations` 의 상수와 같아야 하며 test/integration/test_store_metric_period_parity_pg.py
가 두 문자열이 같은지 확인한다.

요약 화면은 지표 이름을 가리지 않는다. 비교 가능 여부(세 지표가 모두 있는 매장)는 지점
비교 응답이 판단하고, 여기서는 기간만 고정한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from src.domain.entities.store_comparison import ComparisonPeriod


def period_bounds_sql(alias: str = "") -> tuple[str, str]:
    """기간 시작·끝 SQL 표현식. 기간이 없는 행은 측정 시각의 서울 날짜 하루로 본다."""
    prefix = f"{alias}." if alias else ""
    day = f"({prefix}measured_at AT TIME ZONE 'Asia/Seoul')::date"
    return (
        f"COALESCE({prefix}period_start, {day})",
        f"COALESCE({prefix}period_end, {day})",
    )


def latest_metric_period(
    cur: Any, *, tenant_id: str, store_ids: Sequence[str]
) -> ComparisonPeriod | None:
    """권한 범위 안에서 지표가 있는 가장 최근 기간. 지표가 없으면 `None`."""
    start, end = period_bounds_sql()
    cur.execute(
        f"SELECT {start} AS period_start, {end} AS period_end FROM store_metrics "
        "WHERE tenant_id=%s AND store_id=ANY(%s::uuid[]) ORDER BY 2 DESC, 1 DESC LIMIT 1",
        (tenant_id, list(store_ids)),
    )
    latest = cur.fetchone()
    if latest is None:
        return None
    return ComparisonPeriod(latest["period_start"], latest["period_end"])


def read_period_metrics(
    cur: Any, *, tenant_id: str, store_ids: Sequence[str]
) -> tuple[ComparisonPeriod | None, list[dict[str, Any]]]:
    """가장 최근 기간 하나와, 그 기간에 측정된 매장·지표별 최신 행.

    행의 열은 `store_id`, `store_name`, `metric`, `value`, `measured_at` 이다. 같은 기간 안에
    같은 지표가 여러 번 측정됐으면 측정 시각이 가장 늦은 행 하나를 쓴다.
    """
    period = latest_metric_period(cur, tenant_id=tenant_id, store_ids=store_ids)
    if period is None:
        return None, []
    start, end = period_bounds_sql("metric")
    cur.execute(
        "SELECT DISTINCT ON (metric.store_id, metric.metric) "
        "metric.store_id::text AS store_id, store.name AS store_name, metric.metric, "
        "metric.value, metric.measured_at FROM store_metrics metric JOIN stores store "
        "ON store.tenant_id=metric.tenant_id AND store.id=metric.store_id "
        "WHERE metric.tenant_id=%s AND metric.store_id=ANY(%s::uuid[]) "
        f"AND {start}=%s AND {end}=%s "
        "ORDER BY metric.store_id, metric.metric, metric.measured_at DESC, metric.id DESC",
        (tenant_id, list(store_ids), period.start, period.end),
    )
    return period, [dict(row) for row in cur.fetchall()]
