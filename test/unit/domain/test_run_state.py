"""Durable run 상태머신 전이 규칙 (도메인 순수). PLAN_27 Task 1 · SPEC §3."""
import pytest
from src.domain.errors import IllegalTransition
from src.domain.value_objects.run_state import (
    TERMINAL_STATES,
    RunStatus,
    can_run_transition,
    run_transition,
)


def test_legal_run_path():
    assert run_transition(RunStatus.CREATED, RunStatus.CONTEXT_LOADING) is RunStatus.CONTEXT_LOADING
    assert run_transition(RunStatus.PLANNING, RunStatus.RUNNING) is RunStatus.RUNNING
    assert run_transition(
        RunStatus.RUNNING, RunStatus.WAITING_APPROVAL
    ) is RunStatus.WAITING_APPROVAL
    assert run_transition(RunStatus.RUNNING, RunStatus.POLICY_DENIED) is RunStatus.POLICY_DENIED
    assert run_transition(RunStatus.RUNNING, RunStatus.MODEL_BLOCKED) is RunStatus.MODEL_BLOCKED


@pytest.mark.parametrize(
    "src,dst",
    [
        (RunStatus.CREATED, RunStatus.COMPLETED),     # 단계 건너뜀
        (RunStatus.CREATED, RunStatus.RUNNING),
        (RunStatus.COMPLETED, RunStatus.RUNNING),     # terminal 불변
        (RunStatus.PLANNING, RunStatus.WAITING_APPROVAL),
    ],
)
def test_illegal_run_transitions(src, dst):
    assert not can_run_transition(src, dst)
    with pytest.raises(IllegalTransition):
        run_transition(src, dst)


def test_terminal_states_have_no_successors():
    for s in TERMINAL_STATES:
        with pytest.raises(IllegalTransition):
            run_transition(s, RunStatus.RUNNING)


@pytest.mark.parametrize(
    "status",
    (
        RunStatus.CONTEXT_LOADING,
        RunStatus.PLANNING,
        RunStatus.RUNNING,
        RunStatus.RESUMING,
        RunStatus.DISPATCHING,
    ),
)
def test_every_active_step_can_converge_through_cancelling(status):
    assert run_transition(status, RunStatus.CANCELLING) is RunStatus.CANCELLING
    assert run_transition(RunStatus.CANCELLING, RunStatus.CANCELLED) is RunStatus.CANCELLED
