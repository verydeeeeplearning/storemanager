"""A native pending move stays bound to its current inventory objective and grant."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.entities.manager_case import await_manager_case_source_data
from src.domain.entities.manager_inventory import APPORTION_RECEIVED_STOCK_ACTION
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.api.internal_operations import (
    InventoryDeliveryPromiseBody,
    InventoryDemandBody,
)
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.demand_ledger import LedgerWriter
from src.infrastructure.persistence.inventory_pending_reallocations import (
    InventoryReallocationAuthority,
    transfer_pending_balance,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_manager_derived_task_pg import write_policy
from test.integration.test_manager_inventory_apportion_pg import (
    env as env,
)
from test.integration.test_manager_inventory_apportion_pg import (
    operational,
    seed_inventory,
)
from test.integration.test_manager_inventory_apportion_pg import (
    parent as parent,
)
from test.integration.test_manager_inventory_apportion_pg import (
    wakeups as wakeups,
)

ACTION = "inventory_pending_stock_reallocate"
pytestmark = pytest.mark.integration


@pytest.fixture
def pending(parent):
    return seed_pending(parent)


def seed_pending(item):
    item = seed_inventory(item, pending=True)
    with item.env["admin"].cursor() as cur:
        observed_at = db_now(cur)
    eta = observed_at + timedelta(days=3)
    item.product.record_inventory_delivery_promise(
        item.owner,
        allocation_id=item.original,
        body=InventoryDeliveryPromiseBody(
            expectedArrival=eta,
            occurredAt=observed_at,
            sourceRef="synthetic:later-delivery",
            idempotencyKey="native:later-delivery",
        ),
    )
    target = item.product.create_inventory_demand(
        item.owner,
        body=InventoryDemandBody(
            storeId=UUID(item.store),
            sku="beans",
            unit="kg",
            quantity=Decimal(7),
            neededFrom=eta - timedelta(hours=1),
            neededUntil=eta + timedelta(hours=6),
            sourceRef="synthetic:native-future",
        ),
    )
    item.move = SimpleNamespace(
        source_allocation_id=item.original,
        target_demand_id=target["demand_id"],
        expected_pending_quantity=Decimal(5),
        transfer_quantity=None,
    )
    return item


def followups_for(item):
    return PostgresManagerAgentFollowups(
        item.env["app"],
        operational_sources=item.sources,
        cases=PostgresManagerCaseRepository(item.env["app"]),
        ledger=PostgresWakeupLedger(item.env["app"]),
        work_sources=PostgresManagerWorkSources(
            item.env["app"], expected_grant_sources=("bizinfo",)
        ),
        retention_policy_ref="retention:native-reallocation-test",
        retention_seconds=86400,
    )


@pytest.mark.parametrize("missing", ["effect", "result"])
def test_database_rejects_inventory_wait_without_both_current_effect_and_result(pending, missing):
    item = pending
    ctx = operational(item, allowed=(ACTION,))
    followups = followups_for(item)
    case_id = ctx.identity.authority_context["manager_case_id"]
    if missing == "effect":
        followups.record_result(ctx, case_id, "아직 배분하지 않았습니다.", "no-effect-result")
    else:
        assert item.service.reallocate(ctx, item.move, "no-result-move")["outcome"] == "reallocated"
    with item.tasks.command(ctx, case_id) as (cur, access, source):
        with pytest.raises(InsufficientPrivilege, match="current recorded effect result"):
            with cur.connection.transaction():
                before = source.current_case
                now = datetime.now(UTC)
                receipt, digest = followups._key(ctx, "schedule_check", case_id, "forged-wait", {})
                change = await_manager_case_source_data(
                    case=before,
                    expected_tenant_id=access.tenant_id,
                    expected_store_id=item.store,
                    next_check_at=now + timedelta(hours=1),
                    evidence_ref="synthetic:forged-wait",
                    event_id=receipt,
                    idempotency_key="synthetic:forged-wait",
                    occurred_at=now,
                )
                followups._stage(
                    cur,
                    ctx,
                    access,
                    source,
                    receipt_id=receipt,
                    call_id="forged-wait",
                    action="schedule_check",
                    args_hash=digest,
                    before=before,
                    after=change.case,
                    result_ref="wakeup:" + str(uuid4()),
                    terminal=False,
                    now=now,
                )


def test_native_pending_move_needs_its_own_grant_and_does_not_fulfill_receipt_goal(pending):
    item = pending
    ctx = operational(item, allowed=(ACTION,))
    assert callable(getattr(item.service, "reallocate", None)), "native pending write is missing"
    before = item.env["admin"].execute("SELECT count(*) n FROM inventory_movements").fetchone()["n"]
    result = item.service.reallocate(ctx, item.move, "move-pending")
    assert result["outcome"] == "reallocated"
    assert result["source_demand_id"] == item.request.demand_id
    assert result["source_received_quantity"] == "2"
    assert result["source_fulfilled"] is False
    assert result["business_outcome_verified"] is False
    assert item.service.reallocate(ctx, item.move, "move-pending") == result
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM inventory_movements").fetchone()["n"]
        == before
    )
    row = item.env["admin"].execute("SELECT * FROM inventory_pending_reallocations").fetchone()
    assert row["authority_basis"] == "standing_delegation"
    assert row["created_by_run_id"] == UUID(ctx.identity.run_id)
    assert row["tool_call_ref"] == "move-pending" and row["delegation_policy_refs"]
    followups = PostgresManagerAgentFollowups(
        item.env["app"],
        operational_sources=item.sources,
        cases=PostgresManagerCaseRepository(item.env["app"]),
        ledger=PostgresWakeupLedger(item.env["app"]),
        work_sources=PostgresManagerWorkSources(
            item.env["app"], expected_grant_sources=("bizinfo",)
        ),
        retention_policy_ref="retention:native-reallocation-test",
        retention_seconds=86400,
    )
    case_id = ctx.identity.authority_context["manager_case_id"]
    recorded = followups.record_result(
        ctx, case_id, "미입고 5kg을 뒤 기간 수요로 옮겼습니다.", "record-move"
    )
    assert recorded.lifecycle.value == "executing"
    output = PostgresManagerAgentOperationalOutput(item.env["app"], sources=item.sources)
    assert output.publish_final(ctx, "미입고만 옮겼고 원래 수요는 5kg 부족합니다.", "answer-move")
    with pytest.raises(IllegalTransition, match="inventory_target_received"):
        followups.complete_case(ctx, case_id, "premature-move-complete")
    with pytest.raises(InvalidValue, match="outside current operational retention"):
        expires_at = (
            item.env["admin"]
            .execute(
                "SELECT expires_at FROM agent_manager_derived_tasks WHERE child_case_id=%s",
                (case_id,),
            )
            .fetchone()["expires_at"]
        )
        followups.schedule_check(ctx, case_id, expires_at, "too-late")
    scheduled = followups.schedule_check(
        ctx, case_id, datetime.now(UTC) + timedelta(hours=1), "wait-for-stock"
    )
    assert scheduled.subject_id == case_id


def test_another_internal_inventory_grant_does_not_authorize_pending_reallocation(pending):
    item = pending
    ctx = operational(item, allowed=(APPORTION_RECEIVED_STOCK_ACTION,))
    assert item.service.reallocate(ctx, item.move, "wrong-grant")["reason"] == "not_delegated"
    write_policy(item.env, "F07", version=2, allowed=("accept_inventory_work", ACTION))
    assert item.service.apportion(ctx, item.request, "wrong-direction")["reason"] == "not_delegated"
    write_policy(
        item.env, "F07", version=3, allowed=("accept_inventory_work", ACTION), forbidden=(ACTION,)
    )
    assert item.service.reallocate(ctx, item.move, "revoked")["reason"] == "prohibited"
    assert (
        item.env["admin"]
        .execute("SELECT count(*) n FROM inventory_pending_reallocations")
        .fetchone()["n"]
        == 0
    )


def test_read_only_case_and_another_objective_cannot_move_pending_stock(pending):
    item = pending
    ctx = operational(item)
    write_policy(item.env, "F07", version=2, allowed=("accept_inventory_work", ACTION))
    assert item.service.reallocate(ctx, item.move, "old-read")["reason"] == "case_scope_read_only"


@pytest.mark.parametrize(
    "fault", ["policy", "revoked", "wrong_grant", "lease", "version", "objective"]
)
def test_database_requires_exact_native_pending_authority(pending, fault):
    item = pending
    if fault == "objective":
        item.request = replace(item.request, demand_id=item.move.target_demand_id)
    ctx = operational(
        item, allowed=((APPORTION_RECEIVED_STOCK_ACTION,) if fault == "wrong_grant" else (ACTION,))
    )
    if fault == "objective":
        assert (
            item.service.reallocate(ctx, item.move, "different-need")["reason"]
            == "outside_inventory_objective"
        )
    if fault == "revoked":
        write_policy(item.env, "F07", version=2, allowed=("accept_inventory_work",))
    access = item.env["access"]
    with pytest.raises(InsufficientPrivilege):
        with item.sources.session(access, item.store) as cur:
            policy = PostgresDelegationPolicyRepository.compile_for_effect_from_cursor(
                cur,
                tenant_id=access.tenant_id,
                store_id=item.store,
                feature_id="F07",
                now=datetime.now(UTC),
            )
            transfer_pending_balance(
                cur,
                LedgerWriter(access.tenant_id, item.store, access.actor_id, ctx.identity.run_id),
                source_allocation_id=item.original,
                target_demand_id=item.move.target_demand_id,
                expected_pending_quantity=Decimal(5),
                unit="kg",
                source_ref="synthetic:bypass",
                idempotency_key="native:pending-bypass",
                authority=InventoryReallocationAuthority(
                    ctx.identity.authority_context["manager_case_id"],
                    999 if fault == "version" else ctx.run_version,
                    "old-worker" if fault == "lease" else ctx.lease_owner,
                    "bypass",
                    ("delegation-policy:" + str(uuid4()) + ":v1",)
                    if fault == "policy"
                    else policy.policy_refs,
                    policy.compiled_authorization_digest,
                ),
            )
    admin = item.env["admin"]
    assert (
        admin.execute("SELECT count(*) n FROM inventory_pending_reallocations").fetchone()["n"] == 0
    )
    assert (
        admin.execute(
            "SELECT released FROM manager_demand_allocations WHERE allocation_id=%s",
            (item.original,),
        ).fetchone()["released"]
        == 0
    )


@pytest.mark.parametrize("field", ["lease_owner", "run_version"])
def test_stale_native_claim_cannot_move_pending_stock(pending, field):
    item = pending
    ctx = operational(item, allowed=(ACTION,))
    stale = replace(ctx, **{field: "old-worker" if field == "lease_owner" else 999})
    with pytest.raises((PermissionDenied, VersionUnavailable)):
        item.service.reallocate(stale, item.move, "stale")


def test_changed_pending_quantity_does_not_release_the_original_source(pending):
    item = pending
    ctx = operational(item, allowed=(ACTION,))
    wrong = SimpleNamespace(**{**vars(item.move), "expected_pending_quantity": Decimal(4)})
    assert item.service.reallocate(ctx, wrong, "changed")["reason"] == "source_or_call_changed"
    assert (
        item.env["admin"]
        .execute(
            "SELECT released FROM manager_demand_allocations WHERE allocation_id=%s",
            (item.original,),
        )
        .fetchone()["released"]
        == 0
    )


@pytest.mark.parametrize("sku", ["beans", "행사 원두 테스트 41"])
def test_inventory_operational_input_preserves_the_exact_scoped_catalog_lookup(pending, sku):
    import json

    item = pending
    if sku != "beans":
        now = datetime.now(UTC)
        other = item.product.create_inventory_demand(
            item.owner,
            body=InventoryDemandBody(
                storeId=UUID(item.store),
                sku=sku,
                unit="kg",
                quantity=Decimal(7),
                neededFrom=now,
                neededUntil=now + timedelta(hours=2),
                sourceRef="synthetic:exact-sku-lookup",
            ),
        )
        item.request = replace(item.request, demand_id=other["demand_id"])
    ctx = operational(item, allowed=(ACTION,))
    rendered = json.loads(item.sources.load_input(ctx))
    assert rendered.get("inventory_demand_lookup") == {"view": "demands", "sku": sku}
