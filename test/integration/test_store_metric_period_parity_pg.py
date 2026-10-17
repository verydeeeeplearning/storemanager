"""브리핑·대시보드·지점 비교가 같은 지표 행에서 같은 기간의 값을 보여 준다 (P71 fixops 과제 2).

`GET /v1/ops/monitor`(F044)는 지표가 있는 가장 최근 기간 하나를 고르고 그 기간 값만 쓴다.
브리핑 요약(`/v1/manager/briefings/today`)과 대시보드(`/v1/dashboard/overview`)는 매장·지표별
최신 행을 각자 골랐다. 그래서 매장 하나가 7월 14일에는 매출만 보고했으면, 지점 비교는
'7월 14일 매출만'을 보이는데 브리핑과 대시보드는 7월 13일의 이행률과 클레임을 7월 14일
매출 옆에 함께 보였다. 서로 다른 기간의 값이 한 매장의 현재 값처럼 읽혔다.

세 응답을 같은 데이터에 대해 대조한다. 한 응답만 보면 다른 응답과의 어긋남이 가려진다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.dashboard import PostgresDashboardService
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-6666-6666-6666-666666666666"
_HQ = "parity-hq"
_KST = ZoneInfo("Asia/Seoul")


def _at(day: int) -> datetime:
    return datetime(2026, 7, day, 21, 0, tzinfo=_KST)


@pytest.fixture
def client(pg_admin: Any, app_conn_factory: Any) -> TestClient:
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1'),(%s,%s,'A2')",
        (DB_STORE_A, DB_TENANT_A, _STORE_A2, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,NULL,'hq_admin','active')",
        (str(uuid4()), DB_TENANT_A, _HQ),
    )
    hq = ProductIdentity(DB_TENANT_A, _HQ, "hq_admin")
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: hq,
            manager_service=PostgresManagerService(app_conn_factory),
            dashboard_service=PostgresDashboardService(app_conn_factory),
            internal_operations_service=PostgresInternalOperationsService(app_conn_factory),
        )
    )


def _metric(pg_admin: Any, store_id: str, metric: str, value: float, day: int) -> None:
    pg_admin.execute(
        "INSERT INTO store_metrics(id,tenant_id,store_id,metric,value,measured_at,source_ref) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (str(uuid4()), DB_TENANT_A, store_id, metric, value, _at(day), f"seed/{metric}/{day}"),
    )


def _seed_split_periods(pg_admin: Any) -> None:
    """A1은 13일에 세 지표를 모두 보고하고 14일에는 매출만 보고한다. A2는 13일까지만 있다."""
    for metric, value in (("fulfillment_rate", 0.9), ("sales_krw", 100_000), ("claims", 1)):
        _metric(pg_admin, DB_STORE_A, metric, value, 13)
    _metric(pg_admin, DB_STORE_A, "sales_krw", 300_000, 14)
    for metric, value in (("fulfillment_rate", 0.8), ("sales_krw", 200_000), ("claims", 2)):
        _metric(pg_admin, _STORE_A2, metric, value, 13)


def _get(client: TestClient, path: str, **params: str) -> dict[str, Any]:
    response = client.get(path, headers={"Authorization": "Bearer hq"}, params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _monitor_values(client: TestClient) -> dict[str, dict[str, float]]:
    """지점 비교(F044)가 매장별로 보여 주는 지표 값. 없는 값은 싣지 않는다."""
    snapshot = _get(client, "/v1/ops/monitor")["snapshot"]
    out: dict[str, dict[str, float]] = {}
    for cell in snapshot["cells"]:
        shown = {
            metric: cell[metric]
            for metric in ("fulfillment_rate", "sales_krw", "claims")
            if cell[metric] is not None
        }
        if shown:
            out[cell["store_id"]] = shown
    return out


def _briefing_values(client: TestClient) -> dict[str, dict[str, float]]:
    body = _get(client, "/v1/manager/briefings/today")
    return {
        item["store_id"]: dict(item["metrics"])
        for item in body["normal_summary"]["stores"]
        if item["metrics"]
    }


def _dashboard_values(client: TestClient) -> dict[str, dict[str, float]]:
    overview = _get(client, "/v1/dashboard/overview")["overview"]
    return {
        item["store_id"]: dict(item["metrics"])
        for item in overview["latest_store_metrics"]
        if item["metrics"]
    }


def test_the_comparison_baseline_is_one_period(client: TestClient, pg_admin: Any) -> None:
    """전제. 지점 비교는 14일 하나만 쓰므로 A1은 매출뿐이고 A2는 값이 없다."""
    _seed_split_periods(pg_admin)

    assert _monitor_values(client) == {DB_STORE_A: {"sales_krw": 300_000.0}}


def test_the_briefing_summary_shows_only_values_of_the_comparison_period(
    client: TestClient, pg_admin: Any
) -> None:
    _seed_split_periods(pg_admin)

    assert _briefing_values(client) == _monitor_values(client), (
        "브리핑이 지표별 최신 행을 따로 골라 13일 값과 14일 값을 한 매장에 섞었다"
    )


def test_the_dashboard_overview_shows_only_values_of_the_comparison_period(
    client: TestClient, pg_admin: Any
) -> None:
    _seed_split_periods(pg_admin)

    assert _dashboard_values(client) == _monitor_values(client), (
        "대시보드가 지표별 최신 행을 따로 골라 13일 값과 14일 값을 한 매장에 섞었다"
    )


def test_when_every_store_reported_the_same_period_all_three_agree(
    client: TestClient, pg_admin: Any
) -> None:
    """대조. 기간이 갈리지 않는 자료에서는 세 응답이 같은 값을 보인다(회귀 방지)."""
    for store_id, scale in ((DB_STORE_A, 1), (_STORE_A2, 2)):
        for metric, value in (
            ("fulfillment_rate", 0.5 * scale / 2),
            ("sales_krw", 100_000 * scale),
            ("claims", scale),
        ):
            _metric(pg_admin, store_id, metric, value, 14)

    expected = {
        DB_STORE_A: {"fulfillment_rate": 0.25, "sales_krw": 100_000.0, "claims": 1.0},
        _STORE_A2: {"fulfillment_rate": 0.5, "sales_krw": 200_000.0, "claims": 2.0},
    }
    assert _monitor_values(client) == expected
    assert _briefing_values(client) == expected
    assert _dashboard_values(client) == expected


def test_the_period_expression_matches_the_one_f044_uses() -> None:
    """기간 표현식이 두 곳에서 따로 자라지 않게 한다. 한쪽만 바뀌면 같은 행이 다른 기간이 된다."""
    from src.infrastructure.api import internal_operations
    from src.infrastructure.api.store_metric_period import period_bounds_sql

    assert period_bounds_sql() == (
        internal_operations._METRIC_PERIOD_START,
        internal_operations._METRIC_PERIOD_END,
    )


def test_the_dashboard_names_the_period_its_metrics_belong_to(
    client: TestClient, pg_admin: Any
) -> None:
    _seed_split_periods(pg_admin)

    overview = _get(client, "/v1/dashboard/overview")["overview"]

    assert overview["latest_store_metrics_period"] == {"start": "2026-07-14", "end": "2026-07-14"}
