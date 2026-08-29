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
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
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

    stage_for: Callable[[ClaimedRun, Any, str, str], None] | None = None
    """(claimed, scope, action, detail) -> 검토함에 승인 행을 만든다 (PLAN_58 Phase 7).

    ## 🔴 이것이 없는 동안 run 은 **영원히** `waiting_approval` 이었다

    설계 의도는 *"인터럽트가 정지가 아니라 **승인 대기**다 — 검토함이 비동기로 사람을
    데려온다"* 였다(`composition._default_agent_graph`). 그런데 검토함 행을 만드는
    유일한 생산자는 `ApprovalBoundExecutor.stage()` 이고 **그것은 도구 안에 있다.**
    HITL 은 도구가 **실행되기 전에** 멈추므로 그 코드에 영영 닿지 않는다.

    실측(2026-08-26, exe01 첫 실 run): `graph_runs.status='waiting_approval'` ·
    `approval_requests` **0행**. `resume_for` 는 없는 행을 계속 조회하고, 사람은 승인할
    것을 보지 못한다. **양쪽 다 조용하다** — 오류도, 빈 목록 배지도 없다.

    🔒 그래서 다리를 **인터럽트 쪽**에 놓는다. 도구를 실행시켜 행을 만들게 하면
       (HITL 을 끄면) 승인 전에 도구가 도는 것이라 경계 자체가 사라진다.

    🔒 멱등은 `ApprovalBoundExecutor` 가 이미 진다 — `idempotency_key` 가 payload 내용
       해시라 같은 (action, detail) 은 같은 행이다. 그래서 매 tick 다시 불러도 안전하다.

    `None` 이면 다리가 없다 — 기본값을 동작으로 두지 않는다
    ([[hard-fail-default-needs-a-supplier]]).
    """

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
                # 🔴 다만 **승인 행은 만들어 둔다**(PLAN_58 Phase 7). 없으면 사람이 승인할
                #    것을 보지 못해 이 분기가 영원히 반복된다.
                self._stage_pending(claimed, scope, snapshot)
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
                # 🔴 인터럽트가 **처음 생기는** 자리다. 여기서 행을 만들지 않으면 다음
                #    tick 까지 검토함이 비어 있고, 그 사이 화면은 "자동 처리 중" 만 보여
                #    준다 — 점주는 무엇을 기다리는지 알 수 없다.
                self._stage_pending(claimed, scope, final)
                return DriveOutcome(
                    done=False,
                    event_name="agent.interrupted",
                    termination_reason="waiting_approval",
                )
            return DriveOutcome(
                done=False, event_name="agent.pending", termination_reason="running"
            )
        return _terminal(final)

    def _stage_pending(self, claimed: ClaimedRun, scope: Any, snapshot: Any) -> None:
        """인터럽트에 걸린 집행 요청을 검토함 행으로 옮긴다 (PLAN_58 Phase 7).

        🔒 **판정을 죽이지 않는다.** 스테이징이 실패해도 run 은 `waiting_approval` 로
           남는다 — 다음 tick 이 다시 시도한다(멱등). 여기서 예외를 올리면 인터럽트가
           보존된 채 tick 이 죽어, 증상이 원인을 전혀 안 닮는다.
        """
        if self.stage_for is None:
            return
        pending = pending_executions(snapshot)
        if not pending:
            # ⚠️ 인터럽트는 있는데 집행 요청이 안 보인다 = 모양이 바뀌었다는 뜻이다.
            #    조용히 넘어가면 검토함이 영원히 비고 아무도 이유를 모른다.
            _log.warning(
                "run %s interrupted but no %s request was found in the snapshot",
                claimed.run_id,
                EXECUTE_TOOL,
            )
            return
        for action, detail in pending:
            try:
                self.stage_for(claimed, scope, action, detail)
            except Exception:
                _log.exception("failed to stage approval for run %s", claimed.run_id)


def pending_executions(snapshot: Any) -> list[tuple[str, str]]:
    """인터럽트에 걸려 있는 집행 요청들 → `(action, detail)`.

    🥇 모양은 **실측**이다(2026-08-26, exe01 첫 실 run 의 체크포인트를 디코드):
       `Interrupt.value = {"action_requests": [{"name": "agent_execute",
       "args": {"store_id": …, "action": …, "detail": …}}], "review_configs": [...]}`

    🔒 이름이 집행 도구인 것만 고른다. HITL 을 다른 도구로 넓히면 그 인터럽트까지
       승인 행이 되어, 승인 화면에 **집행이 아닌 것**이 섞인다.

    ⚠️ 모양이 어긋나면 조용히 건너뛴다 — 여기서 예외를 내면 tick 전체가 죽고, 증상이
       "승인이 안 보인다" 가 아니라 "에이전트가 통째로 멈춘다" 가 된다. 대신 빈 목록은
       호출자가 로그로 남긴다.
    """
    found: list[tuple[str, str]] = []
    interrupts = list(getattr(snapshot, "interrupts", ()) or ())
    for task in getattr(snapshot, "tasks", ()) or ():
        interrupts.extend(getattr(task, "interrupts", ()) or ())
    for interrupt in interrupts:
        value = getattr(interrupt, "value", None)
        if not isinstance(value, dict):
            continue
        for request in value.get("action_requests") or ():
            if not isinstance(request, dict) or request.get("name") != EXECUTE_TOOL:
                continue
            args = request.get("args")
            if not isinstance(args, dict):
                continue
            action = str(args.get("action", "")).strip()
            detail = str(args.get("detail", "")).strip()
            if action and detail:
                found.append((action, detail))
    return found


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
