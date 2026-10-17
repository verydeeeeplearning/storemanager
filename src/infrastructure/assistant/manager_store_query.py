"""매니저 매장 조회의 조립: 질문 패널의 읽기 어댑터를 접수자의 현재 멤버십 범위로 묶는다 (P71-Q87).

🔒 **읽기 계산은 새로 쓰지 않는다.** 매장 목록, 마진율, 메뉴별 원가, 미해결 업무는 질문 패널이 쓰는
   `PostgresStoreQueryReader` 하나가 읽는다. 따라서 두 표면의 숫자가 갈라질 자리가 없다.

🔒 **범위는 모델이 정하지 않는다.** `LiveMembershipScope`가 호출마다
   `PostgresManagerConversationAccess`(매니저 대화와 같은 권한 판정)로 범위를 다시 계산한다.
   owner와 hq_admin은 테넌트의 모든 매장, store_manager는 활성 멤버십이 있는 매장이다.
   권한이 철회되면 예외가 올라가며 빈 결과로 바뀌지 않는다.
   run을 시작한 뒤 새로 생긴 매장은 범위에 넣지 않는다(시작 때의 범위와 교집합).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Final, cast

from src.application.use_cases.answer_store_query import AnswerStoreQueryUseCase
from src.application.use_cases.manager_store_query import ManagerStoreQuery
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.assistant import QueryScope
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ManagerConversationAccessPort
from src.infrastructure.assistant.postgres_reader import PostgresStoreQueryReader

#: 매니저 대화를 쓸 수 있는 역할. staff와 auditor는 이 조회 도구를 쓸 수 없다.
MANAGER_STORE_QUERY_ROLES: Final = frozenset({"owner", "hq_admin", "store_manager"})


class LiveMembershipScope:
    """접수자의 현재 조회 범위. 호출할 때마다 멤버십을 다시 읽는다."""

    def __init__(self, resolver: ManagerConversationAccessPort, access: ConversationAccess) -> None:
        if access.role not in MANAGER_STORE_QUERY_ROLES:
            raise PermissionDenied("store query requires a manager role")
        self._resolver, self._access = resolver, access

    def __call__(self) -> QueryScope:
        access = self._access
        current = self._resolver.resolve(
            cast(
                Any,
                SimpleNamespace(
                    tenant_id=access.tenant_id,
                    actor_id=access.actor_id,
                    role=access.role,
                    store_id=None,
                ),
            )
        )
        if (current.tenant_id, current.actor_id, current.role) != (
            access.tenant_id,
            access.actor_id,
            access.role,
        ):
            raise PermissionDenied("store query access differs from the bound run")
        stores = tuple(sorted(current.authorized_store_ids & access.authorized_store_ids))
        return QueryScope(tenant_id=access.tenant_id, store_ids=stores)


def build_manager_store_query(
    conn_factory: Any, access_resolver: ManagerConversationAccessPort, access: ConversationAccess
) -> ManagerStoreQuery:
    """접수자 한 명에 결속한 매장 조회. 연결은 호출 때 연다."""
    scope = LiveMembershipScope(access_resolver, access)
    reader = PostgresStoreQueryReader(
        conn_factory,
        ProductIdentity(access.tenant_id, access.actor_id, cast(Any, access.role)),
    )
    # 계산은 `AnswerStoreQueryUseCase` 하나가 맡는다. 조립이 그 use case 를 명시해 꽂는다.
    return ManagerStoreQuery(reader, scope, AnswerStoreQueryUseCase)
