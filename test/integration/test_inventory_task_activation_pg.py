"""Accepted inventory TASK starts through the existing due worker and can recover once."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_inventory import APPORTION_RECEIVED_STOCK_ACTION
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.infrastructure.persistence.autonomous_manager_intents import (
    PostgresAutonomousManagerIntents,
)
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_standing_acceptance_pg import write_policy

pytestmark = pytest.mark.integration


def test_sql_rejects_a_lowered_accepted_inventory_goal(inventory_task, monkeypatch):
    from psycopg.errors import InsufficientPrivilege
    from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks

    from test.integration.test_manager_inventory_apportion_pg import seed_inventory

    item = inventory_task
    tasks = PostgresManagerDerivedTasks(
        item.sources,
        item.wakeups._runs,
        retention_policy_ref="retention:typed-inventory",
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
    original = item.repository._draft

    def forged(*args, **kwargs):
        draft = original(*args, **kwargs)
        arguments = dict(draft.payload.tool_arguments)
        arguments["inventory_objective"] = {
            **arguments["inventory_objective"],
            "inventory_target_quantity": "2",
        }
        return replace(draft, payload=replace(draft.payload, tool_arguments=arguments))

    monkeypatch.setattr(item.repository, "_draft", forged)
    with pytest.raises(InsufficientPrivilege, match="differs from the current store ledger"):
        item.repository.propose(
            item.ctx,
            item.env["access"],
            declarations=(
                AutonomousIntentDeclaration(
                    AutonomousIntentKind.TASK,
                    "F07",
                    "입고 수요 충족",
                    inventory_demand_id=stock.request.demand_id,
                ),
            ),
            goal_title=None,
            tool_call_id="forged-inventory-objective",
        )
    assert (
        item.env["admin"]
        .execute(
            "SELECT count(*) n FROM agent_accepted_intent_snapshots",
        )
        .fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("write_granted", [True, False])
def test_accepted_inventory_target_uses_its_own_scope_and_ledger_completion(
    inventory_task,
    write_granted,
    monkeypatch,
):
    from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks
    from src.infrastructure.persistence.manager_inventory import PostgresManagerInventory

    from test.integration.test_manager_inventory_apportion_pg import seed_inventory

    item = inventory_task
    tasks = PostgresManagerDerivedTasks(
        item.sources,
        item.wakeups._runs,
        retention_policy_ref="retention:typed-inventory",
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
        allowed=("accept_inventory_work", APPORTION_RECEIVED_STOCK_ACTION)
        if write_granted
        else ("accept_inventory_work",),
    )
    proposal = item.repository.propose(
        item.ctx,
        item.env["access"],
        declarations=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.TASK,
                "F07",
                "이 수요의 필요 입고량을 채웁니다.",
                inventory_demand_id=stock.request.demand_id,
            ),
        ),
        goal_title="필요 입고 충족",
        tool_call_id="typed-inventory-task",
    )
    [accepted] = proposal.acceptance.outcomes
    assert not proposal.drafts[0].payload.completion_contract.human_attestation_required
    assert (
        proposal.drafts[0].payload.tool_arguments["inventory_objective"][
            "inventory_target_quantity"
        ]
        == "7"
    )
    access = item.env["access"]
    [claim] = PostgresManagerWakeupClaims(item.env["app"], purpose=CASE_AGENT_FOLLOWUP).claim_due(
        access.tenant_id,
        owner="inventory-task-worker",
        lease_seconds=120,
        limit=1,
        max_attempts=3,
    )
    opened = PostgresManagerAgentCaseWakeups(
        item.sources,
        item.wakeups._runs,
        ledger=item.ledger,
    ).ensure_due(claim, owner="inventory-task-worker", salt_version="manager-routing-v1")
    context = claimed_context(
        item.env,
        opened.run_id,
        GucTenantScope(access.tenant_id, access.actor_id, access.role),
    )
    source = item.sources.load_input(context)
    assert stock.request.demand_id in source and "inventory_objective" in source
    from psycopg.errors import InsufficientPrivilege
    from src.domain.entities.manager_case import CompletionEvidence
    from src.domain.errors import IllegalTransition
    from src.infrastructure.persistence import manager_inventory_goals

    with pytest.raises(IllegalTransition, match="inventory_target_received"):
        item.followups.complete_case(context, accepted.case_id, "too-early")
    with monkeypatch.context() as patch:
        patch.setattr(
            manager_inventory_goals,
            "verify_accepted_inventory_goal",
            lambda *a, **kw: (
                CompletionEvidence(facts=frozenset({"inventory_target_received"})),
                ("forged:inventory-completion",),
            ),
        )
        with pytest.raises(InsufficientPrivilege, match="has not been fulfilled"):
            item.followups.complete_case(context, accepted.case_id, "forged-early")
    result = PostgresManagerInventory(tasks).apportion(context, stock.request, "assign-target")
    if not write_granted:
        assert result["reason"] == "not_delegated"
        write_policy(
            item.env,
            "F07",
            version=3,
            allowed=("accept_inventory_work", APPORTION_RECEIVED_STOCK_ACTION),
        )
        assert (
            PostgresManagerInventory(tasks).apportion(
                context,
                stock.request,
                "later-grant",
            )["reason"]
            == "case_scope_read_only"
        )
        return
    assert result["outcome"] == "apportioned" and result["fulfilled"]
    recorded = item.followups.record_result(
        context, accepted.case_id, "입고 수요를 충족했습니다.", "record-target"
    )
    assert recorded.effect_capability.value == "INTERNAL_WRITE"
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.manager import PostgresManagerService
    from src.infrastructure.persistence.manager_agent_operational_output import (
        PostgresManagerAgentOperationalOutput,
    )
    from src.infrastructure.persistence.manager_operational_results import (
        PostgresManagerOperationalResults,
    )

    body = "기록된 입고 7kg으로 수요를 충족했습니다. 품절·폐기 효과는 확인 전입니다."
    assert PostgresManagerAgentOperationalOutput(
        item.env["app"], sources=item.sources
    ).publish_final(
        context,
        body,
        "publish-target",
    )
    completed = item.followups.complete_case(context, accepted.case_id, "complete-target")
    assert completed.lifecycle.value == "resolved"
    service = PostgresManagerService(
        item.env["app"],
        operational_results=PostgresManagerOperationalResults(item.env["app"]),
    )
    detail = service.case_detail(
        ProductIdentity(access.tenant_id, access.actor_id, access.role, stock.store),
        accepted.case_id,
    )
    assert detail.state == "resolved"
    assert detail.operational_result is not None and detail.operational_result.body == body
    assert (
        item.env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_derived_tasks")
        .fetchone()["n"]
        == 0
    )


@pytest.fixture
def inventory_task(proposed_env):
    original, ctx, value, _, cases = proposed_env
    sources = PostgresManagerAgentOperationalSources(
        value["app"], access_resolver=PostgresManagerConversationAccess(value["app"])
    )
    ledger = PostgresWakeupLedger(value["app"])
    followups = PostgresManagerAgentFollowups(
        value["app"],
        operational_sources=sources,
        cases=cases,
        ledger=ledger,
        work_sources=original._sources,
        retention_policy_ref="retention:inventory-task-test",
        retention_seconds=86400,
    )

    def activation(cur, snapshot_id, access):
        return followups.activate_accepted_check_in_transaction(
            cur, snapshot_id=snapshot_id, access=access
        )

    repository = PostgresAutonomousManagerIntents(
        original._wakeups,
        sources=original._sources,
        cases=cases,
        current_policy=original._policy,
        retention_policy_ref="retention:inventory-task-test",
        retention_seconds=14 * 86400,
        standing_delegation=PostgresStandingDelegation(),
        accepted_check_activation=activation,
    )
    write_policy(value, "F07", allowed=("accept_inventory_work",))
    return SimpleNamespace(
        repository=repository,
        ctx=ctx,
        env=value,
        followups=followups,
        sources=sources,
        ledger=ledger,
        wakeups=original._wakeups,
    )


def propose(item):
    return item.repository.propose(
        item.ctx,
        item.env["access"],
        declarations=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.TASK,
                "F07",
                "기록된 필요 입고량을 확인하고 배정 업무를 이어갑니다.",
            ),
        ),
        goal_title="필요 입고 처리",
        tool_call_id="inventory-task",
    )


def test_standing_inventory_task_is_due_once_without_another_owner_command(inventory_task):
    item = inventory_task
    proposal = propose(item)
    assert proposal.acceptance is not None
    [accepted] = proposal.acceptance.outcomes
    promises = (
        item.env["admin"]
        .execute(
            "SELECT * FROM agent_wakeup_commitments WHERE subject_id=%s AND purpose=%s",
            (accepted.case_id, CASE_AGENT_FOLLOWUP),
        )
        .fetchall()
    )
    assert len(promises) == 1
    [promise] = promises
    snapshot = (
        item.env["admin"]
        .execute(
            "SELECT accepted_at,acceptance_basis FROM agent_accepted_intent_snapshots "
            "WHERE snapshot_id=%s",
            (accepted.snapshot_id,),
        )
        .fetchone()
    )
    assert snapshot["acceptance_basis"] == "standing_delegation"
    assert promise["source_ref"] == f"manager-agent-accepted-task:{accepted.snapshot_id}"
    assert promise["due_at"] == snapshot["accepted_at"] + timedelta(microseconds=1)
    assert promise["reason_code"] == "accepted_task"
    assert propose(item) == proposal
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM approval_requests").fetchone()["n"] == 0
    )
    access = item.env["access"]
    [claim] = PostgresManagerWakeupClaims(item.env["app"], purpose=CASE_AGENT_FOLLOWUP).claim_due(
        access.tenant_id, owner="inventory-task-worker", lease_seconds=120, limit=1, max_attempts=3
    )
    opened = PostgresManagerAgentCaseWakeups(
        item.sources, item.wakeups._runs, ledger=item.ledger
    ).ensure_due(claim, owner="inventory-task-worker", salt_version="manager-routing-v1")
    context = claimed_context(
        item.env, opened.run_id, GucTenantScope(access.tenant_id, access.actor_id, access.role)
    )
    item.sources.assert_current(context)
    assert context.identity.authority_context["manager_case_id"] == accepted.case_id


def test_recovery_finds_the_same_accepted_inventory_task_without_fabricating_a_check(
    inventory_task,
):
    item = inventory_task
    item.repository._accepted_check_activation = None  # crash/old worker boundary before activation
    proposal = propose(item)
    [accepted] = proposal.acceptance.outcomes
    assert item.followups.activate_pending_checks(item.env["access"].tenant_id) == (
        (accepted.snapshot_id, "registered"),
    )
    assert item.followups.activate_pending_checks(item.env["access"].tenant_id) == ()
    [promise] = (
        item.env["admin"].execute("SELECT source_ref FROM agent_wakeup_commitments").fetchall()
    )
    assert promise["source_ref"].startswith("manager-agent-accepted-task:")


def test_start_failure_rolls_back_acceptance_case_and_its_wakeup(inventory_task, monkeypatch):
    item = inventory_task

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic scheduling failure")

    monkeypatch.setattr(item.ledger, "_schedule_case", fail)
    with pytest.raises(RuntimeError, match="synthetic scheduling failure"):
        propose(item)
    for table in (
        "agent_accepted_intent_snapshots",
        "manager_cases",
        "agent_wakeup_commitments",
        "agent_intent_commands",
        "agent_intent_drafts",
    ):
        assert item.env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


def test_recovery_cannot_replace_a_revoked_original_owner(inventory_task):
    item = inventory_task
    item.repository._accepted_check_activation = None
    assert propose(item).acceptance is not None
    item.env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (item.env["access"].tenant_id, item.env["access"].actor_id),
    )
    assert item.followups.activate_pending_checks(item.env["access"].tenant_id) == ()
    count = item.env["admin"].execute("SELECT count(*) n FROM agent_wakeup_commitments").fetchone()
    assert count["n"] == 0
