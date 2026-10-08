"""제품 경로 전환 가드 — 스텁이 점주의 매장에 서는 것을 막는다 (PLAN_61 Phase 9.1).

## 🔴 왜 `build_work_engine` 앞에 한 겹을 더 두나

`build_work_engine` 은 **엔진을 만드는** 함수다. 대역으로 조립해 테스트하는 것이 그
함수의 일이고, 그것을 막으면 Phase 3 의 15건이 못 돈다. 그러니 *"제품 경로에서만"* 걸어야
하는 검사는 여기 산다.

Phase 3 의 그 15건은 전부 대역이었다(`FakeModelGateway`·`InMemorySaver`·손으로 쓴 센서·
정책·outbox) — 실 모델 호출 0회. 그 상태 그대로 `/tick` 에 꽂히면 **조용히 PASS 를 내는
판정기**가 선다. 장애가 아니라 거짓 초록이다([[wiring-exists-vs-wiring-runs]]).

## 🥇 등록되지 않은 도구는 실패하지 않는다 — **아무것도 안 한다**

`ToolPolicyGateway` 는 등록부에 없는 이름을 언제나 DENY 하고, 엔진은 그것을 *"집행이
없었다"* 로 지나간다. 화면에는 판정이 뜨는데 아무 일도 일어나지 않는다. Phase 3 이
`ActionBinding` 의 기본값을 지운 이유가 그것이다([[hard-fail-default-needs-a-supplier]]).

🔒 **이름만 대조하면 절반이다.** `category`·`action_risk_tier` 가 등록부와 어긋나면 같은
도구가 **다른 권한으로** 선언된다 — `notify`(R2) 를 `read`(R0) 로 적으면 그 집행은 승인
게이트를 지나지 않고, 그 차이는 화면에 아무 흔적도 남기지 않는다.

⚠️ 등록부(`TOOL_SPECS`)를 **정본으로 삼는다** — 여기에 목록을 손으로 적지 않는다. 두 목록은
반드시 갈리고, 갈린 뒤에도 둘 다 맞아 보인다([[list-agreement-is-not-correctness]]).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import TerminationReason
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.infrastructure.agents.work_engine import (
    GATE_EVALUATION_UNAVAILABLE,
    ActionBinding,
    Judge,
    build_work_engine,
    unavailable_gate_ids,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from langgraph.graph.state import CompiledStateGraph

    from src.domain.interfaces.ports import (
        ApprovedOutboxRef,
        ModelGatewayPort,
        ToolPolicyGateway,
    )
    from src.infrastructure.agents.work_engine import ComputeTool, SensorPort
    from src.infrastructure.kernel.run_queue import ClaimedRun
    from src.infrastructure.runtime.tick import DriveOutcome

__all__ = [
    "NEEDS_HUMAN",
    "build_product_work_engine",
    "drive_work_engine",
    "verify_cutover_bindings",
]

NEEDS_HUMAN = "NEEDS_HUMAN"
"""`work_engine._decide` 가 단정 못 한 판정에 적는 값. 🔒 철자는 한 곳만 안다."""


def verify_cutover_bindings(*, judges: Mapping[str, Judge], action: ActionBinding) -> None:
    """제품 경로로 나가기 전에 거는 검사. 통과하면 아무것도 돌려주지 않는다.

    🔒 조립과 갈라 둔 것은 테스트를 위해서다 — 그래프 컴파일 없이 **가드만** 잴 수 있어야,
    가드가 실제로 무엇을 막는지 뮤테이션으로 확인할 수 있다.
    """
    _refuse_a_silent_judge(judges)
    _refuse_an_unregistered_tool(action)


def build_product_work_engine(
    *,
    model_gateway: ModelGatewayPort,
    policy: ToolPolicyGateway,
    sensors: Mapping[str, SensorPort],
    compute_tools: Mapping[str, ComputeTool],
    judges: Mapping[str, Judge],
    approved_outbox: ApprovedOutboxRef,
    checkpointer: Any,
    action: ActionBinding,
) -> CompiledStateGraph[Any, Any, Any]:
    """제품 경로용 조립. 🔴 가드가 **먼저** 돈다 — 컴파일 뒤에 거절하면 늦다."""
    verify_cutover_bindings(judges=judges, action=action)
    return build_work_engine(
        model_gateway=model_gateway,
        policy=policy,
        sensors=sensors,
        compute_tools=compute_tools,
        judges=judges,
        approved_outbox=approved_outbox,
        checkpointer=checkpointer,
        action=action,
    )


def drive_work_engine(
    engine: Any,
    context: Any,
    *,
    claimed: ClaimedRun,
    scope: Any,
    resume_for: Callable[[Any, Any], Any | None],
) -> DriveOutcome:
    """업무 엔진을 `/tick` 한 스텝만큼 구동한다 (PLAN_61 Phase 9.5).

    ## 🔒 INV-1 3분기를 **다시 만들지 않는다**

    `AgentGraphDriver` 의 크래시창 멱등(대기·완료·최초)은 그래프 **모양에 의존하지 않는다**
    — `next`·`created_at` 만 본다. 그래서 도너용으로 쓰던 그것을 그대로 쓴다. 여기서
    다시 짜면 같은 버그를 두 번 고치게 된다.

    갈리는 것은 둘뿐이다:

    - `initial_input` 이 `{}` 다 — 엔진 상태에는 `messages` 키가 없다. 도너 입력을 그대로
      주면 **모르는 키가 조용히 들어간다**(TypedDict `total=False` 는 안 막는다).
    - `stage_for` 가 없다. 엔진은 LangGraph `interrupt` 를 쓰지 않는다 — 사람 대기는
      인터럽트가 아니라 **판정 결과**(`NEEDS_HUMAN`)로 나온다. 아래 참조.
    """
    from src.infrastructure.agents.tick_driver import AgentGraphDriver
    from src.infrastructure.runtime.tick import DriveOutcome as _Outcome

    # The supplier rebuilds context on every tick. Check it BEFORE the framework
    # reads next/created_at: old observe/judge/act checkpoints and completed graphs
    # must not promote an unevaluated empty violation list to a successful run.
    if unavailable_gate_ids(context):
        return _Outcome(
            done=True,
            event_name="work.gate_evaluation_unavailable",
            termination_reason=TerminationReason.FAILED.value,
        )

    outcome = AgentGraphDriver(
        graph=engine,
        context_for=lambda _c, _s: context,
        initial_input=lambda _c, _s: {},
        resume_for=resume_for,
        stage_for=None,
    )(claimed, scope)
    if not outcome.done:
        return outcome
    decision = _final_decision(engine, claimed=claimed, scope=scope)
    if decision == GATE_EVALUATION_UNAVAILABLE:
        return _Outcome(
            done=True,
            event_name="work.gate_evaluation_unavailable",
            payload_ref=outcome.payload_ref,
            termination_reason=TerminationReason.FAILED.value,
        )
    if decision != NEEDS_HUMAN:
        return outcome
    # 🔴 **여기가 사람에게 가는 자리다.** 대기열은 따로 만들지 않는다 — 확인 카드
    #    (`confirmation_candidates`)는 질의로 파생돼 넣어 둘 행이 없다. 남길 것은
    #    *"이 run 이 왜 아무것도 안 했는가"* 이고, 그것을 종료 사유가 말한다.
    #
    # ⚠️ `waiting_approval` 로 주차하지 않는다. 그 상태를 깨우는 것은 승인 결정뿐이고
    #    만료 sweeper 는 `FROM approval_requests` 로 도는데(`approval_expiry.py`), 여기엔
    #    그 행이 없다 — 주차하면 **영원히** 거기 있는다.
    return _Outcome(
        done=True,
        event_name="work.needs_confirmation",
        payload_ref=outcome.payload_ref,
        termination_reason=TerminationReason.NEEDS_CONFIRMATION.value,
    )


def _final_decision(engine: Any, *, claimed: ClaimedRun, scope: Any) -> str | None:
    """종료 상태의 `decision`. ⚠️ 못 읽으면 `None` — 판정을 지어내지 않는다."""
    tenant_id = getattr(scope, "tenant_id", None)
    if not tenant_id:
        return None
    config = {"configurable": {"thread_id": checkpoint_thread_id(tenant_id, claimed.run_id)}}
    values = getattr(engine.get_state(config), "values", None)
    if not isinstance(values, Mapping):
        return None
    decision = values.get("decision")
    return decision if isinstance(decision, str) else None


def _refuse_a_silent_judge(judges: Mapping[str, Judge]) -> None:
    if not judges:
        # 🔴 빈 매핑으로도 그래프는 **컴파일된다.** 그러면 `judge` 노드가 아무 판정도 못
        #    내고 엔진은 정상 종료하는데, 그 run 은 *"볼 것이 없었다"* 와 글자 하나 다르지
        #    않다([[zero-firings-looks-like-idle]]).
        raise InvalidValue(
            "판정자가 하나도 없다 — 제품 경로로 내보내지 않는다. 판정 없는 run 은 "
            "'볼 것이 없었다' 와 구별되지 않는다"
        )


def _refuse_an_unregistered_tool(action: ActionBinding) -> None:
    # ⚠️ 지연 import — 이 모듈이 커널 등록부를 **모듈 로드 시점에** 끌어오면 도메인 쪽
    #    테스트가 커널 전체를 함께 지고 온다.
    from src.infrastructure.kernel.policy_hook import TOOL_SPECS

    spec = TOOL_SPECS.get(action.tool_name)
    if spec is None:
        raise InvalidValue(
            f"도구 {action.tool_name!r} 이 등록부에 없다 — 정책 게이트웨이가 언제나 DENY 하고 "
            "엔진은 '집행이 없었다' 로 조용히 지나간다. "
            f"등록된 이름: {', '.join(sorted(TOOL_SPECS))}"
        )
    if spec.category != action.category:
        raise InvalidValue(
            f"도구 {action.tool_name!r} 의 범주가 등록부와 다르다 "
            f"(등록부 {spec.category!r} ≠ 선언 {action.category!r}) — "
            "같은 도구를 다른 권한으로 선언하면 승인 게이트를 지나지 않는다"
        )
    if spec.action_risk_tier != action.action_risk_tier:
        raise InvalidValue(
            f"도구 {action.tool_name!r} 의 위험도가 등록부와 다르다 "
            f"(등록부 {spec.action_risk_tier.value} ≠ 선언 {action.action_risk_tier.value}) — "
            "낮춰 적으면 승인 임계가 함께 낮아진다"
        )
