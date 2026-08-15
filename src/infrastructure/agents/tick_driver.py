"""도너 그래프를 `/tick`의 `GraphDriver` 자리에 결속하는 접합부.

PLAN: PLAN_45 Phase 3.2 · PLAN_27 A.11 · PLAN_34 A.5

`/tick`이 요구하는 계약은 하나다:

    GraphDriver = Callable[[ClaimedRun, TenantScope], DriveOutcome]

**INV-1 3분기는 다시 발명하지 않는다.** PLAN_44가 지운 `runtime/graph_driver.py`가
크래시창 멱등을 이렇게 풀었고, 그 논리는 그래프 모양에 의존하지 않는다:

| snapshot | 의미 | 처리 |
|---|---|---|
| `next != ()` + interrupt | 승인 대기 | 결정 없으면 **재invoke 0**, 있으면 `Command(resume=…)` |
| `next == ()` ∧ `created_at` 있음 | 이미 완료 | **재invoke 금지** — 멱등 done(중복 0) |
| `next == ()` ∧ `created_at` 없음 | 최초 | fresh 초기 입력 invoke |

`next`만으론 never-run과 completed가 둘 다 `()`라 구별할 수 없어 `created_at`으로 나눈다.
이 분기가 없으면 invoke 커밋 직후 죽은 run이 다음 tick에 **두 번째 모델콜과 두 번째
외부효과**를 낸다.

옛 driver의 `_terminal_outcome`은 가져오지 않았다 — 그쪽은 삭제된 capability 그래프의
상태 필드(`needs_approval`·`async_job_ref`·`side_effect_ref`)를 읽는다. 도너 상태는
형상이 다르므로 그 해석을 그대로 옮기면 **없는 필드를 읽고 조용히 completed**가 된다.

**thread_id는 `{tenant_id}:{run_id}`다**(`checkpoint_thread_id`). DB 함수
`storeos_checkpoint_thread_tenant()`가 SQL에서 이 형식을 강제하므로, 어긋나면 RLS가 막는다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langgraph.types import Command

from src.domain.errors import DomainError, InvalidValue
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.infrastructure.app_env import env_int
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.tick import DriveOutcome

_log = logging.getLogger(__name__)

DEFAULT_RECURSION_LIMIT = 60
"""LangGraph 그래프 스텝 상한. 도너 `ModelCallBudget`과 겹으로 폭주를 막는다."""

_RECURSION_LIMIT = env_int("AGENT_RECURSION_LIMIT", DEFAULT_RECURSION_LIMIT)


@dataclass(frozen=True)
class AgentGraphDriver:
    """도너 deep agent 그래프를 한 tick만큼 구동한다."""

    graph: Any
    """`create_deep_agent(...)` 산출 `CompiledStateGraph`."""

    context_for: Callable[[ClaimedRun, Any], Any]
    """(claimed, scope) -> 도너 `StoreOsContext`. 매장 스코프는 **코드가** 정한다."""

    initial_input: Callable[[ClaimedRun, Any], dict[str, Any]]
    """(claimed, scope) -> 최초 invoke 입력. 이 run이 무엇을 하는지는 호출자가 안다."""

    resume_for: Callable[[ClaimedRun, Any], Any | None] = lambda _c, _s: None
    """(claimed, scope) -> 승인 결정(없으면 None). INV-3 tri-state를 그대로 받는다."""

    def __call__(self, claimed: ClaimedRun, scope: Any) -> DriveOutcome:
        tenant_id = getattr(scope, "tenant_id", None)
        if not tenant_id:
            # 스코프 없는 구동은 체크포인트를 테넌트에 결속할 수 없다 — 조용히 넘어가지 않는다.
            raise InvalidValue("agent graph driver requires a tenant-bound scope")
        config = {
            "configurable": {"thread_id": checkpoint_thread_id(tenant_id, claimed.run_id)},
            "recursion_limit": _RECURSION_LIMIT,
        }
        context = self.context_for(claimed, scope)

        snapshot = self.graph.get_state(config)
        if snapshot.next:
            if not _has_interrupt(snapshot):
                # 진행 중이지만 인터럽트는 아니다 — 다음 tick이 이어받는다.
                return DriveOutcome(
                    done=False, event_name="agent.pending", termination_reason="running"
                )
            decisions = hitl_decisions(self.resume_for(claimed, scope), _interrupt_count(snapshot))
            if decisions is None:
                # 🔒 결정이 없으면 **재invoke하지 않는다**. durable interrupt를 그대로 보존한다 —
                # 여기서 다시 부르면 승인 없이 루프가 한 발 더 나간다.
                return DriveOutcome(
                    done=False,
                    event_name="agent.waiting",
                    termination_reason="waiting_approval",
                )
            payload: Any = Command(resume=decisions)
        elif snapshot.created_at is not None:
            # INV-1: history는 있는데 next==() → 이미 완료. 재invoke 없이 멱등 종료.
            return _terminal(snapshot)
        else:
            payload = self.initial_input(claimed, scope)

        try:
            self.graph.invoke(payload, config, context=context)
        except Exception as exc:
            raise _sanitized(exc) from None

        final = self.graph.get_state(config)
        if final.next:
            if _has_interrupt(final):
                return DriveOutcome(
                    done=False,
                    event_name="agent.interrupted",
                    termination_reason="waiting_approval",
                )
            return DriveOutcome(
                done=False, event_name="agent.pending", termination_reason="running"
            )
        return _terminal(final)


_RESUME_TO_DECISION = {"yes": "approve", "no": "reject"}


def hitl_decisions(resume: str | None, hanging_calls: int) -> dict[str, Any] | None:
    """INV-3 tri-state를 도너 HITL이 이해하는 형태로 옮긴다 (PLAN_45 Phase 3.4 C1).

    실측(2026-08-14): `HumanInTheLoopMiddleware`는 resume 값을
    `{"decisions": [{"type": "approve"|"reject"}, …]}`로 읽는다. `approval_reader`가 내는
    `"yes"`/`"no"`를 그대로 넘기면 `TypeError: string indices must be integers`로 깨진다 —
    Phase 3.2/3.3이 실제로 이 상태였다. bare `interrupt()` 그래프로만 테스트해서 못 잡았다.

    결정 수는 **중단된 tool call 수와 같아야** 한다(다르면 미들웨어가 ValueError).

    🔒 미결(`None`)은 미결로 남긴다. 모르는 신호는 승인으로 해석하지 않고 거부한다 —
    "모르겠으면 통과"는 승인 게이트를 없애는 것과 같다.
    """
    if resume is None:
        return None
    decision = _RESUME_TO_DECISION.get(str(resume))
    if decision is None:
        raise InvalidValue(f"unknown resume signal {resume!r} — 승인 신호는 yes/no뿐이다(INV-3)")
    return {"decisions": [{"type": decision} for _ in range(max(1, hanging_calls))]}


def _interrupt_count(snapshot: Any) -> int:
    """중단된 tool call 수. 미들웨어가 결정 수와 대조하므로 틀리면 ValueError로 드러난다.

    ⚠️ `snapshot.interrupts`와 `task.interrupts`는 **같은 인터럽트를 두 곳에서** 보여준다
    (실측: 각각 1, 합치면 2, 실제 필요 수는 1). 더하면 결정을 두 배로 만들어 재개가
    깨진다 — 처음에 그렇게 짰다가 미들웨어가 잡았다.
    """
    per_task = sum(
        len(getattr(task, "interrupts", ()) or ()) for task in getattr(snapshot, "tasks", ())
    )
    return per_task or len(getattr(snapshot, "interrupts", ()) or ())


class AgentNodeFailure(DomainError):
    """도너 그래프 내부 실패 — **원본 메시지를 싣지 않는다** (PLAN_45 Phase 3.4 C6).

    도너 노드·툴·서드파티 예외의 메시지에는 매장 데이터가 섞일 수 있다. tick의 테넌트
    격리 로거는 `str(exc)`를 남기므로, 그대로 올려보내면 로그가 유출 경로가 된다.
    골격 `safe_graph_node`가 같은 이유로 노드 이름만 남기는 것과 같은 규칙이다.
    """


def _sanitized(exc: Exception) -> Exception:
    """그래프 밖으로 나가는 예외를 살균한다.

    우리가 작성한 `DomainError`는 메시지를 **우리가 지었으므로** 그대로 통과시킨다
    (`ModelCallBlocked`의 차단 사유처럼 진단에 필요한 정보를 잃지 않는다). 그 밖의
    예외는 **종류만** 남긴다 — 분류는 가능하되 내용은 새지 않는다.
    """
    if isinstance(exc, DomainError):
        return exc
    return AgentNodeFailure(f"agent graph failed inside a node ({type(exc).__name__})")


def _has_interrupt(snapshot: Any) -> bool:
    if getattr(snapshot, "interrupts", ()):
        return True
    return any(getattr(task, "interrupts", ()) for task in getattr(snapshot, "tasks", ()))


def _terminal(snapshot: Any) -> DriveOutcome:
    """완료 스냅샷 → terminal outcome.

    실패한 task가 남아 있으면 완료로 위장하지 않는다 — 그러면 오류가 성공으로 기록된다.
    """
    for task in getattr(snapshot, "tasks", ()):
        error = getattr(task, "error", None)
        if error is not None:
            # 종료 전 반드시 표면화한다. 없으면 일시 오류가 무음으로 terminal 전이된다.
            _log.warning("agent graph task failed; terminalizing run: %s", type(error).__name__)
            return DriveOutcome(done=True, event_name="agent.failed", termination_reason="failed")
    return DriveOutcome(done=True, event_name="agent.completed", termination_reason="completed")
