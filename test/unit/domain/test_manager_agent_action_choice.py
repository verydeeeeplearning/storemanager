from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_action_choice import (
    ManagerAgentActionChoiceOutcome,
    ManagerAgentActionSignature,
    action_choice_token,
)
from src.domain.errors import InvalidValue
from src.domain.services.manager_action_repetition import is_repeated_action


def signature(**changes):
    values = dict(
        tool_name="manager_margin_evidence",
        kind="READ",
        wait_condition="unknown:2026-10-09",
        missing_inputs=("input:cost_coverage",),
    )
    values.update(changes)
    return ManagerAgentActionSignature(**values)


def test_two_real_equal_selections_allow_the_third_to_require_handover():
    current = signature()
    assert not is_repeated_action([], current)
    assert not is_repeated_action([current], current)
    assert is_repeated_action([current, current], current)
    assert not is_repeated_action([current, signature(missing_inputs=())], current)
    assert not is_repeated_action(
        [current, signature(wait_condition="complete:2026-10-09")], current
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"tool_name": "memory_edit"},
        {"missing_inputs": ["input:date"]},
        {"missing_inputs": ("private question text",)},
        {"kind": "user text"},
        {"kind": "REPORT"},
    ],
)
def test_signature_contains_closed_server_business_metadata_only(changes):
    with pytest.raises(InvalidValue):
        signature(**changes)


def test_server_selection_tokens_are_required_and_bounded():
    assert action_choice_token("server-ai-message:1", "selection_id") == "server-ai-message:1"
    for value in (None, "", " ", "a" * 201):
        with pytest.raises(InvalidValue):
            action_choice_token(value, "selection_id")


def test_handover_outcome_requires_actual_result_ref_and_case_version():
    choice_id = str(uuid4())
    continue_result = ManagerAgentActionChoiceOutcome(choice_id, False)
    assert continue_result.result_ref is None and continue_result.case_version is None
    result = ManagerAgentActionChoiceOutcome(choice_id, True, "manager-agent-handover:actual", 3)
    assert result.handed_over and result.case_version == 3
    for values in ((choice_id, True), (choice_id, True, "", 3), (choice_id, False, "forged", 3)):
        with pytest.raises(InvalidValue):
            ManagerAgentActionChoiceOutcome(*values)
