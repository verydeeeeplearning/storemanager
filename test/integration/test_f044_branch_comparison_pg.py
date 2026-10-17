"""Real-PG P71-F044: 기간을 고정한 지점 비교와 '자료 없음' 표시.

`GET /v1/ops/monitor`가 지표별 최신 값을 따로 골라 서로 다른 기간을 섞고, 자료가 없는
매장을 조용히 빼던 문제를 실제 `store_metrics` 행으로 확인한다. 같은 기간만 비교하고,
기간 안에 자료가 없거나 일부만 있는 매장은 숨기지 않고 '자료 없음'으로 응답에 남긴다.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-4444-4444-4444-444444444444"
_STORE_A3 = "aaaaaaaa-5555-5555-5555-555555555555"
_HQ = "f044-hq"
_MANAGER = "f044-manager"
_HQ_B = "f044-hq-b"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES "
        "(%s,%s,'A1'),(%s,%s,'A2'),(%s,%s,'A3'),(%s,%s,'B1')",
        (
            DB_STORE_A,
            DB_TENANT_A,
            _STORE_A2,
            DB_TENANT_A,
            _STORE_A3,
            DB_TENANT_A,
            DB_STORE_B,
            DB_TENANT_B,
        ),
    )
    for tenant_id, user_id, store_id, role in (
        (DB_TENANT_A, _HQ, None, "hq_admin"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_B, _HQ_B, None, "hq_admin"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )


@pytest.fixture
def client(_seed, app_conn_factory) -> TestClient:
    identities = {
        "hq": ProductIdentity(DB_TENANT_A, _HQ, "hq_admin"),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "hq-b": ProductIdentity(DB_TENANT_B, _HQ_B, "hq_admin"),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            internal_operations_service=PostgresInternalOperationsService(app_conn_factory),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _post_metrics(
    client: TestClient,
    store_id: str,
    *,
    sales: int,
    measured_at: str,
    source: str,
    token: str = "hq",
    rate: float = 0.9,
    claims: int = 1,
    period: tuple[str, str] | None = None,
):
    body: dict[str, object] = {
        "storeId": store_id,
        "fulfillmentRate": rate,
        "salesKrw": sales,
        "claims": claims,
        "measuredAt": measured_at,
        "sourceRef": source,
    }
    if period is not None:
        body["periodStart"], body["periodEnd"] = period
    return client.post("/v1/ops/store-metrics", headers=_auth(token), json=body)


def _monitor(client: TestClient, *, token: str = "hq", **params: str):
    response = client.get("/v1/ops/monitor", headers=_auth(token), params=params)
    assert response.status_code == 200, response.text
    return response.json()["snapshot"]


def _cells(snapshot: dict) -> dict[str, dict]:
    return {cell["store_id"]: cell for cell in snapshot["cells"]}


def test_default_comparison_uses_one_period_and_marks_stores_without_it(client) -> None:
    # A1은 07-13과 07-14에 모두 자료가 있고, A2는 07-13까지만 있다. A3은 자료가 없다.
    assert (
        _post_metrics(
            client,
            DB_STORE_A,
            sales=100_000,
            measured_at="2026-07-13T21:00:00+09:00",
            source="a1/13",
        ).status_code
        == 201
    )
    assert (
        _post_metrics(
            client,
            DB_STORE_A,
            sales=300_000,
            measured_at="2026-07-14T21:00:00+09:00",
            source="a1/14",
        ).status_code
        == 201
    )
    assert (
        _post_metrics(
            client,
            _STORE_A2,
            sales=200_000,
            measured_at="2026-07-13T21:00:00+09:00",
            source="a2/13",
        ).status_code
        == 201
    )

    snapshot = _monitor(client)

    # 가장 최근 기간(07-14)으로 모든 매장을 같은 기준에서 비교한다.
    assert snapshot["period"] == {"start": "2026-07-14", "end": "2026-07-14"}
    cells = _cells(snapshot)
    assert set(cells) == {DB_STORE_A, _STORE_A2, _STORE_A3}
    assert cells[DB_STORE_A]["comparable"] is True
    assert cells[DB_STORE_A]["sales_krw"] == 300_000
    # 07-13 값을 07-14 합계에 섞지 않는다. 자료가 없는 매장은 사라지지 않고 표시된다.
    assert cells[_STORE_A2]["comparable"] is False
    assert cells[_STORE_A2]["data_state"] == "no_data"
    assert cells[_STORE_A2]["sales_krw"] is None
    assert cells[_STORE_A3]["data_state"] == "no_data"
    assert snapshot["total_sales_krw"] == 300_000
    assert snapshot["comparable_store_count"] == 1
    assert snapshot["excluded_store_count"] == 2


def test_explicit_period_compares_that_period_even_when_a_newer_one_exists(client) -> None:
    for store, sales, day in (
        (DB_STORE_A, 100_000, "13"),
        (DB_STORE_A, 300_000, "14"),
        (_STORE_A2, 200_000, "13"),
    ):
        assert (
            _post_metrics(
                client,
                store,
                sales=sales,
                measured_at=f"2026-07-{day}T21:00:00+09:00",
                source=f"{store[:4]}/{day}",
            ).status_code
            == 201
        )

    snapshot = _monitor(client, periodStart="2026-07-13", periodEnd="2026-07-13")

    cells = _cells(snapshot)
    assert snapshot["period"] == {"start": "2026-07-13", "end": "2026-07-13"}
    assert cells[DB_STORE_A]["sales_krw"] == 100_000
    assert cells[_STORE_A2]["sales_krw"] == 200_000
    assert cells[_STORE_A3]["comparable"] is False
    assert snapshot["total_sales_krw"] == 300_000


def test_a_weekly_period_is_never_compared_with_a_daily_one(client) -> None:
    assert (
        _post_metrics(
            client,
            DB_STORE_A,
            sales=900_000,
            measured_at="2026-07-14T09:00:00+09:00",
            source="a1/week",
            period=("2026-07-08", "2026-07-14"),
        ).status_code
        == 201
    )
    assert (
        _post_metrics(
            client,
            _STORE_A2,
            sales=200_000,
            measured_at="2026-07-14T09:00:00+09:00",
            source="a2/day",
        ).status_code
        == 201
    )

    weekly = _monitor(client, periodStart="2026-07-08", periodEnd="2026-07-14")

    cells = _cells(weekly)
    assert cells[DB_STORE_A]["comparable"] is True
    assert cells[_STORE_A2]["comparable"] is False
    assert weekly["total_sales_krw"] == 900_000
    daily = _monitor(client, periodStart="2026-07-14", periodEnd="2026-07-14")
    assert _cells(daily)[DB_STORE_A]["comparable"] is False
    assert daily["total_sales_krw"] == 200_000


def test_a_store_with_only_some_metrics_is_listed_with_what_is_missing(client, pg_admin) -> None:
    assert (
        _post_metrics(
            client,
            DB_STORE_A,
            sales=300_000,
            measured_at="2026-07-14T21:00:00+09:00",
            source="a1/14",
        ).status_code
        == 201
    )
    pg_admin.execute(
        "INSERT INTO store_metrics(id,tenant_id,store_id,metric,value,measured_at,source_ref,"
        "period_start,period_end) VALUES (%s,%s,%s,'sales_krw',777000,"
        "'2026-07-14T20:00:00+09:00','a2/partial','2026-07-14','2026-07-14')",
        (str(uuid4()), DB_TENANT_A, _STORE_A2),
    )

    snapshot = _monitor(client)

    partial = _cells(snapshot)[_STORE_A2]
    assert partial["comparable"] is False
    assert partial["data_state"] == "partial"
    assert partial["missing_metrics"] == ["fulfillment_rate", "claims"]
    assert partial["sales_krw"] == 777_000
    assert partial["health_score"] is None
    assert snapshot["total_sales_krw"] == 300_000


def test_the_latest_measurement_inside_a_period_wins(client) -> None:
    assert (
        _post_metrics(
            client, DB_STORE_A, sales=100_000, measured_at="2026-07-14T09:00:00+09:00", source="am"
        ).status_code
        == 201
    )
    assert (
        _post_metrics(
            client, DB_STORE_A, sales=250_000, measured_at="2026-07-14T21:00:00+09:00", source="pm"
        ).status_code
        == 201
    )

    snapshot = _monitor(client, periodStart="2026-07-14", periodEnd="2026-07-14")

    assert _cells(snapshot)[DB_STORE_A]["sales_krw"] == 250_000


def test_nothing_recorded_yet_has_no_period_and_no_total(client) -> None:
    snapshot = _monitor(client)

    assert snapshot["period"] is None
    assert snapshot["total_sales_krw"] is None
    assert snapshot["comparable_store_count"] == 0
    assert snapshot["excluded_store_count"] == 3
    assert {cell["data_state"] for cell in snapshot["cells"]} == {"no_data"}


def test_comparison_stays_inside_the_callers_stores_and_tenant(client) -> None:
    assert (
        _post_metrics(
            client, DB_STORE_A, sales=100_000, measured_at="2026-07-14T21:00:00+09:00", source="a1"
        ).status_code
        == 201
    )
    assert (
        _post_metrics(
            client, _STORE_A2, sales=200_000, measured_at="2026-07-14T21:00:00+09:00", source="a2"
        ).status_code
        == 201
    )
    assert (
        _post_metrics(
            client,
            DB_STORE_B,
            sales=9_000_000,
            measured_at="2026-07-14T21:00:00+09:00",
            source="b1",
            token="hq-b",
        ).status_code
        == 201
    )

    manager = _monitor(client, token="manager")
    hq = _monitor(client)

    assert set(_cells(manager)) == {DB_STORE_A}
    assert manager["total_sales_krw"] == 100_000
    assert set(_cells(hq)) == {DB_STORE_A, _STORE_A2, _STORE_A3}
    assert hq["total_sales_krw"] == 300_000
    denied = client.get("/v1/ops/monitor", headers=_auth("manager"), params={"storeId": _STORE_A2})
    assert denied.status_code == 403


def test_period_arguments_are_validated(client) -> None:
    only_start = client.get(
        "/v1/ops/monitor", headers=_auth("hq"), params={"periodStart": "2026-07-14"}
    )
    reversed_period = client.get(
        "/v1/ops/monitor",
        headers=_auth("hq"),
        params={"periodStart": "2026-07-14", "periodEnd": "2026-07-13"},
    )
    metric_only_start = client.post(
        "/v1/ops/store-metrics",
        headers=_auth("hq"),
        json={
            "storeId": DB_STORE_A,
            "fulfillmentRate": 0.9,
            "salesKrw": 1,
            "claims": 0,
            "measuredAt": "2026-07-14T09:00:00+09:00",
            "sourceRef": "bad/1",
            "periodStart": "2026-07-14",
        },
    )
    metric_reversed = _post_metrics(
        client,
        DB_STORE_A,
        sales=1,
        measured_at="2026-07-14T09:00:00+09:00",
        source="bad/2",
        period=("2026-07-14", "2026-07-13"),
    )

    assert only_start.status_code == 422
    assert reversed_period.status_code == 422
    assert metric_only_start.status_code == 422
    assert metric_reversed.status_code == 422


def test_metric_rows_store_the_period_and_default_to_the_seoul_day(client, pg_admin) -> None:
    assert (
        _post_metrics(
            client,
            DB_STORE_A,
            sales=1,
            measured_at="2026-07-14T23:30:00+00:00",  # KST 07-15 08:30
            source="default-day",
        ).status_code
        == 201
    )
    assert (
        _post_metrics(
            client,
            _STORE_A2,
            sales=1,
            measured_at="2026-07-14T09:00:00+09:00",
            source="explicit-week",
            period=("2026-07-08", "2026-07-14"),
        ).status_code
        == 201
    )

    rows = pg_admin.execute(
        "SELECT store_id::text AS store_id, period_start::text AS s, period_end::text AS e "
        "FROM store_metrics GROUP BY store_id, period_start, period_end ORDER BY store_id"
    ).fetchall()

    assert {(row["store_id"], row["s"], row["e"]) for row in rows} == {
        (DB_STORE_A, "2026-07-15", "2026-07-15"),
        (_STORE_A2, "2026-07-08", "2026-07-14"),
    }


def test_database_refuses_a_half_open_or_reversed_period(client, pg_admin) -> None:
    for start, end in (("2026-07-14", None), (None, "2026-07-14"), ("2026-07-14", "2026-07-13")):
        with pytest.raises(Exception, match="store_metrics_period_valid"):
            pg_admin.execute(
                "INSERT INTO store_metrics(id,tenant_id,store_id,metric,value,measured_at,"
                "source_ref,period_start,period_end) VALUES (%s,%s,%s,'claims',0,now(),%s,%s,%s)",
                (str(uuid4()), DB_TENANT_A, DB_STORE_A, f"check/{start}/{end}", start, end),
            )


def test_rows_without_a_period_still_compare_by_their_seoul_day(client, pg_admin) -> None:
    # 이 기능 이전에 쌓였거나 기간 없이 직접 넣은 행도 측정 시각의 서울 날짜로 비교된다.
    for metric, value in (("fulfillment_rate", 0.9), ("sales_krw", 400000), ("claims", 0)):
        pg_admin.execute(
            "INSERT INTO store_metrics(id,tenant_id,store_id,metric,value,measured_at,"
            "source_ref) VALUES (%s,%s,%s,%s,%s,'2026-07-14T21:00:00+09:00','legacy/a1')",
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, metric, value),
        )

    snapshot = _monitor(client, periodStart="2026-07-14", periodEnd="2026-07-14")

    assert _cells(snapshot)[DB_STORE_A]["comparable"] is True
    assert snapshot["total_sales_krw"] == 400_000
