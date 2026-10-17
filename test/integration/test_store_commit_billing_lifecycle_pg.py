"""P71-F057 B3: 매장 확정이 청구 정책의 매장 증감 이벤트(opened)를 남긴다.

`BillingStoreEvent`(opened/closed/terminated)는 청구 주기 스냅샷이 활성 매장 구간을 계산하는
입력이다. 그런데 이 이벤트를 쓰는 곳이 운영자 CLI(`record-store-event`)뿐이었고, 매장 확정
(`PostgresOnboardingService.commit_store`)은 `stores.onboarding_state`와 과금 대상 수 컬럼만
고쳤다. 따라서 점주가 매장을 확정해도 청구 스냅샷의 매장 수는 운영자가 따로 입력할 때까지
바뀌지 않았다.

이 파일이 고정하는 것
- 확정한 매장은 `opened` 이벤트 한 건을 남긴다. 효력 시각은 확정 이력
  (`store_onboarding_events`)의 시각과 같고, 주기 스냅샷은 그 매장을 활성 매장으로 읽는다.
- 거부된 확정은 이벤트를 남기지 않는다(일어나지 않은 일을 적지 않는다).
- 운영자가 이미 연 것으로 기록한 매장을 확정해도 `opened`가 겹치지 않는다. 겹치면 그 테넌트의
  모든 주기 스냅샷이 'opened while already active'로 깨진다.
- 이 변경은 가격·세금·환불·유예를 정하지 않는다. 금액 산식은 건드리지 않는다.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, timedelta
from typing import Any

import pytest
from src.domain.entities.onboarding import BillingState, StoreOnboardingState
from src.domain.errors import IllegalTransition
from src.domain.services.billing_policy import BillingPeriodWindow, BillingStoreEvent
from src.infrastructure.billing.policy import PostgresBillingPolicyStore

from test.conftest import DB_TENANT_A
from test.integration.test_billing_policy_pg import _policy
from test.integration.test_store_registration_history_pg import _identity, _register, _service

pytestmark = [pytest.mark.integration]


def _activate_billing(pg_admin: Any) -> None:
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,billable_stores,pg_customer_ref) "
        "VALUES (gen_random_uuid(),%s,%s,1,'pg-cus-1') ON CONFLICT (tenant_id) DO UPDATE "
        "SET state=EXCLUDED.state",
        (DB_TENANT_A, BillingState.ACTIVE),
    )


def _confirm_map(service: Any, store_id: str) -> None:
    service.run_map_suggestion(_identity(), store_id=store_id)
    suggested = next(item for item in service.list_stores(_identity()).items if item.id == store_id)
    service.confirm_map(_identity(), store_id=store_id, place_ref=suggested.candidates[0].place_ref)


def _lifecycle(pg_admin: Any, store_id: str) -> list[dict[str, Any]]:
    rows = pg_admin.execute(
        "SELECT event_kind,effective_at,event_ref FROM billing_store_lifecycle_events "
        "WHERE tenant_id=%s AND store_id=%s ORDER BY effective_at,event_ref",
        (DB_TENANT_A, store_id),
    ).fetchall()
    return [dict(row) for row in rows]


def _ready_to_commit(pg_admin: Any, app_conn_factory: Any, admin_conn_factory: Any):
    service = _service(app_conn_factory, admin_conn_factory)
    store_id = _register(service)
    _confirm_map(service, store_id)
    _activate_billing(pg_admin)
    return service, store_id


def test_committing_a_store_records_the_opened_fact_the_snapshot_reads(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    service, store_id = _ready_to_commit(pg_admin, app_conn_factory, admin_conn_factory)
    assert _lifecycle(pg_admin, store_id) == [], "확정 전에는 청구 이벤트가 없다(전제)"

    service.commit_store(_identity(), store_id=store_id)

    events = _lifecycle(pg_admin, store_id)
    assert [(item["event_kind"], item["event_ref"]) for item in events] == [
        ("opened", f"store-registration:{store_id}")
    ], f"매장 확정이 opened 이벤트를 남기지 않았다: {events}"
    registration = pg_admin.execute(
        "SELECT occurred_at FROM store_onboarding_events WHERE store_id=%s AND to_state=%s",
        (store_id, StoreOnboardingState.ACTIVE),
    ).fetchone()
    assert events[0]["effective_at"] == registration["occurred_at"], (
        "효력 시각은 확정 이력의 시각과 같아야 한다"
    )

    # 주기 스냅샷이 이 매장을 활성 매장으로 읽는다(운영자 입력 없이).
    opened_at = events[0]["effective_at"].astimezone(UTC)
    policies = PostgresBillingPolicyStore(admin_conn_factory)
    policies.put_policy(
        replace(
            _policy(),
            effective_from=opened_at - timedelta(days=400),
            effective_to=opened_at + timedelta(days=400),
        )
    )
    frozen = policies.snapshot_period(
        tenant_id=DB_TENANT_A,
        window=BillingPeriodWindow.monthly(f"{opened_at.year:04d}-{opened_at.month:02d}"),
        billing_revision=1,
    )
    assert frozen.billable_store_ids == (store_id,)
    assert frozen.billable_stores == 1


def test_a_second_commit_is_refused_and_adds_no_event(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    service, store_id = _ready_to_commit(pg_admin, app_conn_factory, admin_conn_factory)
    service.commit_store(_identity(), store_id=store_id)
    before = _lifecycle(pg_admin, store_id)

    with pytest.raises(IllegalTransition):
        service.commit_store(_identity(), store_id=store_id)

    assert _lifecycle(pg_admin, store_id) == before
    assert len(before) == 1


def test_a_refused_commit_leaves_no_billing_event(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    service = _service(app_conn_factory, admin_conn_factory)
    store_id = _register(service)
    _confirm_map(service, store_id)  # 결제가 없으므로 확정은 거부된다.

    with pytest.raises(IllegalTransition, match="payment_required"):
        service.commit_store(_identity(), store_id=store_id)

    assert _lifecycle(pg_admin, store_id) == []


def test_a_store_the_operator_already_opened_is_not_opened_twice(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """운영자 CLI로 먼저 연 매장을 확정해도 opened가 겹치지 않는다."""
    service, store_id = _ready_to_commit(pg_admin, app_conn_factory, admin_conn_factory)
    policies = PostgresBillingPolicyStore(admin_conn_factory)
    registered_at = pg_admin.execute(
        "SELECT occurred_at FROM store_onboarding_events WHERE store_id=%s", (store_id,)
    ).fetchone()["occurred_at"]
    policies.record_store_event(
        tenant_id=DB_TENANT_A,
        event=BillingStoreEvent(store_id, "opened", registered_at, "operator-open-by-cli"),
    )

    service.commit_store(_identity(), store_id=store_id)

    events = _lifecycle(pg_admin, store_id)
    assert [item["event_ref"] for item in events] == ["operator-open-by-cli"]
    # 겹쳤다면 아래 계산이 'opened while already active'로 깨진다.
    policies.put_policy(
        replace(
            _policy(),
            effective_from=registered_at - timedelta(days=400),
            effective_to=registered_at + timedelta(days=400),
        )
    )
    frozen = policies.snapshot_period(
        tenant_id=DB_TENANT_A,
        window=BillingPeriodWindow.monthly(f"{registered_at.year:04d}-{registered_at.month:02d}"),
        billing_revision=1,
    )
    assert frozen.billable_store_ids == (store_id,)
