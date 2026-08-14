"""CompositeBackend 조립과 파일시스템 권한.

설계서 3장 / 3.1.

권한에 관한 실측 사실 하나: `FilesystemPermission.operations`는
`Literal["read", "write"]`뿐이고 `delete`는 없다. 대신 `delete` 툴이
`write` 권한을 참조하므로, `operations=["write"]` deny 하나로 쓰기와 삭제가
함께 막힌다. 설계서의 `["write", "delete"]` 표기는 이 API에서 오류가 된다.
"""

from __future__ import annotations

from deepagents.backends import CompositeBackend, StateBackend, StoreBackend
from deepagents.middleware.filesystem import FilesystemPermission
from langgraph.store.base import BaseStore

from src.infrastructure.agents.persistence import paths
from src.infrastructure.agents.persistence.namespaces import (
    ledger_namespace,
    shared_namespace,
    store_namespace,
)

LEDGER_GLOB = f"{paths.LEDGER_PREFIX}**"
SHARED_GLOB = f"{paths.SHARED_PREFIX}**"


def build_backend(store: BaseStore | None = None) -> CompositeBackend:
    """4계층 저장소를 라우팅하는 백엔드.

    Args:
        store: 명시하면 그 스토어를 쓴다. `None`이면 그래프 실행 컨텍스트에서
            가져온다(운영 경로).
    """
    return CompositeBackend(
        default=StateBackend(),  # /scratch/ 를 포함한 미매칭 경로. 런 스코프, 휘발.
        routes={
            paths.STORE_PREFIX: StoreBackend(namespace=store_namespace, store=store),
            paths.LEDGER_PREFIX: StoreBackend(namespace=ledger_namespace, store=store),
            paths.SHARED_PREFIX: StoreBackend(namespace=shared_namespace, store=store),
        },
    )


def agent_permissions() -> list[FilesystemPermission]:
    """온라인 에이전트에 주는 파일시스템 권한.

    원장을 에이전트가 쓸 수 있으면 "기각했다고 쓰고 실제로는 발송"이 가능해진다.
    원장은 ReviewGate 미들웨어만 쓴다(미들웨어는 이 권한 목록을 통과하지 않는다).

    `/shared/` 쓰기는 Searcher subagent에만 자체 `permissions`로 따로 연다.
    """
    return [
        FilesystemPermission(operations=["write"], paths=[LEDGER_GLOB], mode="deny"),
        FilesystemPermission(operations=["write"], paths=[SHARED_GLOB], mode="deny"),
    ]


def searcher_permissions() -> list[FilesystemPermission]:
    """Searcher subagent 전용. `/shared/` 캐시 쓰기만 허용."""
    return [
        FilesystemPermission(operations=["write"], paths=[SHARED_GLOB], mode="allow"),
        FilesystemPermission(operations=["write"], paths=[LEDGER_GLOB], mode="deny"),
    ]
