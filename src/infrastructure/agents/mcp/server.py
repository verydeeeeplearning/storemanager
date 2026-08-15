"""store-os MCP 서버 — stateless Streamable HTTP. 조회 툴을 노출한다.

    python -m src.infrastructure.agents.mcp.server

**따로 배포되는** stateless HTTP 서비스다(stdio 아님). host:port에 바인딩하고 에이전트는
URL만 알고 붙는다. stateless라 요청 간 세션 상태가 없어 수평 확장·서버리스에 맞는다.

🚧 **저장소는 주입받는다.** 도너는 서버가 `STORE_OS_POSTGRES_DSN`으로 Postgres를 직접
소유했지만, 그 경로는 Store OS 테넌시 계약(RLS·`{tenant_id}:{run_id}`) 밖이라 착지시키지
않았다. `create_server(store=...)`는 그대로 쓰고 배선은 Phase 5가 맡는다 — `main()` 참조.

live 전용 글루다. 조회 로직은 유스케이스가, 사양은 `handlers.py`가 담당하고 hermetic
테스트된다. 이 파일은 FastMCP·Postgres·HTTP 배선만 하므로 비-live 커버리지에서 제외한다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from mcp.server.fastmcp import FastMCP

from src.application.agents.use_cases.emit_signal import EmitSignalUseCase
from src.application.agents.use_cases.retrieve_observation import RetrieveObservationUseCase
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.external.clock import SystemClock
from src.infrastructure.agents.external.notifier import ConsoleNotifier
from src.infrastructure.agents.mcp.handlers import build_retrieval_specs, build_signal_spec
from src.infrastructure.agents.persistence.ledger_repo import StoreLedger
from src.infrastructure.agents.persistence.observation_repo import StoreObservations

SERVER_NAME = "store-os"


def register_tools(
    mcp: FastMCP,
    store: Any,
    *,
    freshness: timedelta,
    stale_sources: Callable[[], tuple[str, ...]],
    wrap: Callable[[Callable[..., Any]], Callable[..., Any]] = lambda run: run,
    issue_job: Any = None,
) -> None:
    """조회·집행 사양을 FastMCP 툴로 등록한다.

    집행 툴(`emit_signal`)은 **공유 store 위 원장**(`StoreLedger`)에 배송을 남긴다 —
    에이전트 측 `ReviewGate`가 처분을 같은 원장에 남기므로, 처분과 배송이 같은
    Postgres에 모인다. 게이트 자체는 에이전트 측이라 서버는 발송·기록만 한다.

    `wrap`은 Store OS가 등록 직전에 핸들러를 감싸는 훅이다(PLAN_45 Phase 5.2c).
    멀티테넌트에서는 요청별 테넌트 결속이 여기서 들어간다 — **등록 경로가 하나뿐이라
    도너가 툴을 추가해도 자동으로 감싸진다.** 기본값은 항등이라 도너 동작은 그대로다.

    🚨 **티어 게이트는 훅이 아니라 필수다** (PLAN_46 Phase 7.3). `tier_gated`를 여기서
    **무조건** 적용한다. 선택적 훅으로 두면 어느 조립 경로 하나가 그것을 빼먹는 순간
    R2 도구가 `ReviewGate` 없이 MCP로 열린다 — 위 `wrap` 설명이 말하는 "빠뜨리면 조용히
    새는" 바로 그 실수 모드다. `issue_job`이 없으면 R2+는 실행되지 않고 거부된다.

    감싸는 순서는 `wrap(tier_gated(run))` — 테넌트 결속이 **바깥**이다. job 발행은
    테넌트를 알아야 하므로 스코프가 세팅된 뒤에 일어나야 한다.
    """
    from src.infrastructure.agents.mcp_seam import tier_gated

    clock = SystemClock()

    def make_use_case(store_id: StoreId) -> RetrieveObservationUseCase:
        return RetrieveObservationUseCase(
            observations=StoreObservations(
                store=store, store_id=store_id, stale_sources=stale_sources
            ),
            clock=clock,
            freshness=freshness,
        )

    def register(spec: Any) -> None:
        gated = tier_gated(spec.run, spec.name, issue_job=issue_job)
        mcp.add_tool(wrap(gated), name=spec.name, description=spec.description)

    for spec in build_retrieval_specs(make_use_case):
        register(spec)

    emit = EmitSignalUseCase(
        notifier=ConsoleNotifier(),
        ledger=StoreLedger(store),
        clock=clock,
    )
    register(build_signal_spec(emit))


def create_server(
    store: Any,
    *,
    freshness: timedelta,
    stale_sources: Callable[[], tuple[str, ...]],
    host: str = "127.0.0.1",
    port: int = 8000,
) -> FastMCP:
    """stateless streamable-HTTP MCP 서버를 조립한다(실행은 별도).

    `store`를 주입받으므로 테스트는 임의 store로 서버를 세워 HTTP로 검증할 수 있다.

    `stale_sources`도 필수다 — MCP 경로로 `retrieve_external_notice`가 열리는 이상,
    여기서 빠뜨리면 MCP를 통한 조회만 수집 멈춤을 못 보게 된다. 같은 질문에 경로마다
    다른 답이 나오는 것이 더 나쁘다 (PLAN_46 Phase 6.2c).
    """
    mcp = FastMCP(SERVER_NAME, stateless_http=True, host=host, port=port)
    register_tools(mcp, store, freshness=freshness, stale_sources=stale_sources)
    return mcp


def main() -> None:
    """🚧 진입점은 Phase 5에서 Store OS composition root 위에 다시 세운다.

    도너 `main()`은 `persistence/postgres.py`의 `postgres_store(dsn)`으로 **자기 DSN을 열어**
    Postgres를 직접 소유했다. 그 파일은 착지시키지 않았다(PLAN_45 Phase 2.6 제외 결정):

    - 도너에 `tenant_id` 개념이 **없다**(전 트리 참조 0). 격리가 `store_id` 앱 레벨뿐이라
      Store OS의 최종 방어선인 DB RLS를 지나지 않는다.
    - 함께 있던 `postgres_checkpointer`는 `thread_id=case_id`를 쓴다. Store OS 규약은
      `{tenant_id}:{run_id}`이고 `storeos_checkpoint_thread_tenant()`가 SQL에서 강제한다.

    조립 가능한 표면(`create_server`/`register_tools`)은 store를 **주입받으므로** 그대로
    쓴다 — 테넌시를 아는 store를 composition root가 넘겨주면 된다. 그 배선이 Phase 5다.
    """
    raise SystemExit(
        "MCP 서버 진입점은 아직 배선되지 않았습니다(PLAN_45 Phase 5). "
        "도너의 자체 DSN 경로는 테넌시 계약 밖이라 착지시키지 않았습니다 — "
        "테넌시를 아는 store를 composition root에서 create_server()에 주입하세요."
    )


if __name__ == "__main__":
    main()
