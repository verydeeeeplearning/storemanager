"""HITL 인터럽트는 **검토함 행이 되어야** 한다 (PLAN_58 Phase 7).

## 🔴 무엇이 비어 있었나 — 두 메커니즘이 서로를 막고 있었다

설계 의도는 명시돼 있었다: *"concierge 는 `agent_execute` 를 HITL 로 감싼다. Store OS
에서는 그 인터럽트가 정지가 아니라 **승인 대기**다 — 검토함이 비동기로 사람을
데려온다"*(`composition._default_agent_graph`).

그런데 검토함 행을 만드는 **유일한 생산자**는 `ApprovalBoundExecutor.stage()` 이고,
그것은 **도구 안**에 있다. `HumanInTheLoopMiddleware` 는 도구가 **실행되기 전에**
멈추므로 그 코드에 영영 닿지 않는다.

실측(2026-08-26, `exe01` 첫 실 run):

| 무엇 | 값 |
|---|---|
| `graph_runs.status` | `waiting_approval` |
| `approval_requests` | **0행** |
| `resume_for` 가 찾는 결정 | 영원히 없음 |

⚠️ **양쪽 다 조용하다.** 예외도, 빈 목록 배지도, 로그 한 줄도 없다. run 은 "승인
대기" 라고 말하고 검토함은 "승인할 것이 없다" 고 말하는데 **둘 다 자기 관점에서는
참**이다. 이 조합은 화면만 봐서는 진단할 수 없다.

## 🔒 왜 이 결함이 지금까지 도달 불가였나

`EXECUTING_CAPABILITIES` 가 비어 있어 concierge 가 **한 번도 조립되지 않았다.**
집행을 켜는 순간 드러나는 결함이었고, 그래서 "켜기" 와 "이 다리" 는 같은 작업이다.

## 이 파일이 지키는 것

1. 인터럽트 스냅샷에서 집행 요청을 **읽어낼 수 있다** (모양이 바뀌면 빨개진다)
2. 집행 도구가 **아닌** 인터럽트는 승인 행이 되지 않는다
3. 집행 요청은 저장 다리가 없거나 손상되면 명시적으로 실패한다
4. 저장 실패는 승인 대기로 위장하지 않는다 (PLAN_66 RUN-02)
"""

from __future__ import annotations

from typing import Any

import pytest
from src.infrastructure.agents.tick_driver import (
    AgentGraphDriver,
    AgentNodeFailure,
    pending_executions,
)
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.run_queue import ClaimedRun

from test.support import interrupts

_ACTION = interrupts.ACTION
_DETAIL = interrupts.DETAIL

_Interrupt = interrupts.Interrupt
_Task = interrupts.Task
_Snapshot = interrupts.Snapshot
_real_interrupt = interrupts.execution_interrupt


def _claimed() -> ClaimedRun:
    return ClaimedRun(
        run_id="bf04cc55-055b-5f70-a381-8c7e2c0030a3", run_version=0, status="running"
    )


# ── 파서 ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "snapshot",
    [
        _Snapshot(interrupts=(_real_interrupt(),)),
        _Snapshot(tasks=(_Task(interrupts=(_real_interrupt(),)),)),
    ],
    ids=["snapshot-level", "task-level"],
)
def test_the_execution_request_is_readable_from_either_place(snapshot: _Snapshot) -> None:
    """🔒 LangGraph 는 인터럽트를 **두 자리** 중 하나에 싣는다.

    한쪽만 읽으면 절반의 run 에서 승인 행이 안 생기고, 그 절반은 재현이 안 된다.
    """
    assert pending_executions(snapshot) == [(_ACTION, _DETAIL)]


def test_a_non_execution_interrupt_never_becomes_an_approval() -> None:
    """🔒 HITL 을 다른 도구로 넓히면 그 인터럽트까지 승인 행이 된다 — 승인 화면에
    **집행이 아닌 것**이 섞이고, 점주는 그것도 집행으로 읽는다."""
    assert pending_executions(_Snapshot(interrupts=(_real_interrupt("draft"),))) == []


@pytest.mark.parametrize(
    "value",
    [
        None,
        "문자열",
        {"question": "Approve?"},
    ],
)
def test_a_generic_interrupt_does_not_require_an_execution_bridge(value: Any) -> None:
    assert pending_executions(_Snapshot(interrupts=(_Interrupt(value=value),))) == []


@pytest.mark.parametrize(
    "value",
    [
        {"action_requests": None},
        {"action_requests": []},
        {"action_requests": "bad-envelope"},
        {"action_requests": {"name": EXECUTE_TOOL}},
        {"action_requests": [None]},
        {"action_requests": [{"name": EXECUTE_TOOL, "args": None}]},
        {"action_requests": [{"name": EXECUTE_TOOL, "args": {"action": "", "detail": _DETAIL}}]},
        {"action_requests": [{"name": EXECUTE_TOOL, "args": {"action": _ACTION, "detail": " "}}]},
        {"action_requests": [{"name": EXECUTE_TOOL, "args": {"action": None, "detail": _DETAIL}}]},
        {"action_requests": [{"name": EXECUTE_TOOL, "args": {"action": 12, "detail": _DETAIL}}]},
        {"action_requests": [{"name": EXECUTE_TOOL, "args": {"action": _ACTION, "detail": False}}]},
    ],
)
def test_a_malformed_execution_interrupt_is_an_explicit_failure(value: Any) -> None:
    with pytest.raises(AgentNodeFailure, match="approval staging"):
        pending_executions(_Snapshot(interrupts=(_Interrupt(value=value),)))


# ── 다리 ────────────────────────────────────────────────────────────────────


def _driver(**kwargs: Any) -> AgentGraphDriver:
    return AgentGraphDriver(
        graph=object(),
        context_for=lambda _c, _s: None,
        initial_input=lambda _c, _s: {},
        **kwargs,
    )


def test_the_bridge_is_called_with_the_agents_own_words() -> None:
    """🔒 승인 화면에 뜨는 문장은 **에이전트가 쓴 것**이어야 한다.

    여기서 요약하거나 다시 쓰면, 점주가 승인한 문장과 실제로 나갈 문장이 갈린다.
    """
    staged: list[tuple[str, str]] = []
    driver = _driver(stage_for=lambda _c, _s, action, detail: staged.append((action, detail)))

    driver._stage_pending(_claimed(), object(), _Snapshot(interrupts=(_real_interrupt(),)))

    assert staged == [(_ACTION, _DETAIL)]


def test_an_execution_request_without_a_bridge_fails_explicitly() -> None:
    assert _driver().stage_for is None
    with pytest.raises(AgentNodeFailure, match="approval staging"):
        _driver()._stage_pending(_claimed(), object(), _Snapshot(interrupts=(_real_interrupt(),)))


def test_a_failing_bridge_propagates_a_sanitized_retryable_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:

    def boom(_c: Any, _s: Any, _a: str, _d: str) -> None:
        raise RuntimeError("secret-db-error@example.com")

    with pytest.raises(AgentNodeFailure, match="approval staging") as raised:
        _driver(stage_for=boom)._stage_pending(
            _claimed(), object(), _Snapshot(interrupts=(_real_interrupt(),))
        )
    assert "secret-db-error" not in str(raised.value)
    assert "secret-db-error" not in caplog.text
    assert raised.value.__suppress_context__


def test_a_wired_bridge_with_no_execution_request_fails_without_parking() -> None:
    staged: list[Any] = []
    driver = _driver(stage_for=lambda *a: staged.append(a))

    with pytest.raises(AgentNodeFailure, match="approval staging"):
        driver._stage_pending(
            _claimed(), object(), _Snapshot(interrupts=(_real_interrupt("draft"),))
        )

    assert staged == []


def test_duplicate_snapshot_and_task_interrupts_are_staged_once() -> None:
    request = _real_interrupt()
    staged: list[Any] = []
    _driver(stage_for=lambda *args: staged.append(args))._stage_pending(
        _claimed(),
        object(),
        _Snapshot(interrupts=(request,), tasks=(_Task(interrupts=(request,)),)),
    )
    assert len(staged) == 1


def test_staging_preserves_the_exact_tool_payload_including_whitespace() -> None:
    staged: list[tuple[str, str]] = []
    action, detail = f" {_ACTION} ", f"\n{_DETAIL}\n"
    _driver(stage_for=lambda _c, _s, a, d: staged.append((a, d)))._stage_pending(
        _claimed(),
        object(),
        _Snapshot(interrupts=(_real_interrupt(action=action, detail=detail),)),
    )
    assert staged == [(action, detail)]


def test_distinct_requests_fail_before_creating_a_partial_single_run_approval() -> None:
    staged: list[Any] = []
    snapshot = _Snapshot(
        interrupts=(_real_interrupt(), _real_interrupt(action="second", detail="second detail"))
    )
    with pytest.raises(AgentNodeFailure, match="approval staging"):
        _driver(stage_for=lambda *args: staged.append(args))._stage_pending(
            _claimed(), object(), snapshot
        )
    assert staged == []


def test_two_real_calls_with_equal_arguments_are_not_snapshot_metadata_duplicates() -> None:
    request = _real_interrupt()
    request.value["action_requests"].append(dict(request.value["action_requests"][0]))
    staged: list[Any] = []
    with pytest.raises(AgentNodeFailure, match="multiple_requests"):
        _driver(stage_for=lambda *args: staged.append(args))._stage_pending(
            _claimed(), object(), _Snapshot(interrupts=(request,))
        )
    assert staged == []
