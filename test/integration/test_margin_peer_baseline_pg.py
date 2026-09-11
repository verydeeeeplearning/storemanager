"""마진의 **표준 대비 비교**가 실제 다른 매장에서 나오는지 (PLAN_54 C2 Phase 2).

🔴 **"표준 67.3%" 가 화면에 없었다** (2026-08-21 실측). 브리핑 카드는
   *"칠곡점 마진이 표준 대비 4.2%p 낮습니다"* 라고 말하는데, 그 문장은 **시드가 심은
   제목 문자열**이고 백엔드 마진 응답에는 비교 개념이 아예 없었다. 대표가 *"표준은
   어디 나오나요"* 라고 물으면 답할 화면이 없다 — 다른 매장을 열어 눈으로 비교하는 수밖에.

🔒 **"표준"을 무엇으로 정할지가 이 Phase 의 결정이다.** 두 가지를 놓고 골랐다:

   (a) **또래 매장 중앙값** — 같은 테넌트에서 그날 마진이 계산된 다른 매장들의 중앙값
   (b) 설정된 목표 마진율 — 테넌트가 값을 입력해 두는 방식

   (a)를 골랐다. 이유는 셋:
     · 시연 대본의 숫자가 이미 (a)다 — 광안·수성 67.3% / 칠곡 63.1% → 정확히 4.2%p.
       (b)로 가면 대본의 숫자를 **사람이 어딘가 입력해 둬야** 성립한다.
     · (b)는 입력 화면·기본값·"아직 안 정했음" 상태를 새로 만들어야 하고, 그 전부가
       없는 동안 이 기능은 fail-closed 다 — 이 레포가 반복해 겪은 *"미구현이 정책
       노릇을 한다"* 가 된다.
     · (a)는 이미 있는 데이터에서 유도되므로 **근거가 화면 안에 있다.**

   ⚠️ 대신 (a)에는 한계가 있고 그것을 숨기지 않는다: 매장이 하나면 표준이 없다.
      그때 0 이나 자기 자신을 표준이라 말하면 **비교가 항상 0%p** 가 되어, 아무 문제
      없다는 거짓 신호가 된다. `null` 로 두고 화면이 그것을 말한다.

🔒 **인가가 계산보다 먼저다.** 또래 매장을 읽는 것은 **다른 매장 데이터**를 읽는 것이다.
   테넌트 경계는 RLS 가 막지만, 같은 테넌트 안에서도 **접근 권한이 있는 매장만** 세야
   한다 — 아니면 매장 하나만 맡은 점장이 다른 지점 마진을 중앙값으로 역산할 수 있다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app

from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_DAY = date(2026, 7, 14)
_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)

# 세 매장을 같은 테넌트에 둔다 — 두 곳은 같은 마진율, 한 곳만 낮다(시연과 같은 모양).
_STORE_HIGH_1 = "60000000-0000-0000-0000-000000000001"
_STORE_HIGH_2 = "60000000-0000-0000-0000-000000000002"
_STORE_LOW = "60000000-0000-0000-0000-000000000003"
_STORE_OTHER_TENANT = "61000000-0000-0000-0000-000000000001"

_OWNER = "peer-owner"
_SINGLE_STORE_MANAGER = "peer-single-manager"
_OTHER_TENANT_OWNER = "peer-other-owner"


def _seed_store(admin, *, store_id: str, tenant_id: str, unit_cost: int) -> None:
    """판매가 10,000 · 10개 판매. `unit_cost` 만 달리해 마진율을 만든다."""
    admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES (%s,%s,%s,'STORE_ACTIVE')",
        (store_id, tenant_id, f"store-{store_id[-1]}"),
    )
    admin.execute(
        "INSERT INTO menu_costs("
        "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
        "basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (%s,%s,%s,'m1','coffee',%s,10000,true,'recipe','user_input','ref',%s,%s)",
        (str(uuid4()), tenant_id, store_id, unit_cost, _DAY, datetime(2026, 7, 14, 10, tzinfo=UTC)),
    )
    admin.execute(
        "INSERT INTO sales("
        "id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
        "business_date,ingested_at) "
        "VALUES (%s,%s,%s,%s,'m1',10,100000,10,'pos',%s,%s)",
        (
            str(uuid4()),
            tenant_id,
            store_id,
            datetime(2026, 7, 14, 9, tzinfo=UTC),
            _DAY,
            datetime(2026, 7, 14, 11, tzinfo=UTC),
        ),
    )


@pytest.fixture
def peer_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    for tenant_id in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant_id),
        )
    # 마진율 = (10000 - unit_cost)/10000. 3000 → 70% · 3420 → 65.8%(= 70 - 4.2)
    _seed_store(pg_admin, store_id=_STORE_HIGH_1, tenant_id=DB_TENANT_A, unit_cost=3000)
    _seed_store(pg_admin, store_id=_STORE_HIGH_2, tenant_id=DB_TENANT_A, unit_cost=3000)
    _seed_store(pg_admin, store_id=_STORE_LOW, tenant_id=DB_TENANT_A, unit_cost=3420)
    _seed_store(pg_admin, store_id=_STORE_OTHER_TENANT, tenant_id=DB_TENANT_B, unit_cost=9000)

    memberships = (
        # 점주는 세 매장 전부를 본다.
        (DB_TENANT_A, _OWNER, _STORE_HIGH_1, "owner"),
        (DB_TENANT_A, _OWNER, _STORE_HIGH_2, "owner"),
        (DB_TENANT_A, _OWNER, _STORE_LOW, "owner"),
        # 🔒 이 점장은 **낮은 매장 하나만** 맡는다. 또래가 없으므로 표준이 없어야 한다.
        (DB_TENANT_A, _SINGLE_STORE_MANAGER, _STORE_LOW, "store_manager"),
        (DB_TENANT_B, _OTHER_TENANT_OWNER, _STORE_OTHER_TENANT, "owner"),
    )
    for tenant_id, actor_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )

    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", _STORE_LOW),
        # 🔒 신원은 **매장에 묶인다** (`_require_access` 가 `identity.store_id != store_id`
        #    를 403 으로 막는다). 같은 점주라도 다른 매장을 보려면 그 매장으로 전환된
        #    신원이어야 한다 — 웹이 `POST /api/stores/select` 로 하는 그것이다.
        "owner-at-high": ProductIdentity(DB_TENANT_A, _OWNER, "owner", _STORE_HIGH_1),
        "single": ProductIdentity(DB_TENANT_A, _SINGLE_STORE_MANAGER, "store_manager", _STORE_LOW),
        "other": ProductIdentity(DB_TENANT_B, _OTHER_TENANT_OWNER, "owner", _STORE_OTHER_TENANT),
    }
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            finance_service=PostgresFinanceService(
                app_conn_factory, clock=lambda: _NOW, stale_after=timedelta(hours=24)
            ),
        )
    )
    return client, pg_admin


def _get(client: TestClient, token: str, store_id: str):
    return client.get(
        "/v1/finance/margins",
        headers={"Authorization": f"Bearer {token}"},
        params={"store_id": store_id, "date": _DAY.isoformat()},
    )


def test_peer_baseline_compares_against_other_stores_the_actor_can_see(peer_client):
    """🔴 시연 대본의 *"표준 67.3% vs 칠곡 63.1%"* 가 화면에서 나올 수 있어야 한다."""
    client, _ = peer_client

    data = _get(client, "owner", _STORE_LOW).json()["data"]

    baseline = data["peer_baseline"]
    assert baseline is not None, "또래가 둘이나 있는데 표준이 없다"
    assert baseline["basis"] == "tenant_peer_median"
    assert baseline["store_count"] == 2, "자기 자신을 또래에 넣으면 비교가 무뎌진다"
    assert baseline["direct_cost_margin_rate"] == pytest.approx(0.70)
    # 🔒 %p 는 **비율 차이**다. 0.658 - 0.70 = -0.042 → -4.2%p.
    assert baseline["delta_pp"] == pytest.approx(-4.2, abs=1e-6)


def test_a_store_at_the_standard_reports_no_gap(peer_client):
    """🔒 격차가 0 인 것과 표준이 없는 것은 다르다 — 둘 다 "차이 없음"으로 보이면 안 된다."""
    client, _ = peer_client

    baseline = _get(client, "owner-at-high", _STORE_HIGH_1).json()["data"]["peer_baseline"]

    assert baseline is not None
    # 또래는 HIGH_2(70%)와 LOW(65.8%) 둘 → 중앙값은 그 둘의 평균 67.9%.
    assert baseline["store_count"] == 2
    assert baseline["direct_cost_margin_rate"] == pytest.approx(0.679)
    assert baseline["delta_pp"] == pytest.approx(2.1, abs=1e-6)


def test_a_single_store_actor_gets_no_standard_instead_of_a_fake_zero(peer_client):
    """🔴 매장이 하나면 표준이 없다. 0 이나 자기 자신을 표준이라 하면 **격차가 항상 0%p** 가
    되어 "아무 문제 없다" 는 거짓 신호가 된다."""
    client, _ = peer_client

    data = _get(client, "single", _STORE_LOW).json()["data"]

    assert data["peer_baseline"] is None
    # 공허한 통과 방지 — 이 매장의 계산 자체는 됐다.
    assert data["calculation_status"] == "complete"
    assert data["direct_cost_margin_rate"] == pytest.approx(0.658)


@pytest.mark.security
def test_the_standard_never_leaks_across_tenants(peer_client):
    """🔒 다른 테넌트 매장이 또래에 섞이면 남의 마진을 **중앙값으로 역산**할 수 있다."""
    client, _ = peer_client

    response = _get(client, "other", _STORE_OTHER_TENANT)

    assert response.status_code == 200
    # 테넌트 B 는 매장이 하나뿐이다 — 테넌트 A 의 세 매장이 섞였다면 또래가 생긴다.
    assert response.json()["data"]["peer_baseline"] is None


def test_peer_stores_without_a_calculation_are_not_counted(peer_client):
    """🔒 그날 매출이 없는 매장을 0% 로 세면 표준이 통째로 끌려 내려간다."""
    client, admin = peer_client
    admin.execute("DELETE FROM sales WHERE store_id=%s", (_STORE_HIGH_2,))

    baseline = _get(client, "owner", _STORE_LOW).json()["data"]["peer_baseline"]

    assert baseline is not None
    assert baseline["store_count"] == 1, "계산이 막힌 매장이 또래로 세어졌다"
    assert baseline["direct_cost_margin_rate"] == pytest.approx(0.70)


def test_a_blocked_store_reports_no_standard(peer_client):
    """🔒 자기 마진을 못 냈으면 비교할 것이 없다 — 표준만 덩그러니 보여주면 오해한다."""
    client, admin = peer_client
    admin.execute("DELETE FROM sales WHERE store_id=%s", (_STORE_LOW,))

    data = _get(client, "owner", _STORE_LOW).json()["data"]

    assert data["calculation_status"] == "blocked"
    assert data["peer_baseline"] is None


def test_inactive_peers_are_excluded_without_closing_the_primary_store(peer_client):
    client, admin = peer_client
    admin.execute("UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE id=%s", (_STORE_HIGH_2,))
    response = _get(client, "owner", _STORE_LOW)
    assert response.status_code == 200, response.text
    baseline = response.json()["data"]["peer_baseline"]
    assert baseline["store_count"] == 1
    assert baseline["direct_cost_margin_rate"] == pytest.approx(0.70)

    admin.execute("UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE id=%s", (_STORE_HIGH_1,))
    response = _get(client, "owner", _STORE_LOW)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["direct_cost_margin_rate"] == pytest.approx(0.658)
    assert response.json()["data"]["peer_baseline"] is None
    # An explicit request for the draft peer still requires its own eligibility.
    assert _get(client, "owner-at-high", _STORE_HIGH_1).status_code == 403
