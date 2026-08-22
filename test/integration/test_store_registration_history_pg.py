"""매장 등록 이력 — **지나온 자리를 남기는가** (PLAN_54 C4 Phase 7).

## 무엇이 있었나 (실측 2026-08-23)

등록 상태 기계는 정확히 돈다. 그런데 **지나온 자리를 아무것도 남기지 않았다**:

  · `stores` 에 시각 컬럼이 하나도 없다(`map_search_attempted_at` 제외).
  · `audit_log` 는 0행이고 writer 가 에이전트 런타임 둘뿐이다 — 등록 경로는 안 쓴다.

그래서 점주가 *"내 매장이 왜 아직 안 열렸나"* · *"언제 등록했더라"* 라고 물으면 현재 상태
한 글자 말고 보여 줄 것이 없었다. 지원 문의가 오면 우리도 답할 근거가 없다.

## 이 파일이 고정하는 것

🔒 **같은 트랜잭션에서 쓴다.** 상태는 바뀌었는데 이력이 없거나, 이력은 있는데 상태가 안
   바뀌면 그 순간부터 이력은 **거짓 증거**가 된다. 커밋 뒤에 쓰면 그 창이 생긴다.

🔒 **append-only.** `app` 롤에 UPDATE·DELETE 가 없다 — 고쳐 쓸 수 있는 이력은 이력이 아니다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import psycopg
import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.onboarding import BillingState, MapState, StoreOnboardingState

from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration]

_ADMIN = "00000000-0000-4000-8000-00000000aaaa"
_OTHER = "00000000-0000-4000-8000-00000000bbbb"


def _identity(tenant_id: str = DB_TENANT_A, actor_id: str = _ADMIN) -> ProductIdentity:
    return ProductIdentity(tenant_id, actor_id, "owner")


def _service(app_conn_factory: Any, admin_conn_factory: Any):
    from src.infrastructure.api.onboarding import PostgresOnboardingService
    from src.infrastructure.drivers.onboarding_mock import (
        MockMapSearchAdapter,
        MockPaymentGatewayAdapter,
    )
    from src.infrastructure.onboarding_config import grace_policy_from_env

    return PostgresOnboardingService(
        app_conn_factory,
        billing_conn_factory=admin_conn_factory,
        payment_gateway=MockPaymentGatewayAdapter(),
        map_search=MockMapSearchAdapter(),
        grace_policy=grace_policy_from_env(),
        phone_pepper="local-dev-pepper-at-least-16-chars",
    )


def _events(pg_admin: Any, store_id: str) -> list[dict[str, Any]]:
    rows = pg_admin.execute(
        "SELECT event_type, from_state, to_state, actor_id FROM store_onboarding_events "
        "WHERE store_id=%s ORDER BY occurred_at, event_id",
        (store_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _register(service: Any, name: str = "성수 1호점") -> str:
    from src.infrastructure.api.onboarding import StoreCreateBody

    created = service.create_store(
        _identity(), body=StoreCreateBody(name=name, address="서울특별시 성동구 아차산로 1")
    )
    return created.store.id


def test_registering_a_store_leaves_a_first_event(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔴 이 행이 없어서 "언제 등록했나" 에 답할 수 없었다."""

    store_id = _register(_service(app_conn_factory, admin_conn_factory))

    events = _events(pg_admin, store_id)

    assert len(events) == 1, f"등록이 이력을 남기지 않았다: {events}"
    assert events[0]["event_type"] == "registration"
    # 🔒 최초 등록에는 이전 상태가 **없다.** 없음을 빈 문자열로 위장하지 않는다.
    assert events[0]["from_state"] is None
    assert events[0]["to_state"] == StoreOnboardingState.DRAFT
    assert events[0]["actor_id"] == _ADMIN


def test_the_whole_registration_walk_is_recorded_in_order(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """등록 → 지도 확정 → 결제 → 활성. **이력은 그 순서 그대로여야** 이야기가 된다."""

    service = _service(app_conn_factory, admin_conn_factory)
    store_id = _register(service)

    service.run_map_suggestion(_identity(), store_id=store_id)
    suggested = service.list_stores(_identity()).items[0]
    service.confirm_map(_identity(), store_id=store_id, place_ref=suggested.candidates[0].place_ref)

    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,billable_stores,pg_customer_ref) "
        "VALUES (gen_random_uuid(),%s,%s,1,'pg-cus-1') ON CONFLICT (tenant_id) DO UPDATE "
        "SET state=EXCLUDED.state",
        (DB_TENANT_A, BillingState.ACTIVE),
    )
    service.commit_store(_identity(), store_id=store_id)

    walk = [(event["event_type"], event["to_state"]) for event in _events(pg_admin, store_id)]

    assert walk == [
        ("registration", StoreOnboardingState.DRAFT),
        ("map", MapState.SUGGESTED),
        ("map", MapState.CONFIRMED),
        ("registration", StoreOnboardingState.ACTIVE),
    ], f"등록 여정이 이력에 그대로 남지 않았다: {walk}"

    # 🔒 전이는 **어디서 왔는지**도 말해야 한다 — 도착지만 있으면 건너뛴 전이를 못 본다.
    confirmed = next(
        event for event in _events(pg_admin, store_id) if event["to_state"] == MapState.CONFIRMED
    )
    assert confirmed["from_state"] == MapState.SUGGESTED


def test_a_refused_commit_leaves_no_event(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 **일어나지 않은 일을 적지 않는다.**

    결제 없이 확정을 시도하면 거부된다. 그때 이력에 "활성" 이 남으면 그 이력은 이후로
    영원히 거짓말이다 — 화면은 미등록인데 이력은 등록됐다고 말한다.
    """

    from src.domain.errors import IllegalTransition

    service = _service(app_conn_factory, admin_conn_factory)
    store_id = _register(service)
    before = len(_events(pg_admin, store_id))

    with pytest.raises(IllegalTransition):
        service.commit_store(_identity(), store_id=store_id)

    assert len(_events(pg_admin, store_id)) == before


def test_the_history_cannot_be_rewritten(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 **append-only.** 고쳐 쓸 수 있는 이력은 이력이 아니다.

    `app` 롤에 UPDATE·DELETE 를 주지 않았다. 다른 `*_events` 표와 의도적으로 다르다.
    """

    store_id = _register(_service(app_conn_factory, admin_conn_factory))

    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    # ⚠️ 문장마다 **새 커넥션**을 쓴다. `GucTenantScope` 는 트랜잭션 로컬이라 롤백이
    #    테넌트 GUC 까지 되돌리고, 그러면 다음 문장은 권한이 아니라 RLS 정책의
    #    `''::uuid` 캐스트에서 죽는다 — 다른 이유로 죽는 것을 성공으로 셀 뻔했다.
    for statement in (
        "UPDATE store_onboarding_events SET to_state='STORE_ACTIVE' WHERE store_id=%s",
        "DELETE FROM store_onboarding_events WHERE store_id=%s",
    ):
        with app_conn_factory() as conn:
            GucTenantScope(DB_TENANT_A).apply(conn)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.cursor().execute(statement, (store_id,))
            conn.rollback()

    assert len(_events(pg_admin, store_id)) == 1


def test_the_history_is_readable_through_the_service(
    seed_tenants, app_conn_factory, admin_conn_factory
):
    """이력이 DB 에만 있고 읽을 길이 없으면 아무도 못 본다 — 소비자 쪽에서 확인한다."""

    service = _service(app_conn_factory, admin_conn_factory)
    store_id = _register(service)
    service.run_map_suggestion(_identity(), store_id=store_id)

    history = service.list_store_history(_identity())

    assert store_id in history
    assert [entry.to_state for entry in history[store_id]] == [
        StoreOnboardingState.DRAFT,
        MapState.SUGGESTED,
    ]
    assert history[store_id][0].occurred_at is not None


def test_the_history_stops_at_the_tenant_boundary(
    seed_tenants, app_conn_factory, admin_conn_factory
):
    """🔒 이력은 남의 매장 이름·주소·시각을 담는다 — 새면 영업 정보가 넘어간다."""

    service = _service(app_conn_factory, admin_conn_factory)
    store_id = _register(service)

    assert store_id not in service.list_store_history(_identity(DB_TENANT_B, _OTHER))
    # 🔒 양성 대조 — 자기 테넌트에서는 보인다(질의가 통째로 죽은 게 아니다).
    assert store_id in service.list_store_history(_identity())


def test_deleting_a_store_takes_its_history_with_it(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔴 이것이 없어서 **live E2E 리셋이 통째로 죽었다** (2026-08-23 실측).

    FK 에 `ON DELETE CASCADE` 가 없으면 매장 삭제가 막힌다. production 에는 매장 삭제
    경로가 **없으므로**(`DELETE FROM stores` 는 스크립트 둘뿐) 막히는 쪽은 테스트 정리뿐인데,
    그 실패는 *"1 failed · 23 did not run"* 으로 나타나 **결함이 아니라 아무 일도 없는
    것처럼** 보인다([[red-gate-hides-defects]]).

    ⚠️ append-only 와 충돌하지 않는다 — 그것은 *걸음을 고쳐 쓰지 못한다*는 뜻이고
       이것은 *주체가 사라지면 함께 사라진다*는 뜻이다.
    """

    store_id = _register(_service(app_conn_factory, admin_conn_factory))
    assert _events(pg_admin, store_id), "전제 위반: 지울 이력이 애초에 없다"

    pg_admin.execute("DELETE FROM stores WHERE id=%s", (store_id,))

    assert _events(pg_admin, store_id) == []


def test_production_has_no_store_delete_path_and_that_is_why_cascade_is_safe() -> None:
    """⬜ **등재된 공백** — 위 CASCADE 가 안전한 *이유*를 단언으로 둔다.

    지금 매장을 지우는 곳은 테스트 정리 스크립트 둘뿐이다. `src/` 에 삭제 경로가 생기면
    "매장을 지우면 등록 이력도 사라진다" 가 **제품 결정**이 되므로, 그때 이 검사가
    빨개져서 그 결정을 하게 만든다.
    """

    root = Path(__file__).resolve().parents[2] / "src"
    deleters = {
        path.relative_to(root.parent).as_posix()
        for path in root.rglob("*.py")
        if "DELETE FROM stores" in path.read_text(encoding="utf-8")
    }

    assert deleters == set(), (
        f"production 에 매장 삭제 경로가 생겼다: {sorted(deleters)}. 그러면 등록 이력이 함께 "
        f"사라진다(FK CASCADE) — 그것이 의도인지 정하고 이 등재를 갱신해라."
    )
