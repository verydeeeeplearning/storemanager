"""A fulfilled native task can finish once without another stock assignment or owner command."""

from types import SimpleNamespace

import pytest
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_inventory import APPORTION_RECEIVED_STOCK_ACTION
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks
from src.infrastructure.persistence.manager_inventory import PostgresManagerInventory
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_inventory_task_activation_pg import inventory_task as inventory_task
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_inventory_apportion_pg import seed_inventory
from test.integration.test_standing_acceptance_pg import write_policy

pytestmark = pytest.mark.integration


@pytest.fixture
def unfinished(inventory_task):
    item = inventory_task
    tasks = PostgresManagerDerivedTasks(
        item.sources,
        item.wakeups._runs,
        retention_policy_ref="retention:completion-recovery",
        retention_seconds=86400,
        salt_version="inventory-goal-v1",
        delegation=PostgresStandingDelegation(),
    )
    stock = seed_inventory(
        SimpleNamespace(
            env=item.env,
            store=item.env["conversation"].store_ids[0],
            tasks=tasks,
            sources=item.sources,
        )
    )
    write_policy(
        item.env,
        "F07",
        version=2,
        allowed=("accept_inventory_work", APPORTION_RECEIVED_STOCK_ACTION),
    )
    proposal = item.repository.propose(
        item.ctx,
        item.env["access"],
        declarations=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.TASK,
                "F07",
                "입고 수요를 채웁니다.",
                inventory_demand_id=stock.request.demand_id,
            ),
        ),
        goal_title=None,
        tool_call_id="completion-recovery-task",
    )
    [accepted] = proposal.acceptance.outcomes
    access = item.env["access"]
    [claim] = PostgresManagerWakeupClaims(item.env["app"], purpose=CASE_AGENT_FOLLOWUP).claim_due(
        access.tenant_id,
        owner="completion-worker",
        lease_seconds=120,
        limit=1,
        max_attempts=3,
    )
    opened = PostgresManagerAgentCaseWakeups(
        item.sources, item.wakeups._runs, ledger=item.ledger
    ).ensure_due(
        claim,
        owner="completion-worker",
        salt_version="manager-routing-v1",
    )
    context = claimed_context(
        item.env, opened.run_id, GucTenantScope(access.tenant_id, access.actor_id, access.role)
    )
    item.accepted, item.context, item.stock, item.inventory = (
        accepted,
        context,
        stock,
        PostgresManagerInventory(tasks),
    )
    return item


def finish_write(item, *, record=True, terminal=True):
    result = item.inventory.apportion(item.context, item.stock.request, "native-write")
    assert result["fulfilled"]
    if record:
        item.followups.record_result(
            item.context,
            item.accepted.case_id,
            "기존 입고를 배정해 필요 수량을 채웠습니다.",
            "native-result",
        )
    if terminal:
        item.env["admin"].execute(
            "UPDATE graph_runs SET status='completed' WHERE run_id=%s",
            (item.context.identity.run_id,),
        )


def test_recovery_finishes_existing_ledger_once_without_repeating_effect(unfinished):
    item = unfinished
    finish_write(item)
    access = item.env["access"]
    original = item.env["admin"].execute("SELECT * FROM inventory_supply_apportionments").fetchall()
    assert item.followups.activate_pending_checks(access.tenant_id) == (
        (item.accepted.snapshot_id, "registered"),
    )
    assert item.followups.activate_pending_checks(access.tenant_id) == ()
    promises = (
        item.env["admin"]
        .execute("SELECT * FROM agent_wakeup_commitments ORDER BY created_at")
        .fetchall()
    )
    assert len(promises) == 2
    assert promises[0]["status"] == "superseded"
    assert promises[1]["source_ref"] == (
        f"manager-inventory-completion-recovery:{item.accepted.snapshot_id}"
    )
    assert promises[1]["reason_code"] == "inventory_completion_recovery"
    [claim] = PostgresManagerWakeupClaims(item.env["app"], purpose=CASE_AGENT_FOLLOWUP).claim_due(
        access.tenant_id,
        owner="completion-recovery-worker",
        lease_seconds=120,
        limit=1,
        max_attempts=3,
    )
    opened = PostgresManagerAgentCaseWakeups(
        item.sources, item.wakeups._runs, ledger=item.ledger
    ).ensure_due(
        claim,
        owner="completion-recovery-worker",
        salt_version="manager-routing-v1",
    )
    assert opened.run_id != item.context.identity.run_id
    context = claimed_context(
        item.env, opened.run_id, GucTenantScope(access.tenant_id, access.actor_id, access.role)
    )
    assert "inventory_completion_recovery" in item.sources.load_input(context)
    from src.infrastructure.persistence.manager_agent_operational_output import (
        PostgresManagerAgentOperationalOutput,
    )

    assert PostgresManagerAgentOperationalOutput(
        item.env["app"], sources=item.sources
    ).publish_final(context, "기존 입고 배정과 수요 충족을 다시 확인했습니다.", "recovered-result")
    assert (
        item.followups.complete_case(
            context, item.accepted.case_id, "complete-recovered-task"
        ).lifecycle.value
        == "resolved"
    )
    assert item.followups.activate_pending_checks(access.tenant_id) == ()
    assert (
        item.env["admin"].execute("SELECT * FROM inventory_supply_apportionments").fetchall()
        == original
    )


def test_inventory_tool_budget_uses_the_actual_store_case(unfinished):
    from dataclasses import replace
    from uuid import uuid4

    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
    from src.infrastructure.kernel.policy_hook import StaticToolRegistry
    from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider

    item, access = unfinished, unfinished.env["access"]
    item.env["admin"].execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models) VALUES (%s,100000,100,%s) ON CONFLICT(tenant_id) "
        "DO UPDATE SET allowed_models=excluded.allowed_models",
        (access.tenant_id, Jsonb([item.context.identity.model_name])),
    )
    provider = PostgresPolicyProvider(item.env["app"], registry=StaticToolRegistry(specs={}))
    with item.env["app"]() as conn, conn.transaction():
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            snapshot = provider.snapshot_from_cursor(cur, item.context.identity, capability="mgr01")
            assert snapshot.autonomy_limits["max_tool_calls"] == 12
            other_store = provider.snapshot_from_cursor(
                cur, replace(item.context.identity, store_id=str(uuid4())), capability="mgr01"
            )
            assert other_store.autonomy_limits["max_tool_calls"] == 8
            missing_case = provider.snapshot_from_cursor(
                cur,
                replace(
                    item.context.identity,
                    authority_context={
                        **item.context.identity.authority_context,
                        "manager_case_id": str(uuid4()),
                    },
                ),
                capability="mgr01",
            )
            assert missing_case.autonomy_limits["max_tool_calls"] == 8


@pytest.mark.parametrize(
    "blocked",
    [
        "live_run",
        "other_live_run",
        "no_result",
        "partial",
        "takeover",
        "membership",
    ],
)
def test_recovery_never_reopens_stopped_or_unverified_work(unfinished, blocked):
    item = unfinished
    if blocked == "partial":
        from dataclasses import replace
        from decimal import Decimal

        partial = replace(item.stock.request, quantity=Decimal("1"))
        assert not item.inventory.apportion(item.context, partial, "partial-write")["fulfilled"]
        item.followups.record_result(
            item.context,
            item.accepted.case_id,
            "아직 수요를 다 채우지 못했습니다.",
            "partial-result",
        )
        item.env["admin"].execute(
            "UPDATE graph_runs SET status='completed' WHERE run_id=%s",
            (item.context.identity.run_id,),
        )
    else:
        finish_write(item, record=blocked != "no_result", terminal=blocked != "live_run")
    if blocked == "other_live_run":
        from uuid import uuid4

        identity = item.context.identity
        with item.sources.session(item.env["access"], item.stock.store) as cur:
            # A different producer has already allocated this Case's next run.
            item.wakeups._runs._create_live_from_cursor(
                cur,
                tenant_id=identity.tenant_id,
                store_id=identity.store_id,
                run_id=str(uuid4()),
                actor_id=identity.actor_id,
                actor_role=identity.actor_role,
                session_id=identity.session_id,
                event_id="synthetic:competing-case-run",
                capability="mgr01",
                idempotency_key="synthetic:competing-case-run",
                salt_version="manager-routing-v1",
                auth_type=identity.auth_type,
                caller_actor_id=identity.caller_actor_id,
                authority_context=dict(identity.authority_context),
            )
    if blocked == "takeover":
        # A separate owner/agent stop must remain stopped even though the stock is fulfilled.
        # Reclaiming the old completed run to manufacture new tool authority is forbidden.
        from src.application.use_cases.product_actions import ProductIdentity
        from src.infrastructure.api.manager import PostgresManagerService

        access = item.env["access"]
        service = PostgresManagerService(item.env["app"])
        detail = service.case_detail(
            ProductIdentity(access.tenant_id, access.actor_id, access.role, item.stock.store),
            item.accepted.case_id,
        )
        from datetime import UTC, datetime

        from src.infrastructure.api.manager_contracts import CaseMutationDTO

        service.control_case(
            ProductIdentity(access.tenant_id, access.actor_id, access.role, item.stock.store),
            item.accepted.case_id,
            command="stop",
            mutation=CaseMutationDTO(
                expected_case_version=detail.case.version,
                idempotency_key="owner-stop-recovery",
                actor_intent="이 업무를 중지합니다.",
                client_observed_at=datetime.now(UTC),
            ),
        )
    elif blocked == "membership":
        item.env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (item.env["access"].actor_id,),
        )
    assert item.followups.activate_pending_checks(item.env["access"].tenant_id) == ()
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM agent_wakeup_commitments").fetchone()["n"]
        == 1
    )


def test_recovery_schedule_failure_rolls_back_case_and_original_promise(unfinished, monkeypatch):
    item = unfinished
    finish_write(item)
    before = item.env["admin"].execute("SELECT * FROM manager_cases").fetchall()

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic recovery schedule failure")

    monkeypatch.setattr(item.ledger, "_schedule_case", fail)
    with pytest.raises(RuntimeError, match="recovery schedule failure"):
        item.followups.activate_pending_checks(item.env["access"].tenant_id)
    assert item.env["admin"].execute("SELECT * FROM manager_cases").fetchall() == before
    [promise] = item.env["admin"].execute("SELECT status FROM agent_wakeup_commitments").fetchall()
    assert promise["status"] == "active"


def test_competing_recovery_passes_schedule_one_followup(unfinished):
    from concurrent.futures import ThreadPoolExecutor

    item = unfinished
    finish_write(item)
    before = (
        item.env["admin"]
        .execute("SELECT version FROM manager_cases WHERE case_id=%s", (item.accepted.case_id,))
        .fetchone()["version"]
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = tuple(
            pool.map(
                lambda _: item.followups.activate_pending_checks(item.env["access"].tenant_id),
                range(2),
            )
        )
    assert any(outcomes)
    assert (
        item.env["admin"]
        .execute("SELECT version FROM manager_cases WHERE case_id=%s", (item.accepted.case_id,))
        .fetchone()["version"]
        == before + 1
    )
    assert (
        item.env["admin"]
        .execute(
            "SELECT count(*) n FROM agent_wakeup_commitments "
            "WHERE source_ref LIKE 'manager-inventory-completion-recovery:%%'"
        )
        .fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize("verified_result", [False, True])
def test_sql_rejects_scheduling_without_fulfilled_result(unfinished, verified_result):
    from dataclasses import replace
    from datetime import timedelta
    from decimal import Decimal
    from uuid import uuid4

    from psycopg.errors import InsufficientPrivilege
    from src.domain.entities.manager_case import reschedule_manager_case_recheck
    from src.infrastructure.persistence.wakeup_claim_repository import db_now

    item, access = unfinished, unfinished.env["access"]
    if verified_result:
        partial = replace(item.stock.request, quantity=Decimal("1"))
        assert not item.inventory.apportion(item.context, partial, "partial-write")["fulfilled"]
        item.followups.record_result(
            item.context, item.accepted.case_id, "부분 입고만 확인했습니다.", "partial-result"
        )
        item.env["admin"].execute(
            "UPDATE graph_runs SET status='completed' WHERE run_id=%s",
            (item.context.identity.run_id,),
        )
    else:
        finish_write(item, record=False)
    before = item.env["admin"].execute("SELECT * FROM manager_cases").fetchall()
    with pytest.raises(InsufficientPrivilege, match="exact accepted work"):
        with item.sources.session(access, item.stock.store) as cur:
            case = item.followups._cases.lock_in_transaction(
                cur,
                item.accepted.case_id,
                GucTenantScope(access.tenant_id),
                store_id=item.stock.store,
            )
            now = db_now(cur)
            source = f"manager-inventory-completion-recovery:{item.accepted.snapshot_id}"
            due = now + timedelta(microseconds=1)
            change = reschedule_manager_case_recheck(
                case=case,
                expected_tenant_id=access.tenant_id,
                expected_store_id=item.stock.store,
                next_check_at=due,
                run_ref=f"manager-run:{item.context.identity.run_id}",
                evidence_ref=source,
                event_id=str(uuid4()),
                idempotency_key=source,
                occurred_at=now,
            )
            case = item.followups._cases.compare_and_set_in_transaction(
                cur,
                change,
                case.version,
                GucTenantScope(access.tenant_id),
                store_id=item.stock.store,
            )
            item.ledger._schedule_case(
                cur,
                case,
                purpose=CASE_AGENT_FOLLOWUP,
                due_at=due,
                source_ref=source,
                reason_code="inventory_completion_recovery",
                created_by=access.actor_id,
                now=now,
            )
    assert item.env["admin"].execute("SELECT * FROM manager_cases").fetchall() == before
