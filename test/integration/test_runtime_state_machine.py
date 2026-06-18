import pytest

pytestmark = [pytest.mark.integration, pytest.mark.awaiting_impl]


def test_run_state_machine_rejects_illegal_transition():
    """created -> completed must be rejected without context/planning/running transitions."""
    raise NotImplementedError("RuntimeStateMachine must enforce allowed transitions with CAS")


def test_hitl_resume_nonce_is_consumed_once():
    """Duplicate resume for the same approval_request_id/resume_nonce must not re-enter the run."""
    raise NotImplementedError("Resume nonce must be unique and consumed exactly once")


def test_checkpoint_exists_before_and_after_tool_call():
    """Crash recovery requires checkpoints around every model/tool/interrupt/resume boundary."""
    raise NotImplementedError("Checkpointer must persist runtime boundary events")
