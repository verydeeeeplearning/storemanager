"""SPEC conversation-v2 section9: agent proposes, authenticated caller stays human.

External RED during the frozen full run. No DB fixtures or runtime writes.
"""

from uuid import uuid4

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor
from src.infrastructure.agents.prepared_decision_seam import PreparedDecisionDriver

from test.builders import make_run_context
from test.unit.agents.test_prepared_decision_seam import _binding, _decision


def _intent(path, actor, *, role="owner", caller=None):
    ctx = make_run_context(
        run_id=str(uuid4()),
        actor_id=actor,
        actor_role=role,
        capability="peo01",
        caller_actor_id=actor if caller is None and role != "platform_service_account" else caller,
        auth_type="platform_service_account"
        if role == "platform_service_account"
        else "on_behalf_of",
    )
    intents = []

    def stage(_run, _scope, value):
        intents.append(value)
        return str(uuid4())

    if path == "prepared":
        result = PreparedDecisionDriver(lambda *_: (_decision(ctx), _binding()), stage)(
            ctx, object()
        )
        assert result is not None and result.termination_reason == "waiting_approval"
    else:
        result = ApprovalBoundExecutor(ctx=ctx, scope=object(), stage_approval=stage).stage(
            action="합성 근무표 공유", detail="현재 승인 preview만 검토합니다."
        )
        assert result.startswith("approval:")
    assert len(intents) == 1
    return intents[0]


@pytest.mark.parametrize("path", ["prepared", "executor"])
def test_agent_proposer_is_distinct_from_the_authenticated_owner_caller(path):
    actor = str(uuid4())
    intent = _intent(path, actor)
    assert intent["requester_actor_id"] != actor, (
        "human caller must not become their own agent proposer"
    )
    assert intent["caller_actor_id"] == actor
    assert intent["auth_type"] == "on_behalf_of"


def test_both_trusted_seams_use_the_same_reserved_agent_proposer_for_different_callers():
    first, second = str(uuid4()), str(uuid4())
    prepared = _intent("prepared", first)
    executor = _intent("executor", second)
    assert prepared["requester_actor_id"] == executor["requester_actor_id"]
    assert prepared["caller_actor_id"] == first and executor["caller_actor_id"] == second


@pytest.mark.parametrize("path", ["prepared", "executor"])
def test_a_different_caller_in_frozen_human_identity_is_not_silently_relabelled(path):
    with pytest.raises(InvalidValue):
        _intent(path, str(uuid4()), caller=str(uuid4()))


@pytest.mark.parametrize("path", ["prepared", "executor"])
def test_automation_keeps_its_existing_service_principal_without_inventing_a_human_caller(path):
    actor = str(uuid4())
    intent = _intent(path, actor, role="platform_service_account")
    assert intent["requester_actor_id"] == actor
    assert intent["auth_type"] == "platform_service_account"
    assert intent["caller_actor_id"] in (None, "")
