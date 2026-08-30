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
3. 다리가 없으면(`stage_for=None`) 조용히 넘어가되, 있으면 반드시 불린다
4. 스테이징 실패가 tick 을 죽이지 않는다
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from src.infrastructure.agents.tick_driver import AgentGraphDriver, pending_executions
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL

from test.support import interrupts

_ACTION = interrupts.ACTION
_DETAIL = interrupts.DETAIL

_Interrupt = interrupts.Interrupt
_Task = interrupts.Task
_Snapshot = interrupts.Snapshot
_real_interrupt = interrupts.execution_interrupt


@dataclass
class _Claimed:
    """🔒 `ClaimedRun` 과 **같은 모양**이다.

    처음엔 `object()` 를 넘겼는데, `_stage_pending` 이 경고·예외 경로에서만
    `claimed.run_id` 를 읽어서 **정상 경로 테스트는 통과하고 실패 경로만 죽었다** —
    대역이 실물보다 얇으면 그 차이가 정확히 진단하기 어려운 자리에서 드러난다
    ([[narrow-test-runs-hide-broken-doubles]]).
    """

    run_id: str = "bf04cc55-055b-5f70-a381-8c7e2c0030a3"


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
        {"action_requests": None},
        {"action_requests": [{"name": EXECUTE_TOOL, "args": None}]},
        {"action_requests": [{"name": EXECUTE_TOOL, "args": {"action": "", "detail": _DETAIL}}]},
        {"action_requests": [{"name": EXECUTE_TOOL, "args": {"action": _ACTION, "detail": " "}}]},
    ],
)
def test_a_malformed_interrupt_is_skipped_rather_than_raising(value: Any) -> None:
    """⚠️ 여기서 예외를 내면 tick **전체**가 죽는다.

    증상이 *"승인이 안 보인다"* 가 아니라 *"에이전트가 통째로 멈춘다"* 가 되어,
    원인에서 더 멀어진다. 대신 빈 목록은 호출자가 경고로 남긴다.
    """
    assert pending_executions(_Snapshot(interrupts=(_Interrupt(value=value),))) == []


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

    driver._stage_pending(_Claimed(), object(), _Snapshot(interrupts=(_real_interrupt(),)))

    assert staged == [(_ACTION, _DETAIL)]


def test_without_a_bridge_nothing_happens_and_nothing_raises() -> None:
    """🔒 기본값은 **동작이 아니다**([[hard-fail-default-needs-a-supplier]]).

    patrol 은 `agent_execute` 자체가 없어 인터럽트가 생기지 않는다. 여기 기본 다리를
    두면 "집행 안 하는데 승인 행이 생기는" 경로가 열린다.
    """
    assert _driver().stage_for is None
    _driver()._stage_pending(_Claimed(), object(), _Snapshot(interrupts=(_real_interrupt(),)))


def test_a_failing_bridge_does_not_kill_the_tick() -> None:
    """🔒 스테이징이 실패해도 run 은 `waiting_approval` 로 남아 다음 tick 이 재시도한다.

    ⚠️ 멱등은 `ApprovalBoundExecutor` 가 진다(내용 해시가 idempotency key) — 그래서
       재시도가 승인 행을 늘리지 않는다.
    """

    def boom(_c: Any, _s: Any, _a: str, _d: str) -> None:
        raise RuntimeError("stager down")

    _driver(stage_for=boom)._stage_pending(
        _Claimed(), object(), _Snapshot(interrupts=(_real_interrupt(),))
    )


def test_an_interrupt_with_no_execution_request_is_reported_not_swallowed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """🔴 인터럽트는 있는데 집행 요청이 안 보이면 **모양이 바뀌었다는 뜻**이다.

    조용히 넘어가면 검토함이 영원히 비고 아무도 이유를 모른다 — 그것이 이 Phase 가
    고친 결함의 정확한 형태다.
    """
    staged: list[Any] = []
    driver = _driver(stage_for=lambda *a: staged.append(a))

    with caplog.at_level("WARNING"):
        driver._stage_pending(
            _Claimed(), object(), _Snapshot(interrupts=(_real_interrupt("draft"),))
        )

    assert staged == []
    assert any(EXECUTE_TOOL in record.getMessage() for record in caplog.records), (
        "집행 요청을 못 찾았는데 경고가 없다 — 다음 사람이 원인에 닿을 방법이 없다"
    )
