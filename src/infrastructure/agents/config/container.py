"""Composition root.

구현체를 인터페이스에 배선하는 **유일한** 장소.
다른 모듈은 포트만 받고, 무엇이 꽂혔는지 모른다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from deepagents.backends import CompositeBackend
from deepagents.middleware.filesystem import FilesystemPermission
from langchain.agents.middleware import AgentMiddleware
from langchain_core.tools import BaseTool
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

from src.application.agents.use_cases.dispose_judgment import DisposeJudgmentUseCase
from src.application.agents.use_cases.emit_signal import EmitSignalUseCase
from src.application.agents.use_cases.retrieve_observation import RetrieveObservationUseCase
from src.domain.agents.interfaces.clock import ClockPort
from src.domain.agents.interfaces.grounding import GroundingPort
from src.domain.agents.interfaces.ledger import CaseIdFactory, LedgerPort
from src.domain.agents.interfaces.notifier import NotifierPort
from src.domain.agents.interfaces.review import (
    CaseSimilarityPort,
    SignalBudgetPort,
    StoreProfilePort,
)
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.config.settings import Settings
from src.infrastructure.agents.external.case_ids import UuidCaseIdFactory
from src.infrastructure.agents.external.clock import SystemClock
from src.infrastructure.agents.external.grounding import AlwaysGrounded
from src.infrastructure.agents.external.notifier import ConsoleNotifier
from src.infrastructure.agents.middleware.review_gate import ReviewGate
from src.infrastructure.agents.middleware.tenant_scope import TenantScopeMiddleware
from src.infrastructure.agents.persistence.backend import agent_permissions, build_backend
from src.infrastructure.agents.persistence.ledger_repo import (
    StoreCaseSimilarity,
    StoreLedger,
    StoreSignalBudget,
)
from src.infrastructure.agents.persistence.observation_repo import (
    FreshnessProbe,
    StoreObservations,
    catalog_keys_without_paths,
)
from src.infrastructure.agents.persistence.profile_repo import StoreProfiles
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.agents.tools.retrieval import (
    build_retrieval_tools,
    retrieval_tool_names,
)
from src.infrastructure.agents.tools.signal import EMIT_SIGNAL_TOOL, build_emit_signal_tool

ReviewUseCaseFactory = Callable[[StoreId], DisposeJudgmentUseCase]


@dataclass(frozen=True, slots=True)
class Container:
    """조립된 의존성 묶음."""

    settings: Settings
    store: BaseStore
    clock: ClockPort
    backend: CompositeBackend
    permissions: list[FilesystemPermission]
    retrieval_tools: list[BaseTool]
    signal_tool: BaseTool
    tenant_scope: TenantScopeMiddleware
    review_gate: ReviewGate
    review_use_cases: ReviewUseCaseFactory
    store_scoped_tool_names: frozenset[str]

    kernel_tools: tuple[BaseTool, ...] = ()
    """Store OS 커널 도구의 **스키마 전용 스텁** (PLAN_60 P2.5 · 진단 A5/A6).

    🔴 이 자리가 비어 있던 동안 `ToolExecutionRegistry` 가 실행할 줄 아는 도구들을
    **에이전트가 볼 수 없었다** — 카탈로그는 선언하는데 모델의 목록에는 없었다.

    ⚠️ 기본값이 빈 튜플인 것은 테스트 편의다. production 은 명시 주입한다
    (`test_agent_container_wiring.py` 가 강제한다).
    """

    kernel_middleware: AgentMiddleware[Any, Any] | None = None
    """위 도구들을 **실제로 실행하는** 미들웨어. 도구 본문은 fail-closed 스텁이다.

    🔒 도구와 미들웨어는 **함께** 온다. 하나만 있으면 둘 다 나쁘다 — 도구만 있으면
    모델이 부르는 순간 `RuntimeError` 이고, 미들웨어만 있으면 아무도 그 도구를 못 고른다.
    조립 시점에 그 짝을 확인한다.
    """

    run_guard: AgentMiddleware[Any, Any] | None = None
    """실행 확인 middleware (PLAN_70 Phase 4 · 4.9). 모델 호출 전과 도구 호출 전에 중지 요청과
    run 버전을 다시 확인한다.

    run 마다 만들어진다. 확인 함수가 그 run 의 claim(`run_id`, `lease_owner`, `run_version`)을
    들고 있기 때문이다. 그래서 `kernel_middleware` 처럼 조립 시점에 한 번 만들 수 없고 driver 가
    run 마다 넘긴다. 기본값 `None` 은 테스트 편의이고, 운영 driver 는 항상 넘긴다.
    """

    runaway_brake: AgentMiddleware[Any, Any] | None = None
    """폭주 제동 middleware (PLAN_70 Phase 4 · 4.15). 같은 도구 호출의 되풀이와 진전 없는 차례를
    정책 값(`max_repeated_tool_calls`, `max_no_progress_turns`)에서 멈춘다.

    run 마다 만들어진다. 값이 그 run 의 frozen 정책에서 오기 때문이다. 기본값 `None` 은 테스트
    편의이고, 운영 driver 는 항상 넘긴다.
    """

    @property
    def online_middleware(self) -> Sequence[AgentMiddleware[Any, Any]]:
        """온라인 에이전트의 미들웨어. **순서가 의미를 가진다.**

        먼저 정의된 것이 바깥이다(deepagents). `TenantScopeMiddleware`가 바깥에
        있어야 `ReviewGate`가 컨텍스트의 매장으로 판정한다. 뒤집히면 모델이 준
        매장으로 판정하게 되고, 그것은 조용한 오적격이다.

        🔒 실행 확인(`run_guard`)은 `TenantScope` **바로 뒤**, `ReviewGate`·커널 middleware 보다
        바깥이다. 커널 도구 호출은 `KernelToolMiddleware` 가 `handler` 를 부르지 않고 직접
        답하므로, 가드가 그보다 안쪽이면 그 호출에는 닿지 못한다.
        """
        # 🔒 폭주 제동(`runaway_brake`)은 실행 확인 **바로 뒤**다(PLAN_70 Phase 4 · 4.15).
        #    중지 요청이 제동보다 먼저 반영된다. 둘 다 `wrap_tool_call` 이고 제동은 노드를
        #    더하지 않는다.
        base: tuple[AgentMiddleware[Any, Any], ...] = (
            self.tenant_scope,
            *(() if self.run_guard is None else (self.run_guard,)),
            *(() if self.runaway_brake is None else (self.runaway_brake,)),
            self.review_gate,
        )
        # 🔒 커널 미들웨어는 **가장 안쪽**이다. 바깥의 `TenantScopeMiddleware` 가 매장을
        #    확정한 뒤에 봉투를 조립해야 하고, `ReviewGate` 보다 안쪽이어야 emit_signal
        #    판정을 가로채지 않는다(그 도구는 우리 것이 아니다).
        if self.kernel_middleware is None:
            return base
        return (*base, self.kernel_middleware)

    @property
    def online_tools(self) -> list[BaseTool]:
        return [*self.retrieval_tools, self.signal_tool, *self.kernel_tools]


def build_container(  # noqa: PLR0913
    *,
    settings: Settings | None = None,
    store: BaseStore | None = None,
    clock: ClockPort | None = None,
    ledger: LedgerPort | None = None,
    profiles: StoreProfilePort | None = None,
    similarity: CaseSimilarityPort | None = None,
    budget: SignalBudgetPort | None = None,
    grounding: GroundingPort | None = None,
    case_ids: CaseIdFactory | None = None,
    notifier: NotifierPort | None = None,
    stale_sources: FreshnessProbe | None = None,
    kernel_tools: Sequence[BaseTool] | None = None,
    kernel_middleware: AgentMiddleware[Any, Any] | None = None,
    run_guard: AgentMiddleware[Any, Any] | None = None,
    runaway_brake: AgentMiddleware[Any, Any] | None = None,
) -> Container:
    """설정을 읽고 저장소·조회·검토 계층을 조립한다.

    🚨 **기본값은 테스트 전용이다 — production은 전 포트를 명시 주입한다.**

    포트 인자가 전부 선택인 것은 테스트 편의다(필요한 포트만 대역으로 바꾼다).
    production이 그 편의를 물려받으면 **조용한 낙하**가 된다. 2026-08-15에 실제로
    세 건이 그 상태였다:

    | 미주입 포트 | 낙하하는 기본값 | 결과 |
    |---|---|---|
    | `grounding` | `AlwaysGrounded` | 근거 대조가 무조건 통과 — 환각 게이트 무력화 |
    | `notifier` | `ConsoleNotifier` | 알림이 stdout으로 나가고 사라진다 |
    | `store` | `InMemoryStore` | 관측·원장이 tick마다 증발한다 |
    | `stale_sources` | 위반 없음 | 수집이 3주 멈춰도 "공고 없음"과 똑같아 보인다 |

    전부 **예외를 내지 않는다**. `print()`도 `return True`도 빈 튜플도 조용하다 — 그래서
    아무도 몰랐다. 개별 시정으로는 다음 것이 또 오므로 부류를 막는다.
    (`stale_sources`는 2026-08-15 Phase 6.2c에서 이 표에 합류했다 — 예측이 맞았다.)

    **강제 지점**: `test/harness/test_agent_container_wiring.py`가 `composition.py`의
    호출 키워드와 이 시그니처를 대조한다. 여기 포트를 새로 추가하면 그 센서가 즉시
    빨개진다 — "production은 무엇을 꽂을 것인가"를 **묻게 만드는 것**이 목적이다.
    답이 "production에는 맞지 않는다"라면 사유·소유 PLAN과 함께 센서의 `_EXEMPT`에
    적는다(영구 면제는 면제가 아니라 포기다).

    Raises:
        pydantic.ValidationError: `review_model`이 `analyst_model`과 같을 때(설계서 7.1).
        RuntimeError: 카탈로그 항목에 저장소 경로가 선언되지 않았을 때, 또는
            `kernel_tools`·`kernel_middleware` 중 **하나만** 주입됐을 때.
    """
    _assert_catalog_is_fully_mapped()

    resolved_settings = settings or Settings()
    resolved_store = store if store is not None else InMemoryStore()
    resolved_clock = clock if clock is not None else SystemClock()

    resolved_ledger = ledger if ledger is not None else StoreLedger(resolved_store)
    resolved_profiles = profiles if profiles is not None else StoreProfiles(resolved_store)
    resolved_similarity = (
        similarity if similarity is not None else StoreCaseSimilarity(resolved_store)
    )
    resolved_budget = budget if budget is not None else StoreSignalBudget(resolved_store)
    resolved_grounding = grounding if grounding is not None else AlwaysGrounded()
    resolved_case_ids = case_ids if case_ids is not None else UuidCaseIdFactory()
    resolved_notifier = notifier if notifier is not None else ConsoleNotifier()
    # 기본값 "위반 없음"은 **테스트 전용**이다. production은 위 표대로 명시 주입한다
    # (`test_agent_container_wiring.py`가 composition의 키워드를 대조해 강제한다).
    resolved_stale_sources: FreshnessProbe = (
        stale_sources if stale_sources is not None else (lambda: ())
    )

    emit_signal = EmitSignalUseCase(
        notifier=resolved_notifier,
        ledger=resolved_ledger,
        clock=resolved_clock,
    )

    freshness = timedelta(hours=resolved_settings.freshness_hours)

    def make_retrieval(store_id: StoreId) -> RetrieveObservationUseCase:
        return RetrieveObservationUseCase(
            observations=StoreObservations(
                store=resolved_store,
                store_id=store_id,
                stale_sources=resolved_stale_sources,
            ),
            clock=resolved_clock,
            freshness=freshness,
        )

    def make_review(_store_id: StoreId) -> DisposeJudgmentUseCase:
        return DisposeJudgmentUseCase(
            ledger=resolved_ledger,
            profiles=resolved_profiles,
            similarity=resolved_similarity,
            budget=resolved_budget,
            grounding=resolved_grounding,
            case_ids=resolved_case_ids,
            clock=resolved_clock,
            daily_budget=resolved_settings.daily_signal_budget,
        )

    # execute는 concierge에만 있지만, 스코프 대상에 미리 넣어도 무해하다 —
    # TenantScope는 실제 호출된 툴에만 store_id를 주입한다.
    scoped_names = retrieval_tool_names() | {EMIT_SIGNAL_TOOL, EXECUTE_TOOL}

    # 🔒 **도구와 미들웨어는 짝이다.** 하나만 있으면 둘 다 나쁘다 — 도구만 있으면 모델이
    #    부르는 순간 스텁이 `RuntimeError` 를 내고(조립 결함이 런타임에 터진다), 미들웨어만
    #    있으면 아무도 그 도구를 못 골라 **아무 일도 일어나지 않는다.** 뒤쪽이 특히 나쁘다:
    #    예외가 없어서 "에이전트가 안 쓰기로 했다" 와 구별되지 않는다.
    if bool(kernel_tools) != (kernel_middleware is not None):
        raise RuntimeError(
            "kernel_tools 와 kernel_middleware 는 함께 주입한다 — "
            f"tools={bool(kernel_tools)} middleware={kernel_middleware is not None}"
        )

    return Container(
        settings=resolved_settings,
        store=resolved_store,
        clock=resolved_clock,
        backend=build_backend(),
        permissions=agent_permissions(),
        retrieval_tools=build_retrieval_tools(make_retrieval),
        signal_tool=build_emit_signal_tool(emit_signal),
        tenant_scope=TenantScopeMiddleware(tool_names=scoped_names),
        review_gate=ReviewGate(use_cases=make_review),
        review_use_cases=make_review,
        store_scoped_tool_names=scoped_names,
        kernel_tools=tuple(kernel_tools or ()),
        kernel_middleware=kernel_middleware,
        run_guard=run_guard,
        runaway_brake=runaway_brake,
    )


def _assert_catalog_is_fully_mapped() -> None:
    """경로가 없는 카탈로그 항목은 조용히 빈 결과를 내므로 조립 시점에 막는다."""
    missing = catalog_keys_without_paths()
    if missing:
        msg = (
            f"카탈로그 항목에 저장소 경로가 없습니다: {sorted(missing)}. "
            "observation_repo.CATALOG_PATHS에 추가하세요."
        )
        raise RuntimeError(msg)
