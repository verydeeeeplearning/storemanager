import pytest
from src.domain.services.manager_action_repetition import (
    MAX_SAME_ACTION_REPEATS,
    is_repeated_action,
)

SIGNATURE = ("WAIT", "manager_margin_evidence", "new_evidence", ())


@pytest.mark.parametrize("previous", [(), (SIGNATURE,)])
def test_first_two_choices_are_allowed(previous):
    assert MAX_SAME_ACTION_REPEATS == 2
    assert not is_repeated_action(previous, SIGNATURE)


def test_third_equal_choice_is_repeated_even_after_earlier_different_choices():
    different = ("QUERY", "manager_grant_context", None, ())
    restored = tuple(list(SIGNATURE))
    assert restored is not SIGNATURE
    assert is_repeated_action((different, SIGNATURE, SIGNATURE), restored)
    assert is_repeated_action((SIGNATURE, SIGNATURE, SIGNATURE), SIGNATURE)


@pytest.mark.parametrize(
    "different",
    [
        ("QUERY", "manager_margin_evidence", "new_evidence", ()),
        ("WAIT", "manager_grant_context", "new_evidence", ()),
        ("WAIT", "manager_margin_evidence", "owner_confirmation", ()),
        ("WAIT", "manager_margin_evidence", "new_evidence", ("sales",)),
    ],
)
def test_a_changed_action_tool_wait_or_missing_input_breaks_the_recent_streak(different):
    assert not is_repeated_action((SIGNATURE, different, SIGNATURE), SIGNATURE)
    assert not is_repeated_action((SIGNATURE, SIGNATURE), different)
