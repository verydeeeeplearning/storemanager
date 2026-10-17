"""Native inventory assignment with real Case, run lease, delegation and RLS."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_derived_task import DerivedTaskRequest
from src.domain.entities.manager_inventory import (
    APPORTION_RECEIVED_STOCK_ACTION as ACTION,
)
from src.domain.entities.manager_inventory import (
    InventoryApportionRequest,
)
from src.domain.entities.phase2_operations import InventoryPosition, InventorySnapshotLine
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.api.internal_operations import (
    InventoryDemandBody,
    InventoryOrderAllocationBody,
    InventorySupplierEventBody,
    PostgresInternalOperationsService,
)
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.demand_ledger import LedgerWriter
from src.infrastructure.persistence.inventory_supply_apportionments import (
    InventoryApportionmentAuthority,
    apportion_received_stock,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_inventory import PostgresManagerInventory
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_derived_task_pg import (
    child_context,
    write_policy,
)
from test.integration.test_manager_derived_task_pg import (
    parent as parent,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def inventory(parent):
    return seed_inventory(parent)


def seed_inventory(item, *, pending=False):
    access = item.env["access"]
    item.env["admin"].execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES(%s,%s,'PAYMENT_ACTIVE') "
        "ON CONFLICT(tenant_id) DO NOTHING",
        (str(uuid4()), access.tenant_id),
    )
    owner = ProductIdentity(access.tenant_id, access.actor_id, access.role, item.store)
    service = PostgresInternalOperationsService(item.env["app"])
    now = datetime.now(UTC)
    current = service.inventory_status(owner, store_id=item.store)
    service.create_inventory_snapshot(
        owner,
        store_id=item.store,
        observed_at=now,
        source_mode="USER_INPUT",
        source_watermark="synthetic:native-count",
        snapshot_basis="physical_count",
        expected_ledger_revision=current["ledger_revision"],
        lines=(InventorySnapshotLine(access.tenant_id, "beans", 0, "kg", 1, 1000, 1),),
        idempotency_key="native:count",
    )
    service.create_inventory_policy(
        owner,
        store_id=item.store,
        sku="beans",
        expected_version=0,
        unit="kg",
        target_cover_days=7,
        safety_stock_units=0,
        lead_time_days=0,
        pack_size=1,
        min_order_qty=1,
        supplier_id="synthetic-A",
        freshness_max_hours=24,
        idempotency_key="native:policy",
    )
    demand = service.create_inventory_demand(
        owner,
        body=InventoryDemandBody(
            storeId=UUID(item.store),
            sku="beans",
            unit="kg",
            quantity=Decimal(7),
            neededFrom=now - timedelta(minutes=1),
            neededUntil=now + timedelta(hours=6),
            sourceRef="synthetic:native-demand",
        ),
    )
    proposal, _, _ = service.create_order_recommendation(
        owner,
        store_id=item.store,
        name="원두",
        inventory=InventoryPosition(access.tenant_id, "beans", 0, 1, 1000, 0, 7),
        as_of=now.date(),
        idempotency_key="native:proposal",
    )
    bound = service.attach_inventory_order_line(
        owner,
        demand_id=demand["demand_id"],
        body=InventoryOrderAllocationBody(
            proposalId=UUID(proposal),
            proposalVersion=1,
            sku="beans",
            availableAt=now + timedelta(hours=1),
        ),
    )
    original = bound["allocations"][0]["allocation_id"]
    service.attest_manual_order(
        owner,
        proposal_id=proposal,
        proposal_version=1,
        ordered_at=datetime.now(UTC),
        reference="synthetic:phone",
        edited_lines=(),
        expected_arrival=now + timedelta(hours=1),
        idempotency_key="native:ordered",
    )
    if not pending:
        service.record_inventory_supplier_event(
            owner,
            allocation_id=original,
            body=InventorySupplierEventBody(
                kind="cancelled",
                occurredAt=datetime.now(UTC),
                sourceRef="synthetic:cancel",
                idempotencyKey="native:cancelled",
            ),
        )
    service.record_order_arrival(
        owner,
        proposal_id=proposal,
        proposal_version=1,
        arrived_at=datetime.now(UTC),
        event_type="partial" if pending else "received",
        received_lines=({"sku": "beans", "unit": "kg", "quantity": 2 if pending else 7},),
        evidence_ref="synthetic:delivery-note",
        idempotency_key="native:arrival",
    )
    receipt = item.env["admin"].execute("SELECT id FROM inventory_supply_receipts").fetchone()
    item.request = InventoryApportionRequest(demand["demand_id"], str(receipt["id"]), Decimal(7))
    item.service = PostgresManagerInventory(item.tasks)
    item.original = original
    item.product = service
    item.owner = owner
    item.proposal = proposal
    return item


def operational(item, *, allowed=()):
    write_policy(item.env, "F07", allowed=("accept_inventory_work", *allowed))
    task = item.tasks.open(
        item.ctx,
        DerivedTaskRequest("F07", "필요 입고 배정", inventory_demand_id=item.request.demand_id),
        "open-stock",
    )
    assert task.opened
    return child_context(item, task)


def test_native_assignment_uses_its_own_grant_and_never_creates_another_stock_receipt(inventory):
    item = inventory
    ctx = operational(item, allowed=(ACTION,))
    admin = item.env["admin"]
    before = admin.execute("SELECT count(*) n FROM inventory_movements").fetchone()["n"]
    result = item.service.apportion(ctx, item.request, "assign-stock")
    assert result["outcome"] == "apportioned" and result["fulfilled"]
    assert result["received_quantity"] == "7" and result["stock_movement_created"] is False
    assert result["business_outcome_verified"] is False
    assert item.service.apportion(ctx, item.request, "assign-stock") == result
    assert admin.execute("SELECT count(*) n FROM inventory_movements").fetchone()["n"] == before
    original = admin.execute(
        "SELECT received,released FROM manager_demand_allocations WHERE allocation_id=%s",
        (item.original,),
    ).fetchone()
    assert original["received"] == 0 and original["released"] == 7
    row = admin.execute("SELECT * FROM inventory_supply_apportionments").fetchone()
    assert row["authority_basis"] == "standing_delegation"
    assert row["tool_call_ref"] == "assign-stock" and row["delegation_policy_refs"]
    followups = PostgresManagerAgentFollowups(
        item.env["app"],
        operational_sources=item.sources,
        cases=PostgresManagerCaseRepository(item.env["app"]),
        ledger=PostgresWakeupLedger(item.env["app"]),
        work_sources=PostgresManagerWorkSources(
            item.env["app"], expected_grant_sources=("bizinfo",)
        ),
        retention_policy_ref="retention:native-inventory-test",
        retention_seconds=86400,
    )
    case_id = ctx.identity.authority_context["manager_case_id"]
    recorded = followups.record_result(ctx, case_id, "입고 7kg을 배정했습니다.", "record-stock")
    assert recorded.effect_capability.value == "INTERNAL_WRITE"
    assert recorded.lifecycle.value == "executing"  # no claim of business outcome completion
    output = PostgresManagerAgentOperationalOutput(item.env["app"], sources=item.sources)
    assert output.publish_final(
        ctx, "기록된 입고를 배정했습니다. 효과는 미확인입니다.", "answer-stock"
    )
    completed = followups.complete_case(ctx, case_id, "complete-stock")
    assert completed.lifecycle.value == "resolved"
    witness = admin.execute("SELECT * FROM agent_manager_derived_tasks").fetchone()
    assert str(witness["inventory_demand_id"]) == item.request.demand_id
    assert witness["inventory_target_quantity"] == 7
    assert witness["inventory_received_at_open"] == 0
    assert result["received_quantity_before"] == "0"
    assert result["missing_quantity_before"] == "7"
    assert result["missing_quantity_after"] == "0"


def test_a_read_only_case_is_not_upgraded_by_a_later_permission(inventory):
    item = inventory
    ctx = operational(item)
    write_policy(item.env, "F07", version=2, allowed=("accept_inventory_work", ACTION))
    assert (
        item.service.apportion(ctx, item.request, "old-scope")["reason"] == "case_scope_read_only"
    )


def test_assignment_is_bound_to_its_frozen_target_and_partial_receipt_cannot_complete(
    inventory,
    monkeypatch,
):
    item = inventory
    ctx = operational(item, allowed=(ACTION,))
    wrong = replace(item.request, demand_id=str(uuid4()))
    assert item.service.apportion(ctx, wrong, "different-target")["reason"] == (
        "outside_inventory_objective"
    )
    result = item.service.apportion(ctx, replace(item.request, quantity=Decimal(2)), "partial")
    assert result["missing_quantity_after"] == "5" and not result["fulfilled"]
    followups = PostgresManagerAgentFollowups(
        item.env["app"],
        operational_sources=item.sources,
        cases=PostgresManagerCaseRepository(item.env["app"]),
        ledger=PostgresWakeupLedger(item.env["app"]),
        work_sources=PostgresManagerWorkSources(
            item.env["app"], expected_grant_sources=("bizinfo",)
        ),
        retention_policy_ref="retention:native-inventory-test",
        retention_seconds=86400,
    )
    case_id = ctx.identity.authority_context["manager_case_id"]
    followups.record_result(ctx, case_id, "입고 2kg만 배정했습니다.", "partial-result")
    with pytest.raises(IllegalTransition, match="inventory_target_received"):
        followups.complete_case(ctx, case_id, "premature-complete")
    from src.domain.entities.manager_case import CompletionContract, CompletionEvidence
    from src.infrastructure.persistence import manager_inventory_goals

    monkeypatch.setattr(
        manager_inventory_goals,
        "verify_derived_inventory_goal",
        lambda *a, **kw: (CompletionContract(), CompletionEvidence(), ("forged:completion",)),
    )
    with pytest.raises(InsufficientPrivilege, match="has not been fulfilled"):
        followups.complete_case(ctx, case_id, "forged-completion")
    assert (
        item.env["admin"]
        .execute(
            "SELECT lifecycle FROM manager_cases WHERE case_id=%s",
            (case_id,),
        )
        .fetchone()["lifecycle"]
        == "executing"
    )


def test_database_rejects_an_objective_smaller_than_the_real_need(inventory, monkeypatch):
    from src.infrastructure.persistence import manager_derived_tasks

    item = inventory
    write_policy(item.env, "F07", allowed=("accept_inventory_work", ACTION))
    monkeypatch.setattr(
        manager_derived_tasks,
        "freeze_inventory_goal",
        lambda *a, **kw: {
            "inventory_demand_id": item.request.demand_id,
            "inventory_target_quantity": Decimal(2),
            "inventory_received_at_open": Decimal(0),
        },
    )
    with pytest.raises(InsufficientPrivilege, match="differs from the current store ledger"):
        item.tasks.open(
            item.ctx,
            DerivedTaskRequest("F07", "입고 배정", inventory_demand_id=item.request.demand_id),
            "forged-goal",
        )
    assert (
        item.env["admin"]
        .execute(
            "SELECT count(*) n FROM agent_manager_derived_tasks",
        )
        .fetchone()["n"]
        == 0
    )


def test_unscoped_inventory_task_stays_read_only_even_with_a_write_grant(inventory):
    item = inventory
    write_policy(item.env, "F07", allowed=("accept_inventory_work", ACTION))
    task = item.tasks.open(item.ctx, DerivedTaskRequest("F07", "재고 점검"), "read-stock")
    ctx = child_context(item, task)
    assert item.service.apportion(ctx, item.request, "unscoped")["reason"] == "case_scope_read_only"


def test_intake_permission_alone_cannot_assign_stock_and_revocation_takes_effect(inventory):
    item = inventory
    ctx = operational(item)
    assert item.service.apportion(ctx, item.request, "intake-only")["reason"] == "not_delegated"
    write_policy(item.env, "F07", version=2, allowed=("accept_inventory_work", ACTION))
    write_policy(
        item.env, "F07", version=3, allowed=("accept_inventory_work",), forbidden=(ACTION,)
    )
    assert item.service.apportion(ctx, item.request, "revoked")["reason"] == "prohibited"
    assert (
        item.env["admin"]
        .execute("SELECT count(*) n FROM inventory_supply_apportionments")
        .fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("field", ["lease_owner", "run_version"])
def test_stale_claim_cannot_write(inventory, field):
    item = inventory
    ctx = operational(item, allowed=(ACTION,))
    forged = replace(ctx, **{field: "old-worker" if field == "lease_owner" else 999})
    with pytest.raises((PermissionDenied, VersionUnavailable)):
        item.service.apportion(forged, item.request, "stale-claim")


@pytest.mark.parametrize("fault", ["policy", "revoked", "lease", "version"])
def test_database_rejects_forged_policy_proof_and_a_revoked_native_run(inventory, fault):
    item = inventory
    ctx = operational(item, allowed=(ACTION,))
    if fault == "revoked":
        write_policy(item.env, "F07", version=2, allowed=("accept_inventory_work",))
    access = item.env["access"]
    reason = (
        "current delegation evidence"
        if fault in {"policy", "revoked"}
        else "exact current service lease"
    )
    with pytest.raises(InsufficientPrivilege, match=reason):
        with item.sources.session(access, item.store) as cur:
            policy = PostgresDelegationPolicyRepository.compile_for_effect_from_cursor(
                cur,
                tenant_id=access.tenant_id,
                store_id=item.store,
                feature_id="F07",
                now=datetime.now(UTC),
            )
            apportion_received_stock(
                cur,
                LedgerWriter(access.tenant_id, item.store, access.actor_id, ctx.identity.run_id),
                demand_id=item.request.demand_id,
                source_receipt_id=item.request.source_receipt_id,
                quantity=Decimal(7),
                unit="kg",
                idempotency_key="bypass-attempt",
                authority=InventoryApportionmentAuthority(
                    ctx.identity.authority_context["manager_case_id"],
                    999 if fault == "version" else ctx.run_version,
                    "stale-worker" if fault == "lease" else ctx.lease_owner,
                    "bypass",
                    ("delegation-policy:" + str(uuid4()) + ":v1",)
                    if fault == "policy"
                    else policy.policy_refs,
                    policy.compiled_authorization_digest,
                ),
            )
    assert (
        item.env["admin"]
        .execute("SELECT count(*) n FROM inventory_supply_apportionments")
        .fetchone()["n"]
        == 0
    )
