"""Accepted native CHECK -> due promise -> claimed run -> actual graph `ask_owner`.

The followup PG tests call the `ask_owner` adapter directly with a test-resolved context.
The browser runs the same tool through the real outer runtime and LangGraph driver, and that
path failed the receipt commit trigger. This file drives the actual graph so the tool, the
runtime-owned run version/lease and the trigger meet in one transaction.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import sleep

import pytest
from psycopg.rows import dict_row
from src.application.use_cases.manager_agent_action_choices import ManagerAgentActionChoices
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import ManagerIntentReview
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.domain.interfaces.ports import ModelToolCall
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.manager_agent_action_choices import (
    PostgresManagerAgentActionChoices,
)
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import drive, gateway_for
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


# The real tick worker drives a claimed mgr01 agent run while it is still `created`
# (lease held, no status CAS). The `running` variant mirrors the other graph tests.
@pytest.mark.parametrize("advance_to_running", [False, True])
def test_scheduled_native_check_question_commits_through_the_actual_graph(
    production, advance_to_running
):
    services, _, _, resolver, tracer, _, value = production
    admin, app, access = value["admin"], value["app"], value["access"]
    tenant, store = access.tenant_id, value["conversation"].store_ids[0]
    due = datetime.now(UTC) + timedelta(seconds=15)
    proposal, _ = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "grant-read"),)),
            (
                "",
                (
                    ModelToolCall(
                        "manager_propose_intents",
                        {
                            "items": [
                                {
                                    "kind": "check",
                                    "feature_id": "F06",
                                    "work_summary": "기준이 충돌하면 점주에게 묻습니다.",
                                    "due_at": due.isoformat(),
                                    "schedule": None,
                                    "completion_conditions": [],
                                }
                            ],
                            "goal_title": None,
                        },
                        "draft-check",
                    ),
                ),
            ),
            ("", (ModelToolCall("manager_answer", {"text": "확인 초안입니다."}, "answer"),)),
            ("확인 초안입니다.", ()),
        ],
    )
    assert drive(production, proposal).termination_reason == "completed"
    identity = ProductIdentity(tenant, access.actor_id, "owner")
    [review] = services.intents.review_drafts(identity, value["message"].message_id)
    draft = review.draft
    receipt = services.intents.confirm(
        identity,
        (
            ManagerIntentReview(
                draft.intent_id,
                draft.version,
                draft.version,
                intent_preview_hash(draft),
                draft.payload.target_refs,
            ),
        ),
        idempotency_key="accept-scheduled-check",
    )
    case_id = receipt.outcomes[0].case_id
    operational = PostgresManagerAgentOperationalSources(app, access_resolver=services.access)
    cases = PostgresManagerCaseRepository(app)
    ledger = PostgresWakeupLedger(app)
    followups = PostgresManagerAgentFollowups(
        app,
        operational_sources=operational,
        cases=cases,
        ledger=ledger,
        work_sources=services.sources,
        retention_policy_ref="retention:scheduled-question-graph",
        retention_seconds=86400,
    )
    owner_scope = GucTenantScope(tenant, access.actor_id, access.role)
    active = admin.execute(
        "SELECT count(*) n FROM agent_wakeup_commitments WHERE subject_id=%s "
        "AND purpose=%s AND status='active'",
        (case_id, CASE_AGENT_FOLLOWUP),
    ).fetchone()["n"]
    if active == 0:
        with app() as conn, conn.transaction():
            owner_scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                followups.activate_accepted_check_in_transaction(
                    cur, snapshot_id=receipt.outcomes[0].snapshot_id, access=access
                )
    sleep(max(0.0, (due - datetime.now(UTC)).total_seconds()) + 0.05)
    [claim] = PostgresManagerWakeupClaims(app, purpose=CASE_AGENT_FOLLOWUP).claim_due(
        tenant, owner="due-worker", lease_seconds=120, limit=1, max_attempts=3
    )
    native = PostgresManagerAgentCaseWakeups(operational, services.wakeups._runs, ledger=ledger)
    allocated = native.ensure_due(claim, owner="due-worker", salt_version="manager-routing-v1")
    selected = allocated.wakeup.acting_for_actor_id
    scope = GucTenantScope(tenant, selected, allocated.wakeup.acting_for_role)
    [claimed] = PostgresRunQueue(app, lease_seconds=900).claim_due("scheduled-question", scope)
    assert claimed.run_id == allocated.run_id
    if advance_to_running:
        store_state = PostgresRunStateStore(app)
        state = store_state.load(claimed.run_id, scope)
        for target in ("context_loading", "planning", "running"):
            state = store_state.compare_and_set(state, target, scope)
        claimed = replace(claimed, status=state.status, run_version=state.run_version)
    context = resolver.resolve(
        claimed.run_id, scope, lease_owner=claimed.lease_owner, run_version=claimed.run_version
    )
    assert context.identity.authority_context["manager_wakeup_kind"] == "scheduled"
    services = replace(
        services,
        operational_sources=operational,
        followups=followups,
        case_wakeups=native,
        output=PostgresManagerAgentOperationalOutput(app, sources=operational),
        action_choices=ManagerAgentActionChoices(
            PostgresManagerAgentActionChoices(app, followups=followups)
        ),
    )
    scheduled = services, claimed, scope, resolver, tracer, context, value
    question = "기존 기준과 새 지시가 충돌합니다. 어느 기준으로 진행할까요?"
    gateway, calls = gateway_for(
        scheduled,
        [
            (
                "",
                (
                    ModelToolCall(
                        "ask_owner",
                        {"question": question, "conflicting_instructions": True},
                        "scheduled-question",
                    ),
                ),
            ),
        ],
    )
    outcome = drive(scheduled, gateway)
    assert len(calls) == 1
    assert outcome.done, outcome
    [record] = admin.execute(
        "SELECT action,terminal FROM agent_manager_case_tool_receipts WHERE run_id=%s",
        (claimed.run_id,),
    ).fetchall()
    assert record["action"] == "ask_owner" and record["terminal"]
    case = cases.load(case_id, owner_scope, store_id=store)
    assert case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
    [pending] = followups.pending_questions(access, store_id=store)
    assert pending.case_id == case_id
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_wakeup_commitments WHERE subject_id=%s "
            "AND status='active'",
            (case_id,),
        ).fetchone()["n"]
        == 0
    )
    assert admin.execute("SELECT count(*) n FROM approval_requests").fetchone()["n"] == 0
