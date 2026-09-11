"""점주가 **직접 입력한** 매출·원가로 마진이 계산되는지 (PLAN_54 C2 Phase 3).

🔴 **화면이 없는 경로를 권하고 있었다** (2026-08-21 실측). 마진 화면의 빈 상태가
   *"POS 연동 또는 직접 입력"* 이라 말하는데, **직접 입력하는 경로가 제품에 없었다.**
   실측: production 코드에서 `sales` 에 INSERT 하는 곳은 POS 웹훅 하나뿐이고
   (`pos_webhooks.py:285`), `menu_costs` 에 INSERT 하는 production 코드는 **0곳**이다 —
   시드 스크립트만 쓴다.

   그래서 POS 를 붙이지 않은 매장은 이 화면이 **영원히** "아직 마진을 계산할 수
   없습니다" 였다. 빈 상태가 권하는 길이 막혀 있으면 그건 안내가 아니라 막다른 길이다.

🔒 **수기 입력이 POS 인 척하면 안 된다.** `input_quality_score` 는 `sales_from_pos` 일
   때 점수를 높게 준다. 수기 행에 `source='pos'` 를 넣으면 자료 충실도가 부풀고,
   그 숫자는 화면이 *"이 숫자 얼마나 믿을 수 있나"* 에 답하는 근거다.

🔒 **마이그레이션이 필요 없다.** `sales.idempotency_key` 와 유니크 인덱스는 이미
   있고(`0021`), `menu_costs` 는 `effective_from`/`created_at` 으로 최신 것이 이기는
   이력 테이블이다(`0053`) — 원가 수정은 덮어쓰기가 아니라 **새 이력**이 맞다.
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

pytestmark = pytest.mark.integration

_DAY = date(2026, 7, 14)
_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_OWNER = "entry-owner"
_STAFF = "entry-staff"
_OTHER = "entry-other"


def _advancing_clock():
    """부를 때마다 1초씩 흐르는 시계.

    🔒 `_NOW` 근처에 머문다 — 신선도(24h) 판정을 흔들지 않으면서 이력 순서만 가른다.
    """
    ticks = iter(range(10_000))

    def _now() -> datetime:
        return _NOW + timedelta(seconds=next(ticks))

    return _now


@pytest.fixture
def entry_client(pg_admin, app_conn_factory):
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
        (DB_TENANT_B, _OTHER, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )

    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "other": ProductIdentity(DB_TENANT_B, _OTHER, "store_manager", DB_STORE_B),
    }
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            # ⚠️ **시계가 흘러야 한다.** 고정 시계로 두면 두 원가 이력의 `created_at`
            #    이 같아지고, 그때 "최신" 을 정하는 것은 `id DESC` — 즉 **랜덤 UUID** 다.
            #    프로덕션에서는 마이크로초 해상도라 실제로 갈리지만, 고정 시계 테스트는
            #    그 사실을 가린 채 동전 던지기를 한다(첫 판이 실제로 그렇게 실패했다).
            finance_service=PostgresFinanceService(
                app_conn_factory, clock=_advancing_clock(), stale_after=timedelta(hours=24)
            ),
        )
    )
    return client, pg_admin


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _post_cost(client: TestClient, token: str, **overrides):
    body = {
        "store_id": DB_STORE_A,
        "menu_id": "m1",
        "name": "아메리카노",
        "unit_cost_krw": 1200,
        "sell_price_krw": 4500,
        "effective_from": _DAY.isoformat(),
    }
    body.update(overrides)
    return client.post("/v1/finance/menu-costs", headers=_headers(token), json=body)


def _post_sale(client: TestClient, token: str, **overrides):
    body = {
        "store_id": DB_STORE_A,
        "business_date": _DAY.isoformat(),
        "menu_id": "m1",
        "units_sold": 10,
        "idempotency_key": "manual-sale-0001",
    }
    body.update(overrides)
    return client.post("/v1/finance/sales-entries", headers=_headers(token), json=body)


def _margins(client: TestClient, token: str, store_id: str = DB_STORE_A):
    return client.get(
        "/v1/finance/margins",
        headers=_headers(token),
        params={"store_id": store_id, "date": _DAY.isoformat()},
    )


def test_manual_entry_turns_a_blocked_screen_into_a_calculated_one(entry_client):
    """🔴 **이 Phase 의 요점.** 빈 상태가 권하는 길이 실제로 끝까지 간다."""
    client, _ = entry_client

    before = _margins(client, "owner").json()["data"]
    assert before["calculation_status"] == "blocked"
    assert before["missing_fields"] == ["sales"]

    assert _post_cost(client, "owner").status_code == 201
    assert _post_sale(client, "owner").status_code == 201

    after = _margins(client, "owner").json()["data"]
    assert after["calculation_status"] == "complete"
    assert after["total_sales_krw"] == 45000
    assert after["total_direct_ingredient_cost_krw"] == 12000
    assert after["total_direct_cost_margin_krw"] == 33000
    assert [line["name"] for line in after["lines"]] == ["아메리카노"]


def test_manual_rows_do_not_pretend_to_be_pos_data(entry_client):
    """🔒 수기 입력이 POS 인 척하면 **자료 충실도가 부풀고**, 그 숫자는 화면이
    *"이 숫자 얼마나 믿을 수 있나"* 에 답하는 근거다."""
    client, admin = entry_client

    _post_cost(client, "owner")
    _post_sale(client, "owner")

    rows = admin.execute("SELECT source FROM sales WHERE tenant_id=%s", (DB_TENANT_A,)).fetchall()
    assert [row["source"] for row in rows] == ["user_input"]

    envelope = _margins(client, "owner").json()
    assert envelope["data_source_mode"] == "USER_INPUT"
    # POS 였다면 1.0 에 가깝다. 수기임을 반영해 더 낮아야 한다.
    assert envelope["data"]["input_quality_score"] < 1.0


def test_the_same_idempotency_key_does_not_double_the_sales(entry_client):
    """🔒 두 번 눌러 매출이 두 배가 되면 그 화면의 숫자는 전부 못 믿는 값이 된다."""
    client, admin = entry_client
    _post_cost(client, "owner")

    first = _post_sale(client, "owner")
    second = _post_sale(client, "owner")

    assert first.status_code == 201
    assert second.status_code == 200, "재제출은 새로 만들지 않고 기존 것을 돌려준다"
    assert first.json()["id"] == second.json()["id"]

    counted = admin.execute(
        "SELECT count(*) AS n FROM sales WHERE tenant_id=%s", (DB_TENANT_A,)
    ).fetchone()
    assert counted["n"] == 1


def test_rebinding_an_idempotency_key_to_different_facts_is_a_conflict(entry_client):
    """🔒 같은 키로 **다른 사실**을 보내는 것은 재시도가 아니라 사고다. 조용히 덮으면
    앞의 입력이 흔적 없이 사라진다."""
    client, _ = entry_client

    assert _post_sale(client, "owner").status_code == 201
    assert _post_sale(client, "owner", units_sold=99).status_code == 409


def test_updating_a_cost_adds_history_instead_of_overwriting(entry_client):
    """🔒 원가 수정은 덮어쓰기가 아니라 **새 이력**이다 — 어제 계산이 왜 그랬는지
    되짚을 수 없으면 마진표는 근거 없는 숫자가 된다."""
    client, admin = entry_client

    _post_cost(client, "owner", unit_cost_krw=1200)
    _post_cost(client, "owner", unit_cost_krw=1500)
    _post_sale(client, "owner")

    counted = admin.execute(
        "SELECT count(*) AS n FROM menu_costs WHERE tenant_id=%s", (DB_TENANT_A,)
    ).fetchone()
    assert counted["n"] == 2, "이력이 남지 않았다"

    # 최신 이력이 이긴다 — 4500 - 1500 = 3000 × 10.
    assert _margins(client, "owner").json()["data"]["total_direct_cost_margin_krw"] == 30000


def test_same_instant_edits_are_ordered_arbitrarily_and_that_is_registered(entry_client):
    """🔒 **공백을 센서로 등재한다.** 같은 순간에 두 번 저장하면 어느 쪽이 최신인지
    `id DESC` — **랜덤 UUID** — 가 정한다.

    조회 순서는 `effective_from DESC, created_at DESC, id DESC`(`0053` 인덱스)이고,
    `menu_costs` 에는 단조 증가 컬럼이 없다. 프로덕션은 마이크로초 해상도라 실제로
    갈리지만 **보장은 아니다.** 이 사실을 문서에 적으면 잊히므로 여기 단언으로 둔다 —
    누가 단조 컬럼을 넣거나 정렬을 바꾸면 이 검사가 빨개진다.
    """
    _, admin = entry_client
    ordering = admin.execute(
        "SELECT indexdef FROM pg_indexes WHERE indexname='menu_costs_effective_lookup_idx'"
    ).fetchone()
    assert ordering is not None, "원가 조회 인덱스가 사라졌다"
    assert "effective_from DESC" in ordering["indexdef"]
    columns = admin.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name='menu_costs'"
    ).fetchall()
    names = {row["column_name"] for row in columns}
    assert "seq" not in names and "revision" not in names, (
        "단조 증가 컬럼이 생겼다면 동시각 순서가 더 이상 임의가 아니다 — "
        "조회 정렬을 그것으로 바꾸고 이 검사를 지워라."
    )


@pytest.mark.security
def test_manual_entry_is_closed_to_staff_and_to_other_tenants(entry_client):
    """🔒 매출·원가는 마진의 근거다. 아무나 쓰면 그 숫자는 주장에 불과해진다."""
    client, admin = entry_client

    assert _post_cost(client, "staff").status_code == 403
    assert _post_sale(client, "staff").status_code == 403
    # 다른 테넌트의 매장을 지정한 요청.
    assert _post_cost(client, "other", store_id=DB_STORE_A).status_code == 403
    assert _post_sale(client, "other", store_id=DB_STORE_A).status_code == 403

    sales = admin.execute(
        "SELECT count(*) AS n FROM sales WHERE tenant_id=%s", (DB_TENANT_A,)
    ).fetchone()
    assert sales["n"] == 0, "막혔다고 했는데 행이 생겼다"
    costs = admin.execute(
        "SELECT count(*) AS n FROM menu_costs WHERE tenant_id=%s", (DB_TENANT_A,)
    ).fetchone()
    assert costs["n"] == 0


def test_impossible_numbers_are_refused_rather_than_stored(entry_client):
    """🔒 음수 수량·음수 가격이 들어오면 마진표가 조용히 틀린다. 계산 전에 막는다."""
    client, _ = entry_client

    assert _post_sale(client, "owner", units_sold=0).status_code == 422
    assert _post_sale(client, "owner", units_sold=-1).status_code == 422
    assert _post_cost(client, "owner", unit_cost_krw=-1).status_code == 422
    assert _post_cost(client, "owner", sell_price_krw=-1).status_code == 422
