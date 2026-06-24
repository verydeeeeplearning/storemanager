"""Durable run state machine — CAS 전이·resume nonce 1회·checkpoint 경계.

PLAN: PLAN_27 Task 1 · SPEC §3.0.2. GREEN: 로컬 Postgres. DB 미가용 시 skip.
"""
import uuid

import pytest
from src.domain.errors import IllegalTransition
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.run_state_store import ResumeAlreadyConsumed

pytestmark = [pytest.mark.integration]


def test_run_state_machine_rejects_illegal_transition(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    state = run_store.create(run_id, scope_a)  # created
    assert state.status == "created"
    # created -> completed 는 context_loading/planning/running 없이 불가
    with pytest.raises(IllegalTransition):
        run_store.compare_and_set(state, RunStatus.COMPLETED.value, scope_a)
    # 합법 경로는 통과 + run_version 증가
    s1 = run_store.compare_and_set(state, RunStatus.CONTEXT_LOADING.value, scope_a)
    assert s1.status == "context_loading" and s1.run_version == state.run_version + 1


def test_terminal_state_is_immutable(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    s = run_store.create(run_id, scope_a)
    s = run_store.compare_and_set(s, RunStatus.CONTEXT_LOADING.value, scope_a)
    s = run_store.compare_and_set(s, RunStatus.PLANNING.value, scope_a)
    s = run_store.compare_and_set(s, RunStatus.RUNNING.value, scope_a)
    s = run_store.compare_and_set(s, RunStatus.COMPLETED.value, scope_a)
    assert s.status == "completed"
    with pytest.raises(IllegalTransition):
        run_store.compare_and_set(s, RunStatus.RUNNING.value, scope_a)


def test_hitl_resume_nonce_is_consumed_once(seed_tenants, run_store, scope_a, pg_admin):
    run_id = str(uuid.uuid4())
    appr_id = str(uuid.uuid4())
    # graph_resumes.approval_request_id FK 충족용 approval_requests 1행 시딩.
    pg_admin.execute(
        "INSERT INTO approval_requests(id, tenant_id, run_id, tool_call_id, requester_actor_id, "
        "required_role, action_risk_tier, target_kind, target_id, action_hash, preview_hash, "
        "idempotency_key, status) "
        "VALUES (%s,%s,%s,%s,%s,'tenant','R3','okf','x','h','p',%s,'pending')",
        (appr_id, seed_tenants["tenant_a"], run_id, str(uuid.uuid4()), str(uuid.uuid4()),
         f"idem-{appr_id}"),
    )
    run_store.consume_resume_nonce(run_id, appr_id, "nonce-1", scope_a)
    # 동일 approval/nonce 재소비 → 거부 (UNIQUE)
    with pytest.raises(ResumeAlreadyConsumed):
        run_store.consume_resume_nonce(run_id, appr_id, "nonce-1", scope_a)


def test_checkpoint_exists_before_and_after_tool_call(seed_tenants, run_store, scope_a):
    run_id = str(uuid.uuid4())
    run_store.create(run_id, scope_a)
    run_store.checkpoint(run_id, "tool_request.before", None, scope_a)
    run_store.checkpoint(run_id, "tool_result.after", "payload:1", scope_a)
    events = run_store.checkpoints(run_id, scope_a)
    assert events == ["tool_request.before", "tool_result.after"]


@pytest.mark.awaiting_impl("PLAN_27 §4.2 / PLAN_33 P2 — 무진전/오실레이션 CAS terminal 전이")
def test_no_progress_detection_terminates_run(seed_tenants, run_store, scope_a):
    """detect_no_progress(progress.py)가 NO_PROGRESS/STALLED를 산출하면 running→terminal로 CAS.

    순수 감지는 src/domain/services/progress.py(GREEN). 이 정지 사유를 받아 termination_reason과
    함께 terminal 전이하는 *배선*은 PLAN_27 run_state_store가 소유 — 미구현 RED.
    """
    raise NotImplementedError("PLAN_27 무진전/오실레이션 정지 CAS 전이 미구현")
