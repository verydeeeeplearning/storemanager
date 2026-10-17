"""Accepted native responsibility -> real due pass -> round Case/run -> actual LangGraph driver.

Real pieces: the proposal and its human confirmation through the production graph, the parent
adoption hook, the composition's own due pass (`build_native_due_pass`: backlog adoption, followup
promises, repeating-round promises), the run queue claim, the operational current guards and the
tool/output triggers. The model is a fixed transcript, so this is wiring evidence, not quality.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep

import pytest
from src.application.use_cases.manager_agent_action_choices import ManagerAgentActionChoices
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import ManagerIntentReview
from src.domain.interfaces.ports import ModelToolCall
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.composition.manager_agent import build_native_due_pass
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.manager_agent_action_choices import (
    PostgresManagerAgentActionChoices,
)
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_due_attention import (
    PostgresManagerAgentDueAttention,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_native_responsibilities import (
    PostgresManagerNativeResponsibilities,
)
from src.infrastructure.persistence.manager_native_rounds import PostgresManagerNativeRounds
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

REVIEW_BODY = "이번 회차 지원사업 확인 결과입니다. 준비 상태는 확인되지 않았습니다."


def native_services(production):
    """The production services plus the native operational, followup and round owners."""
    services, _, _, _, _, _, value = production
    app = value["app"]
    operational = PostgresManagerAgentOperationalSources(app, access_resolver=services.access)
    cases = PostgresManagerCaseRepository(app)
    ledger = PostgresWakeupLedger(app)
    followups = PostgresManagerAgentFollowups(
        app,
        operational_sources=operational,
        cases=cases,
        ledger=ledger,
        work_sources=services.sources,
        retention_policy_ref="retention:native-round-graph",
        retention_seconds=14 * 86400,
    )
    case_wakeups = PostgresManagerAgentCaseWakeups(
        operational, services.wakeups._runs, ledger=ledger
    )
    responsibilities = PostgresManagerNativeResponsibilities(
        app, operational_sources=operational, ledger=ledger
    )
    # The acceptance transaction adopts the parent exactly as the composition hook does.
    services.intents._repository._accepted_check_activation = lambda cur, snapshot_id, access: (
        responsibilities.adopt_in_transaction(cur, snapshot_id=snapshot_id, access=access)
    )
    return replace(
        services,
        operational_sources=operational,
        followups=followups,
        case_wakeups=case_wakeups,
        case_claims=PostgresManagerWakeupClaims(app, purpose="case_agent_followup"),
        due_attention=PostgresManagerAgentDueAttention(
            case_wakeups, canonical_handover=followups.handover_due_in_transaction
        ),
        output=PostgresManagerAgentOperationalOutput(app, sources=operational),
        action_choices=ManagerAgentActionChoices(
            PostgresManagerAgentActionChoices(app, followups=followups)
        ),
        native_responsibilities=responsibilities,
        native_rounds=PostgresManagerNativeRounds(
            operational, services.wakeups._runs, ledger=ledger
        ),
        native_round_claims=PostgresManagerWakeupClaims(app, purpose="responsibility_round"),
    )


def accept_through_the_graph(production):
    services, _, _, _, _, _, value = production
    access = value["access"]
    now = datetime.now(UTC)
    schedule = {
        "starts_at": (now - timedelta(hours=1, minutes=10)).isoformat(),
        "ends_at": (now + timedelta(days=2)).isoformat(),
        "recurrence_seconds": 3600,
        "restart_mode": "latest_only",
    }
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
                                    "kind": "responsibility",
                                    "feature_id": "F06",
                                    "work_summary": "매시간 지원사업 준비 상태를 확인합니다.",
                                    "due_at": None,
                                    "schedule": schedule,
                                    "completion_conditions": [],
                                }
                            ],
                            "goal_title": None,
                        },
                        "draft-responsibility",
                    ),
                ),
            ),
            ("", (ModelToolCall("manager_answer", {"text": "반복 책임 초안입니다."}, "answer"),)),
            ("반복 책임 초안입니다.", ()),
        ],
    )
    assert drive(production, proposal).termination_reason == "completed"
    identity = ProductIdentity(access.tenant_id, access.actor_id, "owner")
    [review] = services.intents.review_drafts(identity, value["message"].message_id)
    draft = review.draft
    return services.intents.confirm(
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
        idempotency_key="accept-native-responsibility",
    )


def finish_the_proposal_run(production):
    """The proposal conversation's own run is finished through the canonical state CAS."""
    resolver, claimed, scope = production[3], production[1], production[2]
    state = resolver._run_store.load(claimed.run_id, scope)
    resolver._run_store.compare_and_set(state, "completed", scope)


def tick_the_round(production, services):
    value = production[-1]
    tenant = value["access"].tenant_id
    due_pass = build_native_due_pass(services, worker_id="tick-worker", salt_version="round-v1")
    deadline, report = monotonic() + 20, None
    while monotonic() < deadline:
        report = due_pass(tenant)
        if report.runs:
            break
        sleep(0.2)
    assert report is not None and report.runs == 1, report
    [wake] = (
        value["admin"]
        .execute(
            "SELECT run_id,acting_for_actor_id,acting_for_role FROM agent_manager_wakeups "
            "WHERE kind='responsibility_round'"
        )
        .fetchall()
    )
    scope = GucTenantScope(tenant, str(wake["acting_for_actor_id"]), wake["acting_for_role"])
    [claimed] = PostgresRunQueue(value["app"], lease_seconds=900).claim_due("round-graph", scope)
    assert str(claimed.run_id) == str(wake["run_id"])
    resolver = production[3]
    context = resolver.resolve(
        claimed.run_id, scope, lease_owner=claimed.lease_owner, run_version=claimed.run_version
    )
    assert context.identity.authority_context["manager_wakeup_kind"] == "responsibility_round"
    return report, (services, claimed, scope, resolver, production[4], context, value)


def test_accepted_responsibility_round_runs_the_actual_graph_to_a_private_result(production):
    value = production[-1]
    admin = value["admin"]
    services = native_services(production)  # installs the acceptance-transaction hook
    receipt = accept_through_the_graph(production)
    outcome = receipt.outcomes[0]
    finish_the_proposal_run(production)
    # Acceptance by the graph's own confirm path already adopted the parent in its transaction.
    assert len(admin.execute("SELECT * FROM agent_manager_native_responsibilities").fetchall()) == 1
    report, round_run = tick_the_round(production, services)
    claimed, context = round_run[1], round_run[5]
    [round_row] = admin.execute("SELECT * FROM agent_manager_native_rounds").fetchall()
    child_id = str(round_row["child_case_id"])
    assert child_id != outcome.case_id
    gateway, calls = gateway_for(
        round_run,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "round-read"),)),
            ("", (ModelToolCall("record_result", {"summary": REVIEW_BODY}, "round-record"),)),
            ("", (ModelToolCall("manager_answer", {"text": REVIEW_BODY}, "round-answer"),)),
            (REVIEW_BODY, ()),
        ],
    )
    done = drive(round_run, gateway)
    assert done.done and done.termination_reason == "completed"
    assert len(calls) == 4
    system = "\n".join(
        str(message.get("content", ""))
        for message in gateway.requests[0].raw_payload["messages"]
        if message.get("role") == "system"
    )
    assert '"input_kind": "responsibility_round"' in system
    assert f'"business_date": "{round_row["business_date"]}"' in system
    assert child_id in system
    [receipt_row] = admin.execute(
        "SELECT action,terminal,case_id FROM agent_manager_case_tool_receipts WHERE run_id=%s",
        (claimed.run_id,),
    ).fetchall()
    assert receipt_row["action"] == "record_result" and not receipt_row["terminal"]
    assert str(receipt_row["case_id"]) == child_id
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_manager_operational_outputs WHERE run_id=%s",
            (claimed.run_id,),
        ).fetchone()["n"]
        == 1
    )
    origin = admin.execute(
        "SELECT lifecycle,version FROM manager_cases WHERE case_id=%s", (outcome.case_id,)
    ).fetchone()
    assert (origin["lifecycle"], origin["version"]) == ("detected", 1)
    parent = admin.execute(
        "SELECT state,version FROM agent_manager_native_responsibilities"
    ).fetchone()
    assert (parent["state"], parent["version"]) == ("active", 2)
    active = admin.execute(
        "SELECT source_ref,due_at FROM agent_wakeup_commitments WHERE status='active' "
        "AND purpose='responsibility_round'"
    ).fetchall()
    assert len(active) == 1 and active[0]["due_at"] == round_row["slot_at"] + timedelta(hours=1)
    assert context.identity.caller_actor_id == value["access"].actor_id


def test_a_round_that_asks_the_owner_stops_only_its_own_child_not_the_responsibility(production):
    value = production[-1]
    admin = value["admin"]
    services = native_services(production)
    accept_through_the_graph(production)
    finish_the_proposal_run(production)
    _, round_run = tick_the_round(production, services)
    claimed = round_run[1]
    [round_row] = admin.execute("SELECT * FROM agent_manager_native_rounds").fetchall()
    gateway, calls = gateway_for(
        round_run,
        [
            (
                "",
                (
                    ModelToolCall(
                        "ask_owner",
                        {"question": "이번 회차에 어떤 기준으로 확인할까요?"},
                        "round-question",
                    ),
                ),
            ),
        ],
    )
    outcome = drive(round_run, gateway)
    assert outcome.done and len(calls) == 1
    [receipt_row] = admin.execute(
        "SELECT action,terminal FROM agent_manager_case_tool_receipts WHERE run_id=%s",
        (claimed.run_id,),
    ).fetchall()
    assert receipt_row["action"] == "ask_owner" and receipt_row["terminal"]
    child = admin.execute(
        "SELECT lifecycle FROM manager_cases WHERE case_id=%s", (str(round_row["child_case_id"]),)
    ).fetchone()
    assert child["lifecycle"] == CaseLifecycle.NEEDS_TAKEOVER.value
    parent = admin.execute("SELECT state FROM agent_manager_native_responsibilities").fetchone()
    assert parent["state"] == "active"
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_wakeup_commitments WHERE status='active' "
            "AND purpose='responsibility_round'"
        ).fetchone()["n"]
        == 1
    ), "the next round stays promised after one child asked a question"
