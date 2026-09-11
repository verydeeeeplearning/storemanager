"""메뉴 변동비·매장 고정비 쓰기의 인가 경계 (PLAN_56 Phase 3 · 항목 3.3).

## 🥇 대조 호출을 **단언의 일부**로 쓴다

`status >= 400` 만 보는 인가 테스트는 **검증(422)에 막힌 것을 거부로 오독한다.** 이 레포는
그것을 이미 겪었다 — POS webhook 테스트가 비-UUID 를 보내 422 를 받고 초록이었고, 36건 중
가장 위험한 엔드포인트가 인가 계층에 **닿은 적이 없었다**(`[[4xx-without-reaching-authz]]`).

그래서 여기서는 매번 **같은 몸통**으로 두 번 부른다:

- 자기 매장으로 → **201** 이어야 한다. 이것이 *"페이로드가 인가까지 닿는다"* 의 증거다.
- 남의 매장·낮은 역할로 → 거부. 거부 코드는 `401·403·404` 로 **좁힌다** — 가드를 죽이면
  403 이 아니라 **500(FK 위반)** 이 나오므로, 넓게 잡으면 뚫린 것도 초록이 된다.

## 🔒 거부 ≠ 미기록

인가가 막았다고 **행이 안 생겼다는 뜻은 아니다.** 거부 뒤에 실제로 테이블을 되읽는다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration, pytest.mark.security]

_NOW = datetime(2026, 8, 25, 12, tzinfo=UTC)
_DAY = date(2026, 8, 25)
_OWNER = "vc-owner"
_STAFF = "vc-staff"
_FOREIGN = "vc-foreign"

#: 🔒 **거부는 이 셋 중 하나여야 한다.** `>= 400` 으로 넓히면 422(검증)·500(가드가 죽어
#:    FK 가 대신 막음)까지 "막혔다" 로 세어, 정확히 뚫린 경우가 초록이 된다.
_DENIED = {401, 403, 404}


@pytest.fixture
def client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
        "VALUES (%s,%s,'A','STORE_ACTIVE'),(%s,%s,'B','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant_id),
        )
    for tenant_id, actor_id, store_id, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_B, _FOREIGN, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "foreign": ProductIdentity(DB_TENANT_B, _FOREIGN, "store_manager", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            finance_service=PostgresFinanceService(
                app_conn_factory, clock=lambda: _NOW, stale_after=timedelta(hours=24)
            ),
        )
    )


def _variable_body(store_id: str, menu_id: str = "m1") -> dict[str, object]:
    return {
        "store_id": store_id,
        "menu_id": menu_id,
        "packaging_krw": 300,
        "supplies_krw": 120,
        "other_krw": 0,
        "effective_from": _DAY.isoformat(),
    }


def _fixed_body(store_id: str) -> dict[str, object]:
    return {
        "store_id": store_id,
        "monthly_fixed_cost_krw": 6_000_000,
        "operating_days_per_month": 25,
        "effective_from": _DAY.isoformat(),
    }


def _post(client: TestClient, path: str, token: str, body: dict[str, object]):
    return client.post(path, headers={"Authorization": f"Bearer {token}"}, json=body)


_PATHS = (
    ("/v1/finance/menu-variable-costs", _variable_body),
    ("/v1/finance/store-fixed-costs", _fixed_body),
)


@pytest.mark.parametrize(("path", "make_body"), _PATHS)
def test_the_owner_can_write_and_a_foreign_tenant_cannot(client, path, make_body) -> None:
    """🥇 **대조를 단언 안에 둔다** — 같은 몸통이 한쪽은 201, 다른 쪽은 거부여야 한다."""
    own = _post(client, path, "owner", make_body(DB_STORE_A))
    foreign = _post(client, path, "foreign", make_body(DB_STORE_A))

    assert own.status_code == 201, own.text
    assert foreign.status_code in _DENIED, foreign.text
    assert own.status_code != foreign.status_code


@pytest.mark.parametrize(("path", "make_body"), _PATHS)
def test_staff_cannot_write_finance_inputs(client, path, make_body) -> None:
    """🔒 직원은 원가를 적지 않는다 — 같은 몸통이 점주에게는 통한다는 것으로 대조한다."""
    denied = _post(client, path, "staff", make_body(DB_STORE_A))
    allowed = _post(client, path, "owner", make_body(DB_STORE_A))

    assert denied.status_code in _DENIED, denied.text
    assert allowed.status_code == 201, allowed.text


@pytest.mark.parametrize(("path", "make_body"), _PATHS)
def test_a_manager_cannot_write_into_another_store(client, path, make_body) -> None:
    """⚠️ 같은 테넌트라도 **자기 매장 밖**은 안 된다."""
    denied = _post(client, path, "owner", make_body(DB_STORE_B))
    assert denied.status_code in _DENIED, denied.text


def test_a_rejected_write_leaves_no_row(client, pg_admin) -> None:
    """🔒 **거부는 미기록과 다른 주장이다.** 실제로 되읽어 확인한다."""
    _post(client, "/v1/finance/menu-variable-costs", "foreign", _variable_body(DB_STORE_A, "spy"))
    _post(client, "/v1/finance/store-fixed-costs", "staff", _fixed_body(DB_STORE_A))

    # ⚠️ `pg_admin` 은 `dict_row` 다 — `fetchone()[0]` 은 KeyError 로 죽고,
    #    `tuple(row)` 는 **값이 아니라 열 이름**을 돌려준다(첫 판에 실제로 그러했다).
    variable_rows = pg_admin.execute(
        "SELECT count(*) AS n FROM menu_variable_costs WHERE menu_id='spy'"
    ).fetchone()["n"]
    fixed_rows = pg_admin.execute("SELECT count(*) AS n FROM store_fixed_costs").fetchone()["n"]
    assert (variable_rows, fixed_rows) == (0, 0)


def test_a_negative_amount_is_rejected_before_it_reaches_the_database(client) -> None:
    """⚠️ DB CHECK 에만 맡기면 실패가 **500** 으로 나가고 점주는 뭘 잘못 넣었는지 모른다."""
    body = _variable_body(DB_STORE_A)
    body["packaging_krw"] = -1
    response = _post(client, "/v1/finance/menu-variable-costs", "owner", body)
    assert response.status_code == 422, response.text


def test_the_write_lands_under_the_callers_tenant_not_the_bodys(client, pg_admin) -> None:
    """🔴 몸통은 `tenant_id` 를 받지 않는다 — 받으면 그것이 곧 테넌트 위조 경로다."""
    assert (
        _post(
            client, "/v1/finance/menu-variable-costs", "owner", _variable_body(DB_STORE_A)
        ).status_code
        == 201
    )

    rows = pg_admin.execute(
        "SELECT tenant_id::text AS tenant, store_id::text AS store FROM menu_variable_costs"
    ).fetchall()
    assert [(row["tenant"], row["store"]) for row in rows] == [(DB_TENANT_A, DB_STORE_A)]
