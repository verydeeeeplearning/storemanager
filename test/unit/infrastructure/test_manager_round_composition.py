"""PLAN68 rounds: the round stage is a closed, model-free mgr01 profile behind one flag."""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.composition import runtime
from src.infrastructure.runtime.manager_instructions import (
    ROUND_INSTRUCTION_REF,
    manager_instruction,
    require_private_recheck_context,
    require_private_round_context,
)
from src.infrastructure.runtime.manager_round_consumer import ManagerRoundConsumer
from test.unit.infrastructure.test_manager_recheck_composition import _context

ROUND_AUTHORITY = {
    "manager_stage": "round",
    "manager_instruction_ref": ROUND_INSTRUCTION_REF,
    "manager_case_id": None,
    "manager_subject_kind": "responsibility",
    "manager_subject_id": "55555555-5555-4555-8555-555555555555",
    "manager_snapshot_id": "66666666-6666-4666-8666-666666666666",
}


def _round(**changes):
    authority = {**ROUND_AUTHORITY, **changes.pop("authority", {})}
    return _context(authority=authority, **changes)


def _build(monkeypatch, enabled: bool):
    monkeypatch.setenv("MANAGER_RESPONSIBILITIES_ENABLED", "1" if enabled else "0")
    return runtime._build_manager_responsibility_rounds(
        lambda: None, runs=object(), decisions=object(), salt_version="synthetic-v1", worker_id="w"
    )


def test_the_flag_off_assembles_neither_the_stage_nor_the_consumer(monkeypatch):
    assert _build(monkeypatch, enabled=False) == (None, None)


def test_the_flag_on_assembles_the_consumer_and_the_tick_stage(monkeypatch):
    consumer, round_pass = _build(monkeypatch, enabled=True)
    assert isinstance(consumer, ManagerRoundConsumer)
    assert callable(round_pass)


def test_the_round_instruction_has_no_prompt_and_no_tool():
    instruction = manager_instruction("round", "F05")
    assert (instruction.reference, instruction.prompt, instruction.tool_names) == (
        ROUND_INSTRUCTION_REF,
        "",
        (),
    )
    for feature in (None, "F01", "F99"):
        with pytest.raises(InvalidValue):
            manager_instruction("round", feature)


def test_the_private_round_profile_is_accepted_and_is_not_a_recheck():
    require_private_round_context(_round())
    with pytest.raises(InvalidValue):
        require_private_recheck_context(_round())
    with pytest.raises(InvalidValue):
        require_private_round_context(_context())


@pytest.mark.parametrize(
    "changes",
    [
        {"capability": "mon03"},
        {"workflow": object()},
        {"authority": {"manager_stage": "recheck"}},
        {"authority": {"manager_instruction_ref": "manager.recheck.v1"}},
        {"authority": {"manager_feature_id": "F01"}},
        {"authority": {"manager_subject_kind": "case"}},
        {"authority": {"manager_subject_id": None}},
        {"authority": {"manager_snapshot_id": None}},
        {"authority": {"manager_wakeup_commitment_id": None}},
        {"allowed_tools": {"manager_margin_compute": "R0"}},
        {"allowed_a0_actions": ("notify",)},
        {"delegation_policy_ref": "delegation:F05"},
        {"trace_policy_ref": "trace-redacted-v1"},
        {"data_classification_policy_ref": "dc1"},
        {"auth_type": "service"},
        {"caller_actor_id": "someone-else"},
    ],
)
def test_any_other_round_profile_is_refused(changes):
    with pytest.raises(InvalidValue):
        require_private_round_context(_round(**changes))
