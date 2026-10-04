"""PLAN68 K06: the recheck stage is a closed, model-free mgr01 profile behind one flag."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.delegation_policy import NO_DELEGATION_POLICY_REF
from src.infrastructure.composition import runtime
from src.infrastructure.runtime.manager_instructions import (
    RECHECK_INSTRUCTION_REF,
    manager_instruction,
    require_private_recheck_context,
)
from src.infrastructure.runtime.manager_recheck_consumer import ManagerRecheckConsumer


def _build(monkeypatch, enabled: bool):
    monkeypatch.setenv("MANAGER_WAKEUPS_ENABLED", "1" if enabled else "0")
    return runtime._build_manager_wakeups(
        lambda: None, runs=object(), sources=object(), salt_version="synthetic-v1", worker_id="w"
    )


def test_the_flag_off_assembles_neither_the_stage_nor_the_consumer(monkeypatch):
    assert _build(monkeypatch, enabled=False) == (None, None)


def test_the_flag_on_assembles_the_consumer_and_the_tick_stage(monkeypatch):
    consumer, wakeup_pass = _build(monkeypatch, enabled=True)
    assert isinstance(consumer, ManagerRecheckConsumer)
    assert callable(wakeup_pass)


def test_the_recheck_instruction_has_no_prompt_and_no_tool():
    instruction = manager_instruction("recheck", "F05")
    assert (instruction.reference, instruction.prompt, instruction.tool_names) == (
        RECHECK_INSTRUCTION_REF,
        "",
        (),
    )
    for feature in (None, "F01", "F99"):
        with pytest.raises(InvalidValue):
            manager_instruction("recheck", feature)


def _context(**changes):
    authority = {
        "manager_stage": "recheck",
        "manager_instruction_ref": RECHECK_INSTRUCTION_REF,
        "manager_feature_id": "F05",
        "manager_case_id": "33333333-3333-4333-8333-333333333333",
        "manager_wakeup_commitment_id": "44444444-4444-4444-8444-444444444441",
    }
    authority.update(changes.pop("authority", {}))
    policy = SimpleNamespace(
        data_classification_policy_ref="manager-dc-v1",
        trace_policy_ref="metrics-only-v1",
        delegation_policy_ref=NO_DELEGATION_POLICY_REF,
        allowed_tools={},
        allowed_a0_actions=(),
    )
    for name in list(changes):
        if hasattr(policy, name):
            setattr(policy, name, changes.pop(name))
    identity = SimpleNamespace(
        authority_context=authority,
        auth_type=changes.pop("auth_type", "on_behalf_of"),
        actor_id="actor-1",
        caller_actor_id=changes.pop("caller_actor_id", "actor-1"),
    )
    return SimpleNamespace(
        **{"capability": "mgr01", "workflow": None, **changes},
        identity=identity,
        policy=policy,
    )


def test_the_private_recheck_profile_is_accepted():
    require_private_recheck_context(_context())


@pytest.mark.parametrize(
    "changes",
    [
        {"capability": "mon03"},
        {"workflow": object()},
        {"authority": {"manager_stage": "plan"}},
        {"authority": {"manager_instruction_ref": "manager.margin.v1"}},
        {"authority": {"manager_feature_id": "F01"}},
        {"authority": {"manager_case_id": 1}},
        {"allowed_tools": {"manager_margin_compute": "R0"}},
        {"allowed_a0_actions": ("notify",)},
        {"delegation_policy_ref": "delegation:F05"},
        {"trace_policy_ref": "trace-redacted-v1"},
        {"data_classification_policy_ref": "dc1"},
        {"auth_type": "service"},
        {"caller_actor_id": "someone-else"},
        {"authority": {"manager_wakeup_commitment_id": None}},
    ],
)
def test_any_other_profile_is_refused(changes):
    with pytest.raises(InvalidValue):
        require_private_recheck_context(_context(**changes))


@pytest.mark.parametrize(
    "counts,expected",
    [
        ({}, True),
        ({"tenants": 0}, False),
        ({"message_errors": 1}, False),
        ({"wakeup_errors": 1}, False),
        ({"tenant_errors": 1}, False),
    ],
)
def test_only_a_clean_tick_that_processed_a_tenant_moves_the_last_success(counts, expected):
    """PLAN68 D68-17: a tick that processed nothing proves nothing about the worker."""
    values = {"tenants": 2, "message_errors": 0, "wakeup_errors": 0, "tenant_errors": 0, **counts}
    assert runtime.manager_tick_succeeded(**values) is expected
