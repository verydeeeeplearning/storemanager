"""Real signed CHECK -> native run -> same-transaction followup tools and current guards."""

from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.application.run_context import RunContextResolver
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.value_objects.manager import CaseLifecycle, EffectCapability
from src.infrastructure.api.finance import (
    MenuCostEntryBody,
    PostgresFinanceService,
    SalesEntryBody,
)
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_attestations import (
    PostgresManagerAgentAttestations,
)
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_source_receipts import PostgresSourceReceiptInbox
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_case_control import PostgresManagerCaseControlCoordinator
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = pytest.mark.integration


def claimed_context(env, run_id, scope):
    runs = PostgresRunQueue(env["app"], lease_seconds=900).claim_due("followup-worker", scope)
    assert len(runs) == 1 and runs[0].run_id == run_id
    env["admin"].execute("UPDATE graph_runs SET status='running' WHERE run_id=%s", (run_id,))
    return RunContextResolver(
        run_store=PostgresRunStateStore(env["app"]), staged_admission=frozenset({"mgr01"})
    ).resolve(run_id, scope, lease_owner=runs[0].lease_owner, run_version=runs[0].run_version)


@pytest.fixture
def followup_env(proposed_env, request):
    repository, original, env, _, cases = proposed_env
    conditions = ("직접 확인",) if getattr(request, "param", False) else ()
    due = datetime.now(UTC) + timedelta(seconds=3)
    proposal = propose(
        proposed_env,
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.CHECK,
                "F06",
                "지원사업 확인",
                due_at=due,
                completion_conditions=conditions,
            ),
        ),
    )
    receipt = repository.confirm(reviews(proposal), env["access"], idempotency_key="accept-check")
    outcome = receipt.outcomes[0]
    sources = PostgresManagerAgentOperationalSources(
        env["app"],
        access_resolver=PostgresManagerConversationAccess(env["app"]),
        input_ttl_seconds=30,
    )
    ledger = PostgresWakeupLedger(env["app"])
    tools = PostgresManagerAgentFollowups(
        env["app"],
        operational_sources=sources,
        cases=cases,
        ledger=ledger,
        work_sources=PostgresManagerWorkSources(env["app"], expected_grant_sources=("bizinfo",)),
        retention_policy_ref="retention:followup:test",
        retention_seconds=86400,
    )
    access = env["access"]
    scope = GucTenantScope(access.tenant_id, access.actor_id, access.role)
    with env["app"]() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            promise = tools.activate_accepted_check_in_transaction(
                cur, snapshot_id=outcome.snapshot_id, access=access
            )
    assert promise is not None and promise.due_at == due
    sleep(max(0, (due - datetime.now(UTC)).total_seconds()) + 0.05)
    claims = PostgresManagerWakeupClaims(env["app"], purpose=CASE_AGENT_FOLLOWUP).claim_due(
        access.tenant_id,
        owner="due-worker",
        lease_seconds=120,
        limit=1,
        max_attempts=3,
    )
    assert len(claims) == 1
    allocated = PostgresManagerAgentCaseWakeups(
        sources, repository._wakeups._runs, ledger=ledger
    ).ensure_due(
        claims[0],
        owner="due-worker",
        salt_version="manager-routing-v1",
    )
    context = claimed_context(env, allocated.run_id, scope)
    return dict(
        env=env,
        repository=repository,
        context=context,
        sources=sources,
        tools=tools,
        case_id=outcome.case_id,
        snapshot_id=outcome.snapshot_id,
        promise=promise,
        cases=cases,
        scope=scope,
        original=original,
    )


@pytest.fixture
def native_task_env(proposed_env, request):
    repository, original, env, _, cases = proposed_env
    access, day = env["access"], datetime.now(UTC).date()
    store_id = env["conversation"].store_ids[0]
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, store_id)
    finance = PostgresFinanceService(env["app"], stale_after=timedelta(hours=24))
    finance.record_menu_cost(
        identity,
        MenuCostEntryBody(
            store_id=store_id,
            menu_id="native-task-coffee",
            name="커피",
            unit_cost_krw=1000,
            sell_price_krw=4000,
            effective_from=day,
        ),
    )
    finance.record_sales_entry(
        identity,
        SalesEntryBody(
            store_id=store_id,
            business_date=day,
            menu_id="native-task-coffee",
            units_sold=3,
            idempotency_key="native-task-sales",
        ),
    )
    proposal = propose(
        proposed_env,
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.TASK,
                "F05",
                "해당 영업일의 실제 마진 자료 확인",
                business_date=day,
                completion_conditions=("직접 확인",) if getattr(request, "param", False) else (),
            ),
        ),
    )
    receipt = repository.confirm(reviews(proposal), access, idempotency_key="accept-native-task")
    outcome = receipt.outcomes[0]
    sources = PostgresManagerAgentOperationalSources(
        env["app"], access_resolver=PostgresManagerConversationAccess(env["app"])
    )
    ledger = PostgresWakeupLedger(env["app"])
    receipts = PostgresSourceReceiptInbox(env["app"]).claim_due(
        access.tenant_id, owner="native-task-source", lease_seconds=120, limit=10, max_attempts=3
    )
    incoming = next(item for item in receipts if item.source == "finance.menu_costs")
    [allocated] = PostgresManagerAgentCaseWakeups(
        sources, repository._wakeups._runs, ledger=ledger
    ).ensure_source(incoming, owner="native-task-source", salt_version="manager-routing-v1")
    scope = GucTenantScope(access.tenant_id, access.actor_id, access.role)
    attestor = PostgresManagerAgentAttestations(env["app"])
    tools = PostgresManagerAgentFollowups(
        env["app"],
        operational_sources=sources,
        cases=cases,
        ledger=ledger,
        work_sources=PostgresManagerWorkSources(env["app"], expected_grant_sources=("bizinfo",)),
        retention_policy_ref="retention:followup:test",
        retention_seconds=86400,
        attestations=attestor,
    )
    return dict(
        env=env,
        repository=repository,
        context=claimed_context(env, allocated.run_id, scope),
        sources=sources,
        tools=tools,
        case_id=outcome.case_id,
        cases=cases,
        scope=scope,
        original=original,
        identity=identity,
        attestor=attestor,
    )


def count(value, table, where="true"):
    return (
        value["env"]["admin"]
        .execute(f"SELECT count(*) n FROM {table} WHERE {where}")
        .fetchone()["n"]
    )


def test_signed_short_check_registers_without_a_second_approval_and_replays_once(followup_env):
    value = followup_env
    assert value["promise"].purpose == CASE_AGENT_FOLLOWUP
    assert count(value, "approval_requests") == 0
    assert_decision_ledger_absent(value["env"]["admin"])
    with value["env"]["app"]() as conn, conn.transaction():
        value["scope"].apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            replay = value["tools"].activate_accepted_check_in_transaction(
                cur,
                snapshot_id=value["snapshot_id"],
                access=value["env"]["access"],
            )
    assert replay == value["promise"]
    assert count(value, "agent_wakeup_commitments") == 1


def test_same_runtime_schedule_and_result_replay_have_no_duplicate_promises_or_receipts(
    followup_env,
):
    value, ctx = followup_env, followup_env["context"]
    due = datetime.now(UTC) + timedelta(hours=1)
    first = value["tools"].schedule_check(ctx, value["case_id"], due, "schedule")
    assert value["tools"].schedule_check(ctx, value["case_id"], due, "schedule") == first
    result = value["tools"].record_result(
        ctx, value["case_id"], "지원사업 근거를 확인했습니다.", "result"
    )
    assert (
        value["tools"].record_result(
            ctx, value["case_id"], "지원사업 근거를 확인했습니다.", "result"
        )
        == result
    )
    with pytest.raises(ManagerContractConflict):
        value["tools"].record_result(ctx, value["case_id"], "다른 결과", "result")
    value["sources"].assert_current(ctx)
    assert count(value, "agent_manager_case_tool_receipts") == 2
    assert (
        count(
            value, "agent_wakeup_commitments", "status='active' AND purpose='case_agent_followup'"
        )
        == 1
    )


def test_actual_source_completion_closes_promises_and_only_own_terminal_finalization_survives(
    followup_env,
):
    value, ctx = followup_env, followup_env["context"]
    result = value["tools"].complete_case(ctx, value["case_id"], "complete")
    assert result.lifecycle is CaseLifecycle.RESOLVED
    assert result.evidence_refs
    with pytest.raises(PermissionDenied):
        value["sources"].assert_current(ctx)
    terminal = value["tools"].terminal_receipt(ctx)
    assert terminal and terminal.action == "complete_case" and not terminal.own_run_stop
    assert (
        count(
            value, "agent_wakeup_commitments", "status='active' AND purpose='case_agent_followup'"
        )
        == 0
    )


@pytest.mark.parametrize("followup_env", [True], indirect=True)
def test_source_readiness_cannot_fabricate_a_required_human_confirmation(followup_env):
    value = followup_env
    with pytest.raises(IllegalTransition, match="human_attestation"):
        value["tools"].complete_case(value["context"], value["case_id"], "complete")
    assert count(value, "agent_manager_case_tool_receipts") == 0


@pytest.mark.parametrize("change", ["lease", "owner", "retention", "service"])
def test_actual_current_authority_loss_blocks_the_next_mutation_without_a_receipt(
    followup_env, change
):
    value, admin = followup_env, followup_env["env"]["admin"]
    if change == "lease":
        admin.execute(
            "UPDATE graph_runs SET lease_owner='other-worker' WHERE run_id=%s",
            (value["context"].identity.run_id,),
        )
    elif change == "owner":
        admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (value["env"]["access"].actor_id,),
        )
    elif change == "retention":
        # The shortest allowed input expires naturally; immutable source metadata is not rewritten.
        sleep(30.1)
    else:
        admin.execute(
            "UPDATE proactive_service_principals SET active=false,"
            "revocation_epoch=revocation_epoch+1,"
            "change_reason_ref='audit:revocation'"
        )
    with pytest.raises(PermissionDenied if change != "lease" else VersionUnavailable):
        value["tools"].record_result(
            value["context"], value["case_id"], "차단되어야 합니다.", "result"
        )
    assert count(value, "agent_manager_case_tool_receipts") == 0


@pytest.mark.parametrize("command", ["stop", "takeover"])
def test_existing_human_control_stops_native_run_even_without_public_run_refs(
    followup_env, command
):
    value = followup_env
    case = value["cases"].load(
        value["case_id"],
        value["scope"],
        store_id=next(iter(value["env"]["access"].authorized_store_ids)),
    )
    assert case.run_refs == ()
    coordinator = PostgresManagerCaseControlCoordinator(value["env"]["app"], cases=value["cases"])
    coordinator.control(
        case_id=case.case_id,
        store_id=case.store_id,
        scope=value["scope"],
        command=command,
        expected_version=case.version,
        event_id=str(uuid4()),
        idempotency_key=f"control-{command}",
        actor_ref=value["env"]["access"].actor_id,
        occurred_at=datetime.now(UTC),
        evidence_refs=("request:human-control",),
    )
    with pytest.raises(PermissionDenied):
        value["sources"].assert_current(value["context"])
    row = (
        value["env"]["admin"]
        .execute(
            "SELECT stop_requested_at FROM graph_runs WHERE run_id=%s",
            (value["context"].identity.run_id,),
        )
        .fetchone()
    )
    assert row["stop_requested_at"] is not None
    assert (
        count(
            value, "agent_wakeup_commitments", "status='active' AND purpose='case_agent_followup'"
        )
        == 0
    )


def ask_owner(value, *, text="어느 지시를 먼저 적용할까요?"):
    return value["tools"].ask_owner(
        value["context"], value["case_id"], text, "owner-question", conflicting_instructions=True
    )


def test_question_is_private_current_decision_wait_and_has_no_fabricated_approval(followup_env):
    value = followup_env
    result = ask_owner(value)
    assert result.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
    terminal = value["tools"].terminal_receipt(value["context"])
    assert terminal and terminal.result_ref.startswith("manager-agent-case-question:")
    assert terminal.own_run_stop is True
    note_id = terminal.result_ref.rsplit(":", 1)[-1]
    store_id = value["context"].identity.store_id
    assert (
        value["tools"].read_note(note_id, value["env"]["access"], store_id=store_id).kind
        == "question"
    )
    assert (
        value["tools"].pending_questions(value["env"]["access"], store_id=store_id)[0].note_id
        == note_id
    )
    assert value["tools"].read_note(note_id, value["env"]["other"], store_id=store_id) is None
    with pytest.raises(PermissionDenied):
        value["sources"].assert_current(value["context"])
    assert count(value, "approval_requests") == 0
    assert (
        count(
            value, "agent_wakeup_commitments", "status='active' AND purpose='case_agent_followup'"
        )
        == 0
    )


@pytest.mark.parametrize("conflicting", [True, False])
def test_conflict_flag_is_retained_and_reaches_every_private_question_reader(
    followup_env, conflicting
):
    """P71-F006: the tool's `conflicting_instructions` is part of the stored question.

    The flag used to be hashed into the receipt and then dropped, so a conflict question and
    an ordinary question were indistinguishable to the owner. Both stay current decision waits.
    """
    value = followup_env
    result = value["tools"].ask_owner(
        value["context"],
        value["case_id"],
        "어느 지시를 먼저 적용할까요?",
        "owner-question",
        conflicting_instructions=conflicting,
    )
    assert result.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
    note_id = value["tools"].terminal_receipt(value["context"]).result_ref.rsplit(":", 1)[-1]
    access, store_id = value["env"]["access"], value["context"].identity.store_id
    read = value["tools"].read_note(note_id, access, store_id=store_id)
    pending = value["tools"].pending_questions(access, store_id=store_id)
    assert read is not None and read.conflicting_instructions is conflicting
    assert [(n.note_id, n.conflicting_instructions) for n in pending] == [(note_id, conflicting)]
    row = (
        value["env"]["admin"]
        .execute("SELECT kind, conflicting_instructions FROM agent_manager_case_notes")
        .fetchone()
    )
    assert (row["kind"], row["conflicting_instructions"]) == ("question", conflicting)


def test_a_result_note_never_claims_to_be_a_conflict_question(followup_env):
    value = followup_env
    value["tools"].record_result(value["context"], value["case_id"], "근무표를 확인했습니다.", "r1")
    row = (
        value["env"]["admin"]
        .execute("SELECT kind, conflicting_instructions FROM agent_manager_case_notes")
        .fetchone()
    )
    assert (row["kind"], row["conflicting_instructions"]) == ("result", False)
    # The rows are immutable, so the database fence is asserted by its definition.
    fence = (
        value["env"]["admin"]
        .execute(
            "SELECT pg_get_constraintdef(oid) AS definition FROM pg_constraint "
            "WHERE conname='agent_manager_case_notes_conflict_only_on_question'"
        )
        .fetchone()
    )
    assert fence is not None
    assert "conflicting_instructions" in fence["definition"] and "question" in fence["definition"]


@pytest.mark.parametrize("native_task_env", [False, True], indirect=True)
def test_actual_native_task_assessment_then_completion_uses_sources_and_real_human_proof(
    native_task_env, request
):
    value, ctx = native_task_env, native_task_env["context"]
    original = value["cases"].load(value["case_id"], value["scope"], store_id=ctx.identity.store_id)
    assert original.lifecycle is CaseLifecycle.DETECTED
    assert original.effect_capability is EffectCapability.PROPOSAL_ONLY
    result = value["tools"].record_result(
        ctx, value["case_id"], "실제 마진 자료를 확인했습니다.", "result"
    )
    assert result.lifecycle is CaseLifecycle.EXECUTING and result.version == original.version + 4
    assert result.next_check_at is None and result.effect_capability is original.effect_capability
    assert count(value, "agent_wakeup_commitments") == 0
    assert_decision_ledger_absent(value["env"]["admin"])
    row = (
        value["env"]["admin"]
        .execute(
            "SELECT before_version,after_version FROM agent_manager_case_tool_receipts "
            "WHERE run_id=%s",
            (ctx.identity.run_id,),
        )
        .fetchone()
    )
    assert row["before_version"] == 1 and row["after_version"] == 5
    if request.node.callspec.params["native_task_env"]:
        view = value["attestor"].review(
            value["identity"], store_id=result.store_id, case_id=result.case_id
        )
        assert view.case_version == result.version and view.human_confirmation_required
        value["attestor"].confirm(
            value["identity"],
            store_id=result.store_id,
            case_id=result.case_id,
            accepted_snapshot_id=view.accepted_snapshot_id,
            contract_hash=view.contract_hash,
            expected_case_version=view.case_version,
            confirmed=True,
            idempotency_key="task-human-proof",
        )
    complete = value["tools"].complete_case(ctx, value["case_id"], "complete")
    assert complete.lifecycle is CaseLifecycle.RESOLVED
    assert value["tools"].terminal_receipt(ctx).action == "complete_case"
    assert count(value, "agent_manager_case_tool_receipts") == 2
    assert count(value, "approval_requests") == count(value, "agent_wakeup_commitments") == 0
    with pytest.raises(PermissionDenied):
        value["sources"].assert_current(ctx)


@pytest.mark.parametrize("native_task_env", [True], indirect=True)
def test_actual_native_task_result_cannot_complete_while_required_human_proof_is_missing(
    native_task_env,
):
    value, ctx = native_task_env, native_task_env["context"]
    result = value["tools"].record_result(
        ctx, value["case_id"], "실제 자료를 확인했습니다.", "result"
    )
    with pytest.raises(IllegalTransition, match="human_attestation"):
        value["tools"].complete_case(ctx, value["case_id"], "complete")
    current = value["cases"].load(value["case_id"], value["scope"], store_id=ctx.identity.store_id)
    assert current == result and current.lifecycle is CaseLifecycle.EXECUTING
    assert count(value, "agent_manager_case_tool_receipts") == 1
    assert count(value, "approval_requests") == count(value, "agent_wakeup_commitments") == 0
    value["sources"].assert_current(ctx)
