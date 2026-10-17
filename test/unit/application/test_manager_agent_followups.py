"""Agent mutations never invent authority, facts, attestations or tool call IDs."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.manager_agent_followups import ManagerAgentFollowups
from src.domain.errors import InvalidValue, PermissionDenied

from test.builders import make_run_context


def service(*, deny=False):
    calls = []

    def current(context):
        calls.append(("authority", context))
        if deny:
            raise PermissionDenied("current run denied")

    def record(context, case_id, summary, tool_call_id):
        calls.append(("record", context, case_id, summary, tool_call_id))
        return "stored"

    repository = SimpleNamespace(record_result=record)
    return ManagerAgentFollowups(repository, assert_current=current), calls


def test_current_authority_precedes_actual_repository_mutation():
    use_case, calls = service()
    context = make_run_context(capability="mgr01")
    case_id = str(uuid4())
    assert use_case.record_result(context, case_id, "확인 결과", "runtime-call") == "stored"
    assert [item[0] for item in calls] == ["authority", "record"]
    assert calls[-1][1:] == (context, case_id, "확인 결과", "runtime-call")


def test_current_denial_executes_no_repository_method():
    use_case, calls = service(deny=True)
    with pytest.raises(PermissionDenied):
        use_case.record_result(make_run_context(), str(uuid4()), "확인 결과", "call")
    assert [item[0] for item in calls] == ["authority"]


def test_completion_api_has_no_model_fact_or_attestation_arguments():
    import inspect

    assert tuple(inspect.signature(ManagerAgentFollowups.complete_case).parameters) == (
        "self",
        "context",
        "case_id",
        "tool_call_id",
    )


def test_automatic_limit_handoff_only_accepts_framework_limit_codes():
    use_case, _ = service()
    with pytest.raises(InvalidValue):
        use_case.handover_after_limit(make_run_context(), "invented_completion")


def test_schedule_passes_the_reviewed_timestamp_without_reinterpreting_it():
    calls = []
    due = datetime.now(UTC) + timedelta(hours=1)
    repository = SimpleNamespace(schedule_check=lambda *args: calls.append(args) or "promise")
    use_case = ManagerAgentFollowups(repository, assert_current=lambda ctx: None)
    context, case_id = make_run_context(), str(uuid4())
    assert use_case.schedule_check(context, case_id, due, "call") == "promise"
    assert calls == [(context, case_id, due, "call")]


def test_automatic_limit_handoff_accepts_every_framework_limit_kind():
    from src.domain.services.loop_limits import FRAMEWORK_LIMIT_KINDS

    calls = []
    repository = SimpleNamespace(handover_after_limit=lambda ctx, reason: calls.append(reason))
    use_case = ManagerAgentFollowups(repository, assert_current=lambda ctx: None)

    for kind in sorted(FRAMEWORK_LIMIT_KINDS):
        use_case.handover_after_limit(make_run_context(), kind)

    assert sorted(calls) == sorted(FRAMEWORK_LIMIT_KINDS)
    assert "subagent_calls" in FRAMEWORK_LIMIT_KINDS
