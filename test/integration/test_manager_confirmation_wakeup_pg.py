"""Authored/collected only: an actual human confirmation wakes retained native work."""

import json
from datetime import UTC, datetime
from time import sleep
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver
from psycopg.errors import ForeignKeyViolation, InsufficientPrivilege
from psycopg.rows import dict_row
from src.application.use_cases.manager_agent_followups import ManagerAgentFollowups
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.source_event_receipt import MANAGER_COMPLETION_CONFIRMATION_SOURCE
from src.domain.errors import PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_operational_runner import ManagerAgentOperationalGraphRunner
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    OperationalTerminalMiddleware,
)
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.tools.manager_case_followups import build_manager_case_tools
from src.infrastructure.kernel.run_queue import ClaimedRun, PostgresRunQueue
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_source_receipts import PostgresSourceReceiptInbox
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_case_control import PostgresManagerCaseControlCoordinator

from test.integration.test_autonomous_manager_intents_pg import proposed_env as _proposed_env
from test.integration.test_manager_agent_check_recovery_pg import env as env
from test.integration.test_manager_agent_check_recovery_pg import other_store
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_followups_pg import native_task_env as native_task_env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.models import ScriptedChatModel, tool_call_message

pytestmark = pytest.mark.integration


@pytest.fixture
def proposed_env(wakeups, env, monkeypatch, request):
    value = _proposed_env.__wrapped__(wakeups, env, monkeypatch)
    if getattr(request, "param", None) is not None:
        value[0]._retention_seconds = request.param
    return value


def prepared(value):
    context = value["context"]
    case = value["tools"].record_result(
        context, value["case_id"], "실제 해당 영업일 자료를 확인했습니다.", "assessment"
    )
    assert case.lifecycle is CaseLifecycle.EXECUTING
    assert PostgresRunQueue(value["env"]["app"]).complete(
        context.identity.run_id,
        value["scope"],
        worker_id=context.lease_owner,
        run_version=context.run_version,
    )
    return case


def confirm(value, *, confirmed=True, key="async-confirmation-one"):
    identity = value["identity"]
    view = value["attestor"].review(identity, store_id=identity.store_id, case_id=value["case_id"])
    return value["attestor"].confirm(
        identity,
        store_id=view.store_id,
        case_id=view.case_id,
        accepted_snapshot_id=view.accepted_snapshot_id,
        contract_hash=view.contract_hash,
        expected_case_version=view.case_version,
        confirmed=confirmed,
        idempotency_key=key,
    )


def incoming(value):
    return tuple(
        r
        for r in PostgresSourceReceiptInbox(value["env"]["app"]).claim_due(
            value["identity"].tenant_id,
            owner="confirmation-inbox",
            lease_seconds=120,
            limit=30,
            max_attempts=3,
        )
        if r.source == MANAGER_COMPLETION_CONFIRMATION_SOURCE
    )


def allocate(value, receipt):
    return PostgresManagerAgentCaseWakeups(
        value["sources"], value["repository"]._wakeups._runs
    ).ensure_source(receipt, owner="confirmation-inbox", salt_version="manager-routing-v1")


def drive_confirmed(value, context):
    """Use the installed graph/runner; only the external model response is fixed."""
    calls = []
    model = ScriptedChatModel(
        responses=[tool_call_message("complete_case", {}, "complete-confirmed")], calls=calls
    )
    output = PostgresManagerAgentOperationalOutput(value["env"]["app"], sources=value["sources"])
    saver = InMemorySaver()

    def graph_factory(current, guard, probe):
        return create_agent(
            model=model,
            tools=build_manager_case_tools(
                ManagerAgentFollowups(
                    value["tools"], assert_current=value["sources"].assert_current
                ),
                context=current,
            ),
            middleware=[
                OperationalTerminalMiddleware(probe),
                RunAuthorityMiddleware(assert_runnable=guard),
            ],
            checkpointer=saver,
        )

    runner = ManagerAgentOperationalGraphRunner(
        graph_factory=graph_factory,
        resolve_context=lambda claimed, scope: context,
        runtime_context_for=lambda ctx: StoreOsContext(StoreId(ctx.identity.store_id)),
        operational_sources=value["sources"],
        followups=value["tools"],
        output=output,
        assert_run_lease=output.assert_run_lease,
        deadline_monotonic=lambda: 900,
        now_monotonic=lambda: 0,
    )
    result = runner(
        ClaimedRun(context.identity.run_id, context.run_version, "running", context.lease_owner),
        value["scope"],
    )
    return result, model.calls


@pytest.mark.parametrize("native_task_env", [True], indirect=True)
@pytest.mark.parametrize("env", ["owner", "hq_admin", "store_manager"], indirect=True)
def test_confirmation_after_completed_run_creates_one_new_operational_run_and_canonical_completion(
    native_task_env,
):
    value = native_task_env
    prepared(value)
    proof = confirm(value)
    assert confirm(value) == proof  # Simulate the lost HTTP response; no second wake source.
    [receipt] = incoming(value)
    assert receipt.source_row_id == proof.attestation_id
    [allocated] = allocate(value, receipt)
    assert allocated.run_id != value["context"].identity.run_id
    context = claimed_context(value["env"], allocated.run_id, value["scope"])
    text = value["sources"].load_input(context)
    view = json.loads(text)
    assert view["source_event"] == MANAGER_COMPLETION_CONFIRMATION_SOURCE
    assert view["completion_confirmation"] == {
        "attestation_id": proof.attestation_id,
        "contract_hash": proof.contract_hash,
        "case_version": proof.case_version,
        "confirmed": True,
    }
    assert proof.actor_id not in text
    result, model_calls = drive_confirmed(value, context)
    assert result.done and result.event_name == "manager.operational_terminal"
    assert len(model_calls) == 1
    model_input = json.loads(next(m.content for m in model_calls[0] if m.type == "system"))
    assert model_input["completion_confirmation"] == view["completion_confirmation"]
    case = value["cases"].load(value["case_id"], value["scope"], store_id=proof.store_id)
    assert case.lifecycle is CaseLifecycle.RESOLVED
    terminal = value["tools"].terminal_receipt(context)
    assert terminal and terminal.action == "complete_case"
    with pytest.raises(PermissionDenied):
        value["sources"].assert_current(context)
    assert incoming(value) == ()
    assert (
        value["env"]["admin"]
        .execute(
            "SELECT count(*) n FROM agent_source_event_receipts WHERE source=%s",
            (MANAGER_COMPLETION_CONFIRMATION_SOURCE,),
        )
        .fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize("native_task_env", [True], indirect=True)
@pytest.mark.parametrize("change", ["negative", "different_owner", "original_role_revoked", "stop"])
def test_pending_confirmation_cannot_wake_after_its_current_authority_or_case_changes(
    native_task_env,
    change,
):
    value = native_task_env
    case = prepared(value)
    proof = confirm(value)
    if change == "negative":
        assert not confirm(value, confirmed=False, key="new-negative-confirmation").confirmed
    elif change == "original_role_revoked":
        value["env"]["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
            (value["identity"].tenant_id, value["identity"].actor_id),
        )
    elif change == "different_owner":
        other = value["env"]["other"]
        with pytest.raises(PermissionDenied):
            value["attestor"].review(
                ProductIdentity(other.tenant_id, other.actor_id, other.role),
                store_id=proof.store_id,
                case_id=proof.case_id,
            )
        assert confirm(value) == proof
        return  # A denied other actor cannot revoke or replace the actual proof.
    else:
        PostgresManagerCaseControlCoordinator(value["env"]["app"]).control(
            case_id=case.case_id,
            store_id=case.store_id,
            scope=value["scope"],
            command="stop",
            expected_version=case.version,
            event_id=str(uuid4()),
            idempotency_key="stop-before-confirmation-wake",
            actor_ref=value["identity"].actor_id,
            occurred_at=datetime.now(UTC),
            evidence_refs=("human:explicit-stop",),
        )
    [receipt] = incoming(value)
    assert allocate(value, receipt) == ()
    stored = (
        value["env"]["admin"]
        .execute(
            "SELECT status,error_code FROM agent_source_event_receipts WHERE receipt_id=%s",
            (receipt.receipt_id,),
        )
        .fetchone()
    )
    assert stored["status"] == "quarantined" and stored["error_code"] == "source_row_missing"


@pytest.mark.parametrize("native_task_env", [True], indirect=True)
def test_latest_negative_confirmation_blocks_an_already_created_live_run(native_task_env):
    value = native_task_env
    prepared(value)
    confirm(value)
    [receipt] = incoming(value)
    [allocated] = allocate(value, receipt)
    context = claimed_context(value["env"], allocated.run_id, value["scope"])
    value["sources"].assert_current(context)
    confirm(value, confirmed=False, key="negative-after-wakeup")
    with pytest.raises(PermissionDenied):
        value["sources"].assert_current(context)
    with pytest.raises(PermissionDenied):
        value["tools"].complete_case(context, value["case_id"], "stale-positive-completion")


@pytest.mark.parametrize("native_task_env", [True], indirect=True)
def test_confirmation_proof_insert_without_its_atomic_source_receipt_rolls_back(native_task_env):
    value = native_task_env
    prepared(value)
    proof = confirm(value)
    access = value["attestor"]._access
    scope = ManagerWorkScope(proof.tenant_id, proof.store_id)
    actor = access.resolve_human(value["identity"], scope=scope)
    token = str(uuid4())
    with pytest.raises(ForeignKeyViolation), access.session(scope, actor) as cur:
        cur.execute(
            "INSERT INTO agent_manager_human_attestations(tenant_id,attestation_id,store_id,"
            "case_id,accepted_snapshot_id,contract_hash,case_version,confirmed,actor_id,actor_role,"
            "evidence_ref,recorded_at,expires_at,retention_policy_ref,"
            "idempotency_key,request_hash) "
            "SELECT tenant_id,%s,store_id,case_id,accepted_snapshot_id,contract_hash,case_version,"
            "true,actor_id,actor_role,%s,clock_timestamp(),expires_at,retention_policy_ref,"
            "%s,request_hash "
            "FROM agent_manager_human_attestations WHERE attestation_id=%s",
            (
                token,
                f"manager-completion-attestation:{token}",
                "orphan-positive-proof",
                proof.attestation_id,
            ),
        )
    assert (
        value["env"]["admin"]
        .execute(
            "SELECT count(*) n FROM agent_manager_human_attestations WHERE attestation_id=%s",
            (token,),
        )
        .fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("native_task_env", [True], indirect=True)
def test_forged_confirmation_reference_cannot_create_a_wakeup_receipt(native_task_env):
    value = native_task_env
    prepared(value)
    proof = confirm(value)
    with (
        pytest.raises(InsufficientPrivilege),
        value["env"]["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        value["scope"].apply(conn)
        cur.execute(
            "INSERT INTO agent_source_event_receipts(tenant_id,receipt_id,store_id,source,"
            "source_row_id,business_date,actor_ref,payload_hash,status,claim_generation,attempts,"
            "available_at,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,current_date,%s,%s,"
            "'pending',0,0,clock_timestamp(),clock_timestamp(),clock_timestamp())",
            (
                proof.tenant_id,
                str(uuid4()),
                proof.store_id,
                MANAGER_COMPLETION_CONFIRMATION_SOURCE,
                str(uuid4()),
                proof.actor_id,
                "a" * 64,
            ),
        )


@pytest.mark.parametrize("native_task_env", [True], indirect=True)
@pytest.mark.parametrize("env", ["store_manager"], indirect=True)
def test_store_manager_original_acceptor_can_confirm_only_current_own_store(native_task_env):
    value = native_task_env
    prepared(value)
    env, identity = value["env"], value["identity"]
    assert identity.role == "store_manager"
    proof = confirm(value)
    with env["app"]() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(identity.tenant_id, identity.actor_id, "store_manager").apply(conn)
        assert (
            value["attestor"].read_in_transaction(
                cur,
                tenant_id=proof.tenant_id,
                store_id=proof.store_id,
                case_id=proof.case_id,
                accepted_snapshot_id=proof.accepted_snapshot_id,
                contract_hash=proof.contract_hash,
                now=datetime.now(UTC),
            )
            is None
        )
    access = value["attestor"]._access
    scope = ManagerWorkScope(identity.tenant_id, proof.store_id)
    actor = access.resolve_human(identity, scope=scope)
    with access.session(scope, actor) as cur:
        assert (
            value["attestor"].read_in_transaction(
                cur,
                tenant_id=proof.tenant_id,
                store_id=proof.store_id,
                case_id=proof.case_id,
                accepted_snapshot_id=proof.accepted_snapshot_id,
                contract_hash=proof.contract_hash,
                now=datetime.now(UTC),
            )
            == proof
        )
    env["admin"].execute(
        "UPDATE tenant_memberships SET store_id=%s WHERE tenant_id=%s AND user_id=%s",
        (other_store(env), identity.tenant_id, identity.actor_id),
    )
    with pytest.raises(PermissionDenied):
        confirm(value, key="manager-other-store-proof")


@pytest.mark.parametrize("native_task_env", [True], indirect=True)
@pytest.mark.parametrize("proposed_env", [8], indirect=True)
def test_expired_positive_source_cannot_allocate_a_run_or_be_restored_by_replay(native_task_env):
    value = native_task_env
    prepared(value)
    proof = confirm(value)
    sleep(max(0, (proof.expires_at - datetime.now(UTC)).total_seconds()) + 0.05)
    [receipt] = incoming(value)
    assert allocate(value, receipt) == ()
    with pytest.raises(PermissionDenied):
        confirm(value)
