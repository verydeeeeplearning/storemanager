"""Manager completion assessment is an explicit transition, not a forged lifecycle."""

from dataclasses import replace

import pytest
from src.domain.entities.operation_session import OperationItemStatus, OperationSessionState
from src.domain.errors import IllegalTransition

from test.unit.exe.test_operation_session import NOW
from test.unit.exe.test_operation_session_dependencies import result, session


def collected():
    value = session()
    value = value.record_result(result=result(value, 0), now=NOW)
    value = value.record_result(result=result(value, 1), now=NOW)
    return replace(value, lifecycle=OperationSessionState.COLLECTING)


def test_full_completion_has_explicit_assessment_then_closed_versions():
    value = collected()
    assessed = value.assess_completion(now=NOW)
    assert assessed.lifecycle is OperationSessionState.ASSESSING
    assert assessed.version == value.version + 1
    closed = assessed.close(now=NOW)
    assert closed.lifecycle is OperationSessionState.CLOSED
    assert closed.version == value.version + 2
    assert closed.template_sha256 == value.template_sha256
    assert closed.template_items == value.template_items
    assert closed.item_results == value.item_results


@pytest.mark.parametrize(
    "status",
    [OperationItemStatus.MISSING, OperationItemStatus.UNCERTAIN, OperationItemStatus.REJECTED],
)
def test_incomplete_collection_cannot_enter_completion_assessment(status):
    value = collected()
    value = replace(
        value, item_results=(value.item_results[0], replace(value.item_results[1], status=status))
    )
    with pytest.raises(IllegalTransition):
        value.assess_completion(now=NOW)


@pytest.mark.parametrize(
    "lifecycle",
    [
        OperationSessionState.SCHEDULED,
        OperationSessionState.OPEN,
        OperationSessionState.CLOSED,
        OperationSessionState.CANCELLED,
    ],
)
def test_assessment_is_not_an_alternate_start_or_terminal_reopening(lifecycle):
    with pytest.raises(IllegalTransition):
        replace(collected(), lifecycle=lifecycle).assess_completion(now=NOW)


@pytest.mark.parametrize(
    "method,lifecycle",
    [
        ("assess_completion", OperationSessionState.COLLECTING),
        ("close", OperationSessionState.ASSESSING),
        ("close", OperationSessionState.EXCEPTION),
    ],
)
def test_a_partial_result_set_cannot_be_assessed_or_closed(method, lifecycle):
    value = collected()
    value = replace(value, lifecycle=lifecycle, item_results=value.item_results[:1])
    with pytest.raises(IllegalTransition):
        getattr(value, method)(now=NOW)


def test_existing_assessed_and_exception_close_still_take_one_version():
    for lifecycle in [OperationSessionState.ASSESSING, OperationSessionState.EXCEPTION]:
        value = replace(collected(), lifecycle=lifecycle)
        assert value.close(now=NOW).version == value.version + 1
