from types import SimpleNamespace

import pytest
from src.application.use_cases.consume_manager_agent_inputs import ManagerAgentInputConsumption
from src.infrastructure.composition.manager_agent import (
    _handover_after_framework_limit,
    _with_check_activation_outcomes,
)
from src.infrastructure.runtime.tick import DriveOutcome
from test.builders import make_run_context


@pytest.mark.parametrize(
    "kind", ["model_calls", "repeated_tool_calls", "no_progress_turns", "subagent_calls"]
)
def test_a_real_framework_limit_hands_over_case_before_the_run_is_cancelled(kind):
    context = make_run_context(capability="mgr01")
    calls = []
    receipt = SimpleNamespace(
        terminal=True,
        action="handover",
        run_id=context.identity.run_id,
        producer_run_version=context.run_version,
        producer_lease_owner=context.lease_owner,
        result_ref="manager-agent-handover:verified",
        own_run_stop=True,
    )
    followups = SimpleNamespace(
        handover_after_limit=lambda ctx, reason: calls.append((ctx, reason)) or object(),
        terminal_receipt=lambda ctx: receipt,
    )
    before = DriveOutcome(True, f"agent.limit.{kind}", termination_reason="failed")
    after = _handover_after_framework_limit(SimpleNamespace(followups=followups), context, before)
    assert calls == [(context, kind)]
    assert (
        after.done
        and after.event_name == before.event_name
        and after.termination_reason == "cancelled"
    )
    assert after.payload_ref == receipt.result_ref


@pytest.mark.parametrize(
    "outcome",
    [
        DriveOutcome(False, "manager.request_window", termination_reason="running"),
        DriveOutcome(True, "agent.completed"),
        DriveOutcome(True, "agent.failed", termination_reason="failed"),
    ],
)
def test_other_boundaries_do_not_invent_a_case_handover(outcome):
    assert (
        _handover_after_framework_limit(SimpleNamespace(), make_run_context(), outcome) is outcome
    )


def test_tick_reports_failed_check_activation_alongside_actual_due_failures():
    due = ManagerAgentInputConsumption(
        claimed=2,
        runs=1,
        outcomes=(("due-one", "created:actual-run"),),
        errors=(("due-two", "PermissionDenied"),),
    )
    reported = _with_check_activation_outcomes(
        due,
        (("check-one", "registered"), ("check-two", "failed"), ("check-three", "skipped")),
    )
    assert reported.claimed == 2 and reported.runs == 1
    assert reported.outcomes == (
        ("check-one", "registered"),
        ("check-two", "failed"),
        ("check-three", "skipped"),
        ("due-one", "created:actual-run"),
    )
    assert reported.errors == (
        ("check-two", "check_activation_failed"),
        ("due-two", "PermissionDenied"),
    )
