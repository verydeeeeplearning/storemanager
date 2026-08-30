"""Durable run state machine: CAS, resume nonce, checkpoints, no-progress terminal."""

import uuid
from dataclasses import asdict, replace

import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.domain.errors import IllegalTransition
from src.domain.interfaces.ports import TerminationReason
from src.domain.services.approval_action_policy import (
    ACTIVE_SNAPSHOT_SCHEMA_VERSION,
)
from src.domain.services.progress import ProgressSignal, detect_no_progress
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.run_state_store import ResumeAlreadyConsumed

from test.builders import make_identity, make_policy

pytestmark = [pytest.mark.integration]


def _create(run_store, run_id, scope, *, store_id=None, capability=None):
    identity = make_identity(
        tenant_id=scope.tenant_id,
        store_id=store_id,
        run_id=run_id,
    )
    policy = make_policy(tenant_id=scope.tenant_id)
    return run_store.create(identity, policy, scope, capability=capability)


def test_run_state_machine_rejects_illegal_transition(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    state = _create(run_store, run_id, scope_a)
    assert state.status == "created"
    with pytest.raises(IllegalTransition):
        run_store.compare_and_set(state, RunStatus.COMPLETED.value, scope_a)
    s1 = run_store.compare_and_set(state, RunStatus.CONTEXT_LOADING.value, scope_a)
    assert s1.status == "context_loading"
    assert s1.run_version == state.run_version + 1


def test_terminal_state_is_immutable(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    state = _create(run_store, run_id, scope_a)
    state = run_store.compare_and_set(state, RunStatus.CONTEXT_LOADING.value, scope_a)
    state = run_store.compare_and_set(state, RunStatus.PLANNING.value, scope_a)
    state = run_store.compare_and_set(state, RunStatus.RUNNING.value, scope_a)
    state = run_store.compare_and_set(state, RunStatus.COMPLETED.value, scope_a)
    assert state.status == "completed"
    with pytest.raises(IllegalTransition):
        run_store.compare_and_set(state, RunStatus.RUNNING.value, scope_a)


def test_hitl_resume_nonce_is_consumed_once(seed_tenants, run_store, scope_a, pg_admin):
    run_id = str(uuid.uuid4())
    approval_id = str(uuid.uuid4())
    _create(run_store, run_id, scope_a)
    pg_admin.execute(
        "INSERT INTO approval_requests(id, tenant_id, run_id, tool_call_id, requester_actor_id, "
        "required_role, action_risk_tier, target_kind, target_id, action_hash, preview_hash, "
        "idempotency_key, status) "
        "VALUES (%s,%s,%s,%s,%s,'tenant','R3','okf','x','h','p',%s,'pending')",
        (
            approval_id,
            seed_tenants["tenant_a"],
            run_id,
            str(uuid.uuid4()),
            str(uuid.uuid4()),
            f"idem-{approval_id}",
        ),
    )

    run_store.consume_resume_nonce(run_id, approval_id, "nonce-1", scope_a)

    with pytest.raises(ResumeAlreadyConsumed):
        run_store.consume_resume_nonce(run_id, approval_id, "nonce-1", scope_a)


def test_checkpoint_exists_before_and_after_tool_call(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    _create(run_store, run_id, scope_a)
    run_store.checkpoint(run_id, "tool_request.before", None, scope_a)
    run_store.checkpoint(run_id, "tool_result.after", "payload:1", scope_a)

    assert run_store.checkpoints(run_id, scope_a) == [
        "tool_request.before",
        "tool_result.after",
    ]


def test_no_progress_detection_terminates_run(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    state = _create(run_store, run_id, scope_a)
    state = run_store.compare_and_set(state, RunStatus.CONTEXT_LOADING.value, scope_a)
    state = run_store.compare_and_set(state, RunStatus.PLANNING.value, scope_a)
    state = run_store.compare_and_set(state, RunStatus.RUNNING.value, scope_a)

    reason = detect_no_progress(
        (
            ProgressSignal("same-decision", 1),
            ProgressSignal("same-decision", 2),
            ProgressSignal("same-decision", 3),
        )
    )

    assert reason is TerminationReason.NO_PROGRESS
    terminal = run_store.compare_and_set(state, RunStatus.FAILED.value, scope_a)
    assert terminal.status == "failed"


def test_runtime_identity_and_full_policy_survive_create_load_and_resume(
    seed_tenants, run_store, app_conn_factory, pg_admin, scope_a
):
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore

    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=scope_a.tenant_id,
        store_id=seed_tenants["store_a"],
        run_id=run_id,
        graph_version="graph-roundtrip-v7",
        prompt_version="prompt-roundtrip-v5",
        agent_version="agent-roundtrip-v3",
        model_name="model-roundtrip-v2",
        tool_registry_version="tools-roundtrip-v11",
        model_policy_version="model-policy-roundtrip-v13",
        policy_version="policy-roundtrip-v17",
        okf_commit_sha="okf-roundtrip-sha",
        ruleset_version="rules-roundtrip-v19",
    )
    policy = make_policy(
        tenant_id=scope_a.tenant_id,
        snapshot_hash="snapshot-roundtrip-hash",
        policy_version=identity.policy_version,
        tool_registry_version=identity.tool_registry_version,
        model_policy_version=identity.model_policy_version,
        allowed_tools={"draft_grant_match": "R2"},
        allowed_models=(identity.model_name,),
        approval_thresholds={
            "R2": "tenant",
            "hitl_approval_timeout_ms": "259200000",
        },
        autonomy_limits={"max_actions": 2},
        budget_caps={
            "max_turns": 8,
            "step_budget": 40,
            "max_input_tokens": 200_000,
            "max_output_tokens": 40_000,
            "max_cost_krw": 5_000,
            "max_no_progress_turns": 3,
            "max_repeated_tool_calls": 4,
        },
        trace_retention_policy={"internal": "30d"},
        provider_allowlist=("openai", "anthropic"),
    )

    state = run_store.create(identity, policy, scope_a, capability="mon03")
    state = run_store.compare_and_set(state, RunStatus.CONTEXT_LOADING.value, scope_a)
    state = run_store.compare_and_set(state, RunStatus.PLANNING.value, scope_a)
    state = run_store.compare_and_set(state, RunStatus.RUNNING.value, scope_a)
    state = run_store.compare_and_set(state, RunStatus.WAITING_APPROVAL.value, scope_a)
    run_store.compare_and_set(state, RunStatus.RESUMING.value, scope_a)

    loaded = PostgresRunStateStore(app_conn_factory).load(run_id, scope_a)
    assert loaded.identity == identity
    assert loaded.policy == policy
    assert loaded.capability == "mon03"
    assert (
        pg_admin.execute(
            "SELECT snapshot_schema_version FROM graph_runs WHERE run_id=%s", (run_id,)
        ).fetchone()["snapshot_schema_version"]
        == ACTIVE_SNAPSHOT_SCHEMA_VERSION
    )


def test_create_rejects_snapshot_mismatch_before_insert(seed_tenants, run_store, pg_admin, scope_a):
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=scope_a.tenant_id, run_id=run_id)
    mismatched = make_policy(tenant_id=scope_a.tenant_id, policy_version="different")

    with pytest.raises(ValueError, match="policy_version"):
        run_store.create(identity, mismatched, scope_a)

    count = pg_admin.execute(
        "SELECT count(*) AS c FROM graph_runs WHERE run_id = %s", (run_id,)
    ).fetchone()["c"]
    assert count == 0


def test_existing_run_rejects_a_different_frozen_snapshot(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=scope_a.tenant_id, run_id=run_id)
    policy = make_policy(tenant_id=scope_a.tenant_id)
    run_store.create(identity, policy, scope_a, capability="mon03")

    with pytest.raises(ValueError, match="different snapshot"):
        run_store.create(
            identity,
            replace(policy, snapshot_hash="replacement-is-forbidden"),
            scope_a,
            capability="mon03",
        )


def test_app_role_cannot_mutate_or_delete_frozen_run_snapshot(
    seed_tenants, run_store, app_conn_factory, pg_admin, scope_a
):
    run_id = str(uuid.uuid4())
    _create(run_store, run_id, scope_a)

    with app_conn_factory() as conn:
        with pytest.raises(InsufficientPrivilege), conn.transaction():
            scope_a.apply(conn)
            conn.execute(
                "UPDATE graph_runs SET runtime_identity = "
                "jsonb_set(runtime_identity, '{actor_id}', '\"forged\"') "
                "WHERE run_id=%s",
                (run_id,),
            )

    with app_conn_factory() as conn:
        with pytest.raises(InsufficientPrivilege), conn.transaction():
            scope_a.apply(conn)
            conn.execute("DELETE FROM graph_runs WHERE run_id=%s", (run_id,))

    assert (
        pg_admin.execute(
            "SELECT count(*) AS c FROM graph_runs WHERE run_id=%s", (run_id,)
        ).fetchone()["c"]
        == 1
    )


def test_database_rejects_snapshot_identity_row_mismatch(seed_tenants, pg_admin):
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=seed_tenants["tenant_b"], run_id=run_id)
    policy = make_policy(tenant_id=seed_tenants["tenant_b"])

    with pytest.raises(CheckViolation):
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id, tenant_id, run_version, status, "
            "runtime_identity, policy_snapshot, snapshot_schema_version) "
            "VALUES (%s, %s, 0, 'created', %s, %s, %s)",
            (
                run_id,
                seed_tenants["tenant_a"],
                Jsonb(asdict(identity)),
                Jsonb(asdict(policy)),
                ACTIVE_SNAPSHOT_SCHEMA_VERSION,
            ),
        )

    missing_tenant_run_id = str(uuid.uuid4())
    missing_tenant_identity = asdict(
        make_identity(
            tenant_id=seed_tenants["tenant_a"],
            run_id=missing_tenant_run_id,
        )
    )
    missing_tenant_identity.pop("tenant_id")
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id, tenant_id, run_version, status, "
            "runtime_identity, policy_snapshot, snapshot_schema_version) "
            "VALUES (%s, %s, 0, 'created', %s, %s, %s)",
            (
                missing_tenant_run_id,
                seed_tenants["tenant_a"],
                Jsonb(missing_tenant_identity),
                Jsonb(asdict(make_policy(tenant_id=seed_tenants["tenant_a"]))),
                ACTIVE_SNAPSHOT_SCHEMA_VERSION,
            ),
        )


def test_runtime_load_rejects_malformed_snapshot_types(
    seed_tenants, pg_admin, app_conn_factory, scope_a
):
    from src.domain.services.async_handoff import VersionUnavailable
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore

    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=scope_a.tenant_id, run_id=run_id)
    policy = asdict(make_policy(tenant_id=scope_a.tenant_id))
    policy["budget_caps"] = {"max_turns": "eight"}
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status, "
        "runtime_identity, policy_snapshot, snapshot_schema_version) "
        "VALUES (%s, %s, 0, 'created', %s, %s, %s)",
        (
            run_id,
            scope_a.tenant_id,
            Jsonb(asdict(identity)),
            Jsonb(policy),
            ACTIVE_SNAPSHOT_SCHEMA_VERSION,
        ),
    )

    with pytest.raises(VersionUnavailable, match="budget_caps"):
        PostgresRunStateStore(app_conn_factory).load(run_id, scope_a)
