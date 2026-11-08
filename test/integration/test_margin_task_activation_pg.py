"""Regression from the live avatar acceptance: accepted F05 stopped at DETECTED."""

from datetime import timedelta

import pytest
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_inventory_task_activation_pg import inventory_task as inventory_task
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_standing_acceptance_pg import write_policy

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("recover", [False, True])
def test_accepted_margin_task_starts_once_from_its_existing_signed_command(inventory_task, recover):
    item = inventory_task
    write_policy(item.env, "F05", allowed=("accept_margin_work",))
    if recover:
        item.repository._accepted_check_activation = None
    proposal = item.repository.propose(
        item.ctx,
        item.env["access"],
        declarations=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.TASK,
                "F05",
                "기록된 매출과 원가의 마진을 점검하고 결과를 저장합니다.",
            ),
        ),
        goal_title="마진 점검",
        tool_call_id="margin-task-activation",
    )
    assert proposal.acceptance is not None
    [accepted] = proposal.acceptance.outcomes
    access = item.env["access"]
    if recover:
        assert item.followups.activate_pending_checks(access.tenant_id) == (
            (accepted.snapshot_id, "registered"),
        )
    assert item.followups.activate_pending_checks(access.tenant_id) == ()
    rows = (
        item.env["admin"]
        .execute(
            "SELECT w.*,s.accepted_at FROM agent_wakeup_commitments w "
            "JOIN agent_accepted_intent_snapshots s ON s.case_id=w.subject_id "
            "AND s.tenant_id=w.tenant_id WHERE w.subject_id=%s",
            (accepted.case_id,),
        )
        .fetchall()
    )
    assert len(rows) == 1
    assert rows[0]["due_at"] == rows[0]["accepted_at"] + timedelta(microseconds=1)
    assert rows[0]["source_ref"] == f"manager-agent-accepted-task:{accepted.snapshot_id}"
    [claim] = PostgresManagerWakeupClaims(item.env["app"], purpose=CASE_AGENT_FOLLOWUP).claim_due(
        access.tenant_id, owner="margin-worker", lease_seconds=120, limit=1, max_attempts=3
    )
    opened = PostgresManagerAgentCaseWakeups(
        item.sources, item.wakeups._runs, ledger=item.ledger
    ).ensure_due(claim, owner="margin-worker", salt_version="manager-routing-v1")
    context = claimed_context(
        item.env, opened.run_id, GucTenantScope(access.tenant_id, access.actor_id, access.role)
    )
    item.sources.assert_current(context)
    assert context.identity.authority_context["manager_case_id"] == accepted.case_id
    assert item.env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0
