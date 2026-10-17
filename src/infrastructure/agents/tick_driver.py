"""도너 그래프를 `/tick`의 `GraphDriver` 자리에 결속하는 접합부.

PLAN: PLAN_45 Phase 3.2 · PLAN_27 A.11 · PLAN_34 A.5

`/tick`이 요구하는 계약은 하나다:

    GraphDriver = Callable[[ClaimedRun, TenantScope], DriveOutcome]

**INV-1의 재개 경계는 다시 발명하지 않는다.** PLAN_44가 지운 `runtime/graph_driver.py`가
크래시창 멱등을 이렇게 풀었고, 그 논리는 그래프 모양에 의존하지 않는다:

| snapshot | 의미 | 처리 |
|---|---|---|
| `next != ()` + interrupt | 승인 대기 | 결정 없으면 **재invoke 0**, 있으면 `Command(resume=…)` |
| `next != ()` + interrupt 없음 | 중간 checkpoint/노드 실패 | `None`으로 저장 지점 재개(재시드 0) |
| `next == ()` + task 잔존 | 결과와 checkpoint 사이 | 공개 checkpoint 조회 후 최신 상태 재개 |
| `next == ()` ∧ `created_at` 있음 + task 없음 | 이미 완료 | **재invoke 금지** — 멱등 done(중복 0) |
| `next == ()` ∧ `created_at` 없음 | 최초 | fresh 초기 입력 invoke |

`next`만으론 never-run과 completed가 둘 다 `()`라 구별할 수 없어 `created_at`으로 나눈다.
이 분기가 없으면 invoke 커밋 직후 죽은 run이 다음 tick에 **두 번째 모델콜과 두 번째
외부효과**를 낸다.

옛 driver의 `_terminal_outcome`은 가져오지 않았다 — 그쪽은 삭제된 capability 그래프의
상태 필드(`needs_approval`·`async_job_ref`·`side_effect_ref`)를 읽는다. 도너 상태는
형상이 다르므로 그 해석을 그대로 옮기면 **없는 필드를 읽고 조용히 completed**가 된다.

**thread_id는 `{tenant_id}:{run_id}`다**(`checkpoint_thread_id`). DB 함수
`storeos_checkpoint_thread_tenant()`가 SQL에서 이 형식을 강제하므로, 어긋나면 RLS가 막는다.

## 실행 한도 (PLAN_70 Phase 4 · 4.5, 4.10)

한도는 세 층이고 서로 다른 질문에 답한다.

- 조각 한도 `piece_limit`(`recursion_limit`): 한 tick 이 얼마나 처리하는가를 정한다. 닿으면 실패가
  아니라 다음 tick 이 체크포인트에서 이어 가는 대기이며 경계 이름은 `agent.piece_limit` 이다.
- 모델 호출 상한 `ModelCallBudget`: 부모 그래프의 run 전체가 모델을 몇 번 부를 수 있는가를
  정한다(하위 에이전트 안의 호출은 세지 않는다). 닿으면
  `budget_exhausted` 로 끝나고 경계 이름은 `agent.limit.model_calls` 이다.
- 폭주 제동 `RunawayBrakeMiddleware`: 같은 호출만 되풀이하고 있는가를 정한다. 닿으면 `failed` 로
  끝나고 경계 이름은 `agent.limit.repeated_tool_calls` 또는 `agent.limit.no_progress_turns` 이다.
- 하위 에이전트 호출 수 `RunawayBrakeMiddleware`(`task` 횟수): 닿으면 `budget_exhausted` 로 끝나고
  경계 이름은 `agent.limit.subagent_calls` 이다.

조각 한도가 `recursion_limit` 인 이유는 `recursion_limit` 이 run 이 아니라 **한 번의 `invoke`** 에
대한 상한이기 때문이다. `/tick` 에서는 driver 한 번 호출이 `invoke` 한 번이다. 이 값을 400 호출
분량으로 올리면 한 번의 요청이 수 시간 돌 수 있어 요청 제한(900초)과 lease(600초)를 넘기고, 재claim
이 쌓여 재시도 실패 횟수를 채운다. 그래서 조각을 작게 두고 끝은 run 전체 한도에 맡긴다.

조각 대기는 `settle(done=False)` 로 기록되고 `outer_failure_count` 를 늘리지 않는다. 한도 종류는 그
경계의 `event_name` 으로 감사 기록(`graph_checkpoints`)에 남는다. 업무 엔진 driver 는 조각을 쓰지
않는다(`piece_limit=None`). 끝나지 않는 그래프를 tick 마다 이어 가면 끝이 없기 때문이다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.errors import GraphRecursionError
from langgraph.types import Command

from src.domain.agents.errors import RunLimitReachedError
from src.domain.errors import DomainError, InvalidValue
from src.domain.interfaces.ports import FailureEnvelope
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.tick import DriveOutcome, classify_run_failure

_log = logging.getLogger(__name__)

DEFAULT_RECURSION_LIMIT = 60
"""조각을 쓰지 않는 driver(업무 엔진)의 그래프 단계 상한. 닿으면 일반 실패다.

환경 변수로 조정하지 않는다. 운영에서 한 번도 조정된 적이 없었고(배포 정의에 없음), 읽는 이름만 있는
손잡이는 `GRAPH_RECURSION_LIMIT`(D-39)과 같은 결함을 만든다.
"""

AGENT_PIECE_MODEL_CALLS = 4
"""한 tick 의 조각이 담는 모델 호출 수. 최악의 공급자 지연에서도 run 창 안에 든다.

`parts._outer_run_timing_from_env` 는 run 하나가 `INNER_AGENT_MAX_TURNS`(기본 4)번의 모델 호출을
최악의 공급자 창(`DEEPSEEK_TIMEOUT_S` x (재시도 + 1) = 120초)으로 쓴다고 가정하고, lease(600초)와
tick 요청 제한(900초)이 그 창 + 안전 여유 30초를 덮는지 기동 때 검증한다. 조각이 그 가정보다 모델
호출을 더 담으면 요청이 먼저 끊기고 lease 만료로 재claim 되어 재시도 실패 횟수가 쌓인다. 그래서
같은 4다. `test_run_limits.py::test_a_piece_fits_the_outer_run_window` 가 이 관계를 지킨다.

한계: 조각은 부모 그래프의 단계만 센다. `task` 도구 한 단계 안에서 하위 에이전트가 자기 상한
(`apps.SUBAGENT_MAX_MODEL_CALLS`, 20)까지 모델을 부를 수 있어, 하위 에이전트를 부르는 tick 은 이
가정보다 길어진다. 하위 에이전트 한 번(20회)과 조각(4회)을 합친 24회는 호출당 평균 지연이 약
36초 이하일 때 요청 제한 900초 안에 든다. 이 관계는 `test_run_limits.py` 의
`test_one_subagent_task_and_a_piece_fit_the_tick_request_window` 가 지킨다. 최악의 공급자 지연
(호출당 120초)에서는 들지 못하고, 한 조각 안에서 `task` 를 여러 번 부르면 하위 호출 수가 그
횟수만큼 곱해진다.

값을 키우려면 `INNER_AGENT_MAX_TURNS`, `OUTER_RUN_LEASE_SECONDS`, `TICK_REQUEST_TIMEOUT_SECONDS` 를
함께 검토한다. 조각이 클수록 한 tick 이 길어지고 작을수록 긴 run 이 여러 tick 에 걸친다.
`claim_due` 는 생성 순서(`created_at`)로 고르므로 조각 대기 중인 run 이 앞자리를 유지한다.
"""

_STEPS_EXECUTED_BEYOND_LIMIT = 2
"""한 번의 `invoke` 가 `recursion_limit` 보다 더 실행하는 그래프 단계 수.

설치본 `langgraph==1.2.11` 에서 실측했다. `pregel/_loop.py` 는 `stop = step + recursion_limit + 1`
로 정하고 `step > stop` 일 때 멈추므로, 시작 단계에서 `recursion_limit + 2` 개 단계가 실행된다.
그래서 한도 L 은 모델 호출 `L / 단계 수` 번이 아니라 `(L + 2) / 단계 수` 번까지 담는다.
"""


def steps_per_model_call(graph: Any) -> int:
    """조립된 에이전트 그래프에서 모델 호출 한 번이 쓰는 그래프 단계 수.

    `model` 노드 1개와 `tools` 노드 1개에, `before_model`/`after_model` 훅을 가진 middleware 마다
    노드가 하나씩 더 생긴다. 운영 조립의 실측(PLAN_70 Phase 4 그래프 묶음 1차)은 patrol 5
    (`RunAuthority.before_model`, `ModelCallBudget.before_model`,
    `IdentityOutputGuard.after_model`), concierge 6(여기에 HITL `after_model`)이다. 폭주 제동과
    매장 범위는 `wrap_tool_call` 이라 노드를 더하지 않는다.

    상수로 적지 않고 조립된 그래프에서 센다. middleware 훅이 늘면 조각 크기가 따라 바뀐다.
    """
    hooks = [
        name
        for name in graph.get_graph().nodes
        if str(name).endswith((".before_model", ".after_model"))
    ]
    return 2 + len(hooks)


def piece_recursion_limit(graph: Any, *, model_calls: int = AGENT_PIECE_MODEL_CALLS) -> int:
    """모델 호출을 `model_calls` 번 이하로 묶는 조각 크기(`recursion_limit`).

    한 번의 `invoke` 는 `recursion_limit + 2` 개 단계를 실행하고, 주기가 `steps_per_model_call` 인
    모델 노드가 그 창에 최대 `ceil((L + 2) / 단계 수)` 번 든다. 창의 시작 위치가 모델 노드와
    어긋나도 `model_calls` 를 넘지 않도록 `L = model_calls x 단계 수 - 2` 로 둔다(patrol 18,
    concierge 22; 실측으로 조각마다 모델 호출 4번을 확인했다).
    """
    if model_calls < 1:
        raise InvalidValue("piece model_calls must be at least 1")
    return model_calls * steps_per_model_call(graph) - _STEPS_EXECUTED_BEYOND_LIMIT


PIECE_LIMIT_EVENT = "agent.piece_limit"
"""조각 한도에 닿아 다음 tick 으로 이어 가는 경계의 이름(`graph_checkpoints.event_name`)."""

LIMIT_EVENT_PREFIX = "agent.limit."
"""run 전체 한도에 닿아 끝난 경계의 이름 접두사. 뒤에 한도 종류가 붙는다."""

_LIMIT_TERMINATION: Mapping[str, str] = MappingProxyType(
    {
        # 모델 호출 상한은 예산이다. 폭주 제동은 예산이 아니라 실패다(4.0 결정).
        "model_calls": "budget_exhausted",
        "repeated_tool_calls": "failed",
        "no_progress_turns": "failed",
        # 하위 에이전트 호출 수도 호출 횟수 한도이므로 예산으로 닫는다(P71 loop).
        "subagent_calls": "budget_exhausted",
    }
)
"""한도 종류 -> run 종료 사유. 표에 없는 종류는 `failed` 로 닫는다(fail-closed)."""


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

    🔒 `PostgresApprovalStager`는 run당 한 행을 만들고 frozen payload의 동일성을
       확인한다. 동일 요청을 재시도해도 새 행이 생기지 않고, 다른 요청은 거절된다.

    `None`은 집행 요청이 없는 그래프에서만 허용한다. `agent_execute`가 중단됐는데
    다리가 없으면 승인 행 없는 대기로 주차하지 않고 명시적으로 실패한다.
    """

    approval_resume: Any | None = None
    """Explicit prepare/acknowledge bridge for canonical execution approval resumes."""

    piece_limit: int | None = None
    """한 tick 이 처리하는 그래프 단계 수(`recursion_limit`)이자 조각의 크기다 (PLAN_70 · 4.10).

    `None` 이면 조각을 쓰지 않는다. 한도는 `DEFAULT_RECURSION_LIMIT` 이고 닿으면 일반 실패다.
    값이 있으면 그 단계 수가 한 tick 의 조각이고, 닿았을 때 이어 갈 곳이 있으면 실패가 아니라 대기
    (`agent.piece_limit`)로 돌려 다음 tick 이 체크포인트에서 이어 간다. 끝은 run 전체 한도
    (`ModelCallBudget`, 폭주 제동)가 정하므로, 그런 한도가 없는 그래프에는 쓰지 않는다.
    """

    verified_terminal_end: Callable[[], bool] = lambda: False
    """Verify an owned terminal tool receipt at committed END; never admits another call."""

    def __call__(self, claimed: ClaimedRun, scope: Any) -> DriveOutcome:
        tenant_id = getattr(scope, "tenant_id", None)
        if not tenant_id:
            # 스코프 없는 구동은 체크포인트를 테넌트에 결속할 수 없다 — 조용히 넘어가지 않는다.
            raise InvalidValue("agent graph driver requires a tenant-bound scope")
        config = {
            "configurable": {"thread_id": checkpoint_thread_id(tenant_id, claimed.run_id)},
            "recursion_limit": (
                DEFAULT_RECURSION_LIMIT if self.piece_limit is None else self.piece_limit
            ),
        }
        context = self.context_for(claimed, scope)

        snapshot = self._checkpoint_state(config)
        binding = None
        if snapshot.created_at is None and claimed.status in {"resuming", "waiting_approval"}:
            # Requeueing an orphan allows staging repair, never a fresh agent run.
            return DriveOutcome(
                done=True, event_name="agent.checkpoint_missing", termination_reason="failed"
            )
        if snapshot.next:
            if _has_interrupt(snapshot):
                # PLAN_66 RUN-02: 저장 확인 전에는 대기 또는 재개 어느 쪽도 성공하지 않는다.
                # 응답 유실 뒤 재claim도 같은 frozen 요청을 멱등 확인한다.
                self._stage_pending(claimed, scope, snapshot)
                if self.approval_resume is not None:
                    binding = self._prepare_resume(claimed, scope)
                    signal = binding.decision if binding is not None else None
                else:
                    if self.stage_for is not None:
                        raise ApprovalResumeFailure("approval resume failed (missing_bridge)")
                    signal = self.resume_for(claimed, scope)
                decisions = hitl_decisions(signal, _interrupt_count(snapshot))
                if decisions is None:
                    # 승인 결정 없이 그래프를 전진시키지 않는다.
                    return DriveOutcome(
                        done=False,
                        event_name="agent.waiting",
                        termination_reason="waiting_approval",
                    )
                payload: Any = Command(resume=decisions)
            else:
                # PLAN_66 RUN-01: 일반 checkpoint는 다시 claim하는 것만으로 전진하지 않는다.
                # None은 LangGraph의 durable resume이다. 최초 입력 재주입은 완료 노드를 반복한다.
                payload = None
        elif snapshot.created_at is not None:
            # INV-1: history는 있는데 next==() → 이미 완료. 재invoke 없이 멱등 종료.
            return self._finish(claimed, scope, snapshot)
        else:
            payload = self.initial_input(claimed, scope)

        try:
            # 다음 노드에 진입하기 전에 checkpoint를 확정하여 hard exit에도 복구점을 남긴다.
            self.graph.invoke(payload, config, context=context, durability="sync")
        except GraphRecursionError as exc:
            if self.piece_limit is None:
                raise _sanitized(exc) from None
            return self._continue_after_piece(
                config, exc, claimed=claimed, scope=scope, binding=binding
            )
        except RunLimitReachedError as exc:
            return _limit_outcome(exc)
        except Exception as exc:
            raise _sanitized(exc) from None

        final = self._checkpoint_state(config)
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
        return self._finish(claimed, scope, final, binding)

    def _continue_after_piece(
        self,
        config: dict[str, Any],
        exc: GraphRecursionError,
        *,
        claimed: ClaimedRun,
        scope: Any,
        binding: Any,
    ) -> DriveOutcome:
        """조각 한도에 닿았다. 이어 갈 체크포인트가 있으면 실패가 아니라 대기로 돌려준다.

        `done=False`, `running` 은 `settle` 에서 상태를 바꾸지 않고 lease 만 풀어 준다. 다음 tick 이
        같은 run 을 claim 하면 `next` 가 남아 있으므로 `None` 으로 저장 지점에서 재개한다. 재시도
        실패 횟수(`outer_failure_count`)는 늘지 않는다.

        이어 갈 곳이 없거나 인터럽트가 걸려 있는 상태는 조각 한도가 만들 수 없는 모양이다. 대기로
        위장하지 않고 일반 실패로 닫는다.
        """
        state = self._checkpoint_state(config)
        values = getattr(state, "values", None)
        messages = values.get("messages") if isinstance(values, Mapping) else None
        metadata = getattr(state, "metadata", None)
        # LangGraph can persist END on the last allowed superstep before raising
        # the outer limit error. Only a committed loop boundary with a terminal
        # AI message or an independently verified terminal tool receipt, with
        # no pending task, is completion evidence.
        if (
            state.created_at is not None
            and not state.next
            and not getattr(state, "tasks", ())
            and not _has_interrupt(state)
            and isinstance(metadata, Mapping)
            and metadata.get("source") == "loop"
            and isinstance(messages, (list, tuple))
            and messages
            and (
                (isinstance(messages[-1], AIMessage) and not messages[-1].tool_calls)
                or (isinstance(messages[-1], ToolMessage) and self.verified_terminal_end())
            )
        ):
            return self._finish(claimed, scope, state, binding)
        if state.next and not _has_interrupt(state):
            return DriveOutcome(
                done=False, event_name=PIECE_LIMIT_EVENT, termination_reason="running"
            )
        raise _sanitized(exc) from None

    def _checkpoint_state(self, config: dict[str, Any]) -> Any:
        """Disambiguate a task-write overlay from a committed graph END checkpoint.

        Public get_state(latest) applies pending results and can hide written tasks
        from next before their successor checkpoint exists. Old errors/interrupts
        may coexist with those successful writes. Reading the returned checkpoint_id
        uses the persisted boundary instead. Never use that pinned config to invoke:
        latest None/Command resume lets LangGraph reuse writes without time travel.
        A retained __start__ result is recoverable even when metadata.source is input.
        """
        snapshot = self.graph.get_state(config)
        if snapshot.created_at is None or snapshot.next or not getattr(snapshot, "tasks", ()):
            return snapshot
        pinned = getattr(snapshot, "config", None)
        configurable = pinned.get("configurable") if isinstance(pinned, Mapping) else None
        if isinstance(configurable, Mapping) and configurable.get("checkpoint_id"):
            return self.graph.get_state(pinned)
        return snapshot

    def _prepare_resume(self, claimed: ClaimedRun, scope: Any) -> Any:
        if self.approval_resume is None:
            raise ApprovalResumeFailure("approval resume failed (missing_bridge)")
        try:
            return self.approval_resume.prepare(claimed, scope)
        except Exception as exc:
            raise ApprovalResumeFailure(
                "approval resume failed (binding_conflict)", failure=classify_run_failure(exc)
            ) from None

    def _finish(
        self, claimed: ClaimedRun, scope: Any, snapshot: Any, binding: Any = None
    ) -> DriveOutcome:
        outcome = _terminal(snapshot)
        if outcome.termination_reason != "completed":
            return outcome
        if self.approval_resume is None:
            if self.stage_for is not None and claimed.status == "resuming":
                raise ApprovalResumeFailure("approval resume failed (missing_bridge)")
            return outcome
        if snapshot.created_at is None:
            raise ApprovalResumeFailure("approval resume failed (missing_terminal_checkpoint)")
        if binding is None:
            # A completed checkpoint survives an acknowledgement/response/queue-CAS crash.
            # Revalidate and acknowledge it without replaying the graph or its effects.
            binding = self._prepare_resume(claimed, scope)
        if binding is None:
            if claimed.status == "resuming":
                raise ApprovalResumeFailure("approval resume failed (missing_decision)")
            return outcome
        if binding.decision == "yes":
            try:
                self.approval_resume.acknowledge(claimed, scope, binding)
            except Exception as exc:
                raise ApprovalResumeFailure(
                    "approval resume failed (acknowledgement_error)",
                    failure=classify_run_failure(exc),
                ) from None
        return outcome

    def _stage_pending(self, claimed: ClaimedRun, scope: Any, snapshot: Any) -> None:
        """승인 저장 성공 후에만 주차한다 (PLAN_66 RUN-02).

        저장 실패는 분류를 보존한 정제된 예외로 전달한다. run_tick의 durable backoff 뒤
        claim이 같은 interrupt를 재시도한다. 여기서 waiting_approval로 반환하면 큐가
        claim에서 제외하여, 승인 행 없는 run이 영원히 다시 호출되지 않는다.
        """
        pending = pending_executions(snapshot)
        if not pending:
            if self.stage_for is None:
                # 범용 bare interrupt는 외부 resume 공급자가 소유한다.
                return
            raise ApprovalStagingFailure("agent approval staging failed (missing_request)")
        if len(pending) != 1:
            # 현재 durable stager/decision reader 계약은 run당 승인 한 건이다.
            # 일부만 저장하거나 최신 한 건의 결정을 여러 요청에 적용하지 않는다.
            raise ApprovalStagingFailure("agent approval staging failed (multiple_requests)")
        if self.stage_for is None:
            raise ApprovalStagingFailure("agent approval staging failed (missing_bridge)")
        action, detail = pending[0]
        try:
            self.stage_for(claimed, scope, action, detail)
        except Exception as exc:
            # DB 예외는 본문/컬럼 값을 담을 수 있다. 원본 메시지와 traceback을 내보내지 않는다.
            raise ApprovalStagingFailure(
                "agent approval staging failed (persistence_error)",
                failure=classify_run_failure(exc),
            ) from None


def _limit_outcome(exc: RunLimitReachedError) -> DriveOutcome:
    """run 전체 한도에 닿아 끝난다. 한도 종류를 종료 사유와 감사 경계의 이름에 남긴다.

    예외 메시지는 기록하지 않는다. 종류만 남기므로 도구 인자나 매장 데이터가 새지 않는다.
    """
    reason = _LIMIT_TERMINATION.get(exc.limit_kind, "failed")
    _log.warning("agent run stopped by a run limit: kind=%s reason=%s", exc.limit_kind, reason)
    return DriveOutcome(
        done=True, event_name=f"{LIMIT_EVENT_PREFIX}{exc.limit_kind}", termination_reason=reason
    )


def pending_executions(snapshot: Any) -> list[tuple[str, str]]:
    """인터럽트에 걸려 있는 집행 요청들 → `(action, detail)`.

    🥇 모양은 **실측**이다(2026-08-26, exe01 첫 실 run 의 체크포인트를 디코드):
       `Interrupt.value = {"action_requests": [{"name": "agent_execute",
       "args": {"store_id": …, "action": …, "detail": …}}], "review_configs": [...]}`

    🔒 이름이 집행 도구인 것만 고른다. HITL 을 다른 도구로 넓히면 그 인터럽트까지
       승인 행이 되어, 승인 화면에 **집행이 아닌 것**이 섞인다.

    집행 봉투가 손상되면 명시적으로 실패한다. 공백을 포함한 실제 인자는 보존해야
    재개한 도구가 같은 승인 payload를 가리킨다. snapshot/task의 중복 노출은 한 번만 읽는다.
    """
    found: list[tuple[str, str]] = []
    # snapshot.interrupts는 task.interrupts를 다시 노출한다. 두 목록을 합치면 같은
    # 요청을 두 번 센다. 실제 봉투 안의 두 tool call은 인자가 같아도 별개 요청이다.
    interrupts = [
        interrupt
        for task in getattr(snapshot, "tasks", ()) or ()
        for interrupt in getattr(task, "interrupts", ()) or ()
    ] or list(getattr(snapshot, "interrupts", ()) or ())
    for interrupt in interrupts:
        value = getattr(interrupt, "value", None)
        if not isinstance(value, dict) or "action_requests" not in value:
            continue
        requests = value["action_requests"]
        if not isinstance(requests, (list, tuple)) or not requests:
            raise ApprovalStagingFailure("agent approval staging failed (malformed_requests)")
        for request in requests:
            if not isinstance(request, dict) or not isinstance(request.get("name"), str):
                raise ApprovalStagingFailure("agent approval staging failed (malformed_request)")
            if request["name"] != EXECUTE_TOOL:
                continue
            args = request.get("args")
            if not isinstance(args, dict):
                raise ApprovalStagingFailure("agent approval staging failed (malformed_args)")
            action, detail = args.get("action"), args.get("detail")
            if (
                not isinstance(action, str)
                or not action.strip()
                or not isinstance(detail, str)
                or not detail.strip()
            ):
                raise ApprovalStagingFailure("agent approval staging failed (malformed_args)")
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

    def __init__(self, message: str, *, failure: FailureEnvelope | None = None) -> None:
        super().__init__(message)
        self.failure = failure


class ApprovalStagingFailure(AgentNodeFailure):
    """승인 저장을 확인하지 못했다. checkpoint를 유지하고 기존 큐에서 재처리한다."""


class ApprovalResumeFailure(AgentNodeFailure):
    """Approval acknowledgement did not complete; keep the checkpoint and retry."""


def _sanitized(exc: Exception) -> Exception:
    """그래프 밖으로 나가는 예외를 살균한다.

    우리가 작성한 `DomainError`는 메시지를 **우리가 지었으므로** 그대로 통과시킨다
    (`ModelCallBlocked`의 차단 사유처럼 진단에 필요한 정보를 잃지 않는다). 그 밖의
    예외는 **종류만** 남긴다 — 분류는 가능하되 내용은 새지 않는다.
    """
    if isinstance(exc, DomainError):
        return exc
    return AgentNodeFailure(
        f"agent graph failed inside a node ({type(exc).__name__})",
        failure=classify_run_failure(exc),
    )


def _has_interrupt(snapshot: Any) -> bool:
    if getattr(snapshot, "interrupts", ()):
        return True
    return any(getattr(task, "interrupts", ()) for task in getattr(snapshot, "tasks", ()))


def _terminal(snapshot: Any) -> DriveOutcome:
    """완료 스냅샷 → terminal outcome.

    실패한 task나 불완전한 입력 checkpoint를 완료로 위장하지 않는다.
    """
    metadata = getattr(snapshot, "metadata", None)
    if isinstance(metadata, Mapping) and metadata.get("source") == "input":
        # Legacy async writes can leave only the input checkpoint after a hard exit.
        # Missing start-channel data can make next empty despite no completed node.
        # The input/effects cannot be reconstructed safely by reseeding this run.
        return DriveOutcome(
            done=True, event_name="agent.checkpoint_incomplete", termination_reason="failed"
        )
    for task in getattr(snapshot, "tasks", ()):
        error = getattr(task, "error", None)
        if error is not None:
            # 종료 전 반드시 표면화한다. 없으면 일시 오류가 무음으로 terminal 전이된다.
            _log.warning("agent graph task failed; terminalizing run: %s", type(error).__name__)
            return DriveOutcome(done=True, event_name="agent.failed", termination_reason="failed")
    return DriveOutcome(done=True, event_name="agent.completed", termination_reason="completed")
