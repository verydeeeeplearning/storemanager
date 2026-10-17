"""P71-F042 입지 브리프·시나리오 응답의 자료 기준일과 출처 (실제 PG).

기준일은 점주가 입력한 자료 행(observedOn)에서만 계산한다. 요청 시각이나 서버의 현재
시각으로 채우지 않으며, 기준일이 없는 자료는 비워 둔 채 '기준일 없음'으로 구분한다.
서버 시계는 2026-10-10 12:00 KST로 고정해 경과 일수와 오래됨 판정을 결정적으로 확인한다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.growth import PostgresGrowthService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_MANAGER = "freshness-manager"
_AUDITOR = "freshness-auditor"
_ADDRESS = "서울시 성동구 성수동"
_NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)


@pytest.fixture
def client(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1')", (DB_STORE_A, DB_TENANT_A)
    )
    for user_id, role in ((_MANAGER, "store_manager"), (_AUDITOR, "auditor")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, user_id, DB_STORE_A, role),
        )
    identities = {
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            growth_service=PostgresGrowthService(app_conn_factory, clock=lambda: _NOW),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _fact(source: str, observed_on: str | None, footfall: int = 400) -> dict[str, object]:
    fact: dict[str, object] = {
        "address": _ADDRESS,
        "competitorCount": 8,
        "footfallPerDay": footfall,
        "households": 1200,
        "avgRentKrw": 3_000_000,
        "source": source,
    }
    if observed_on is not None:
        fact["observedOn"] = observed_on
    return fact


def _post_brief(client, facts):
    return client.post(
        "/v1/growth/location-briefs",
        headers=_auth("manager"),
        json={"storeId": DB_STORE_A, "facts": facts},
    )


_SCENARIO = {
    "conversionRate": 0.1,
    "averageTicketKrw": 10_000,
    "openDays": 30,
    "variableCostRate": 0.4,
}


def _post_scenario(client, location_id):
    return client.post(
        f"/v1/growth/location-briefs/{location_id}/scenarios",
        headers=_auth("manager"),
        json=_SCENARIO,
    )


def test_brief_response_carries_oldest_source_date_and_per_source_dates(client):
    response = _post_brief(
        client,
        [_fact("supplied:semas", "2026-03-01"), _fact("supplied:molit", "2025-12-31")],
    )

    assert response.status_code == 201
    item = response.json()["item"]
    assert item["payload"]["data_as_of"] == "2025-12-31"
    assert item["payload"]["sources"] == [
        {"source": "supplied:semas", "observed_on": "2026-03-01"},
        {"source": "supplied:molit", "observed_on": "2025-12-31"},
    ]
    assert item["freshness"] == {
        "data_as_of": "2025-12-31",
        "age_days": 283,
        "stale": False,
        "date_coverage": "all",
    }

    listed = client.get(
        "/v1/growth/location-briefs", headers=_auth("auditor"), params={"storeId": DB_STORE_A}
    ).json()["items"][0]
    assert listed["freshness"] == item["freshness"]


def test_brief_without_observed_date_keeps_it_empty_instead_of_using_today(client):
    response = _post_brief(client, [_fact("supplied:semas", None)])

    assert response.status_code == 201
    item = response.json()["item"]
    assert item["payload"]["data_as_of"] is None
    assert item["payload"]["sources"] == [{"source": "supplied:semas", "observed_on": None}]
    assert item["freshness"] == {
        "data_as_of": None,
        "age_days": None,
        "stale": None,
        "date_coverage": "none",
    }


def test_stale_source_is_flagged_on_brief_and_scenario_keeps_the_original_date(client):
    brief = _post_brief(client, [_fact("supplied:semas", "2024-01-15")])
    assert brief.status_code == 201
    assert brief.json()["item"]["freshness"]["stale"] is True

    scenario = _post_scenario(client, brief.json()["item"]["id"])

    assert scenario.status_code == 201
    item = scenario.json()["item"]
    # 시나리오를 만든 시각이 아니라 원천 자료의 기준일이 그대로 실린다.
    assert item["payload"]["data_as_of"] == "2024-01-15"
    assert item["payload"]["sources"] == [{"source": "supplied:semas", "observed_on": "2024-01-15"}]
    assert item["payload"]["estimate_basis"] == "assumption_estimate"
    assert item["freshness"]["stale"] is True
    assert item["freshness"]["age_days"] == 999

    listed = client.get(
        "/v1/growth/location-scenarios", headers=_auth("auditor"), params={"storeId": DB_STORE_A}
    ).json()["items"][0]
    assert listed["freshness"] == item["freshness"]


def test_future_observed_date_is_rejected(client):
    response = _post_brief(client, [_fact("supplied:semas", "2026-10-12")])

    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_growth_input"


def test_scenario_from_a_brief_stored_before_dates_existed_reports_no_date(client, pg_admin):
    location_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO locations(id, tenant_id, store_id, address, brief, source_ref, payload) "
        "VALUES (%s,%s,%s,%s,'legacy','supplied_facts',%s)",
        (
            location_id,
            DB_TENANT_A,
            DB_STORE_A,
            _ADDRESS,
            Jsonb(
                {
                    "competitor_count": 8,
                    "footfall_per_day": 600,
                    "households": 2000,
                    "avg_rent_krw": 3_000_000,
                    "source_count": 2,
                    "limitation": "유동인구·전환율은 추정치이며 현장 검증이 필요합니다.",
                    "source_mode": "supplied_facts",
                }
            ),
        ),
    )

    scenario = _post_scenario(client, location_id)

    assert scenario.status_code == 201
    item = scenario.json()["item"]
    assert item["payload"]["data_as_of"] is None
    assert item["payload"]["sources"] == []
    assert item["freshness"]["date_coverage"] == "none"
    assert item["freshness"]["stale"] is None
