"""Durable run state machine: CAS, resume nonce, checkpoints, no-progress terminal."""

import uuid

import pytest
from src.domain.errors import IllegalTransition
from src.domain.interfaces.ports import TerminationReason
from src.domain.services.progress import ProgressSignal, detect_no_progress
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.run_state_store import ResumeAlreadyConsumed

pytestmark = [pytest.mark.integration]


def test_run_state_machine_rejects_illegal_transition(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    state = run_store.create(run_id, scope_a)
    assert state.status == "created"
    with pytest.raises(IllegalTransition):
        run_store.compare_and_set(state, RunStatus.COMPLETED.value, scope_a)
    s1 = run_store.compare_and_set(state, RunStatus.CONTEXT_LOADING.value, scope_a)
    assert s1.status == "context_loading"
    assert s1.run_version == state.run_version + 1


def test_terminal_state_is_immutable(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    state = run_store.create(run_id, scope_a)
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
    run_store.create(run_id, scope_a)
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
    run_store.create(run_id, scope_a)
    run_store.checkpoint(run_id, "tool_request.before", None, scope_a)
    run_store.checkpoint(run_id, "tool_result.after", "payload:1", scope_a)

    assert run_store.checkpoints(run_id, scope_a) == [
        "tool_request.before",
        "tool_result.after",
    ]


def test_no_progress_detection_terminates_run(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    state = run_store.create(run_id, scope_a)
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
