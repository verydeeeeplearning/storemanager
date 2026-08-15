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
    wrap: Callable[[Callable[..., Any]], Callable[..., Any]] = lambda run: run,
) -> None:
    """조회·집행 사양을 FastMCP 툴로 등록한다.

    집행 툴(`emit_signal`)은 **공유 store 위 원장**(`StoreLedger`)에 배송을 남긴다 —
    에이전트 측 `ReviewGate`가 처분을 같은 원장에 남기므로, 처분과 배송이 같은
    Postgres에 모인다. 게이트 자체는 에이전트 측이라 서버는 발송·기록만 한다.

    `wrap`은 Store OS가 등록 직전에 핸들러를 감싸는 훅이다(PLAN_45 Phase 5.2c).
    멀티테넌트에서는 요청별 테넌트 결속이 여기서 들어간다 — **등록 경로가 하나뿐이라
    도너가 툴을 추가해도 자동으로 감싸진다.** 기본값은 항등이라 도너 동작은 그대로다.
    """
    clock = SystemClock()

    def make_use_case(store_id: StoreId) -> RetrieveObservationUseCase:
        return RetrieveObservationUseCase(
            observations=StoreObservations(store=store, store_id=store_id),
            clock=clock,
            freshness=freshness,
        )

    for spec in build_retrieval_specs(make_use_case):
        mcp.add_tool(wrap(spec.run), name=spec.name, description=spec.description)

    emit = EmitSignalUseCase(
        notifier=ConsoleNotifier(),
        ledger=StoreLedger(store),
        clock=clock,
    )
    signal_spec = build_signal_spec(emit)
    mcp.add_tool(wrap(signal_spec.run), name=signal_spec.name, description=signal_spec.description)


def create_server(
    store: Any,
    *,
    freshness: timedelta,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> FastMCP:
    """stateless streamable-HTTP MCP 서버를 조립한다(실행은 별도).

    `store`를 주입받으므로 테스트는 임의 store로 서버를 세워 HTTP로 검증할 수 있다.
    """
    mcp = FastMCP(SERVER_NAME, stateless_http=True, host=host, port=port)
    register_tools(mcp, store, freshness=freshness)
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
