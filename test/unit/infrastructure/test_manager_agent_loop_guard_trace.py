"""P71 loop: 한도에 닿아 사람에게 넘긴 매니저 run 은 trace 에 그 이유가 남는다 (결정 D2-4 4번).

인계로 끝난 run 은 `cancelled` 로 닫히고, `cancelled` 는 `guardrail.block` 을 내는 종료 사유가
아니다. 그래서 한도 때문에 멈췄는데 trace 에는 '그냥 취소'로만 보였다. 인계 영수증의 호출 id 가
한도 이유를 담고 있으므로, 그 이유를 C04 가 연 `guardrail.block` 경로로 낸다.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from src.domain.services.loop_limits import (
    FOLLOWUP_RATE,
    LOOP_GUARD_TERMINATION,
    REPEATED_FOLLOWUP,
    followup_loop_call_id,
)
from src.infrastructure.composition.manager_agent import _record_loop_guard_block
from test.builders import make_run_context


class _Tracer:
    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict]] = []

    def record_guarded(self, ctx, event_name, logical_key, **kwargs):
        self.events.append((event_name, logical_key, kwargs))

    def record_many_guarded(self, ctx, specs):
        raise AssertionError("loop guard 는 이벤트 하나만 낸다")


def _services(receipt):
    return SimpleNamespace(followups=SimpleNamespace(terminal_receipt=lambda ctx: receipt))


def _receipt(context, call_id, *, action="handover"):
    return SimpleNamespace(
        run_id=context.identity.run_id,
        action=action,
        tool_call_id=call_id,
        terminal=True,
    )


@pytest.mark.parametrize(
    ("call_id", "reason"),
    [
        ("repeated-action:abc", "repeated_action"),
        ("framework-limit:model_calls", "model_calls"),
        ("framework-limit:repeated_tool_calls", "repeated_tool_calls"),
        ("framework-limit:no_progress_turns", "no_progress_turns"),
        ("framework-limit:subagent_calls", "subagent_calls"),
        (followup_loop_call_id(REPEATED_FOLLOWUP, "d1"), REPEATED_FOLLOWUP),
        (followup_loop_call_id(FOLLOWUP_RATE, "d2"), FOLLOWUP_RATE),
    ],
)
def test_a_loop_guard_handover_leaves_a_guardrail_block_with_its_reason(call_id, reason):
    context = make_run_context(capability="mgr01")
    tracer = _Tracer()

    _record_loop_guard_block(tracer, _services(_receipt(context, call_id)), context, "run-1")

    assert tracer.events == [
        (
            "guardrail.block",
            "agent:run:run-1:loop-guard",
            {
                "payload_ref": f"loop-guard:{reason}",
                "termination_reason": LOOP_GUARD_TERMINATION[reason],
            },
        )
    ]


@pytest.mark.parametrize("call_id", ["call-1", "needs-human-call", "repeated-actionX"])
def test_an_ordinary_handover_is_not_reported_as_a_loop_guard(call_id):
    context = make_run_context(capability="mgr01")
    tracer = _Tracer()

    _record_loop_guard_block(tracer, _services(_receipt(context, call_id)), context, "run-1")

    assert tracer.events == []


def test_no_receipt_and_other_runs_receipts_leave_nothing():
    context = make_run_context(capability="mgr01")
    tracer = _Tracer()
    other = SimpleNamespace(
        run_id="another-run", action="handover", tool_call_id="repeated-action:x", terminal=True
    )

    _record_loop_guard_block(tracer, _services(None), context, "run-1")
    _record_loop_guard_block(tracer, _services(other), context, "run-1")

    assert tracer.events == []


def test_a_failing_receipt_read_never_breaks_the_run():
    context = make_run_context(capability="mgr01")
    tracer = _Tracer()

    def boom(ctx):
        raise RuntimeError("storage down")

    services = SimpleNamespace(followups=SimpleNamespace(terminal_receipt=boom))

    _record_loop_guard_block(tracer, services, context, "run-1")

    assert tracer.events == []


def test_the_guardrail_block_is_reachable_from_the_operational_drive_path():
    """배선 센서: 운영 run 구동 경로가 종결 기록 앞에서 이 함수를 부른다."""
    import inspect

    from src.infrastructure.composition import manager_agent

    source = inspect.getsource(manager_agent._drive_manager_agent)
    assert source.index("_record_loop_guard_block") < source.index("_record_terminal_events")
