"""Real manager records for governance return/purge acceptance tests.

Every row is created by the native repository or service that the product uses
(conversation intake, owner memory, agent store writer). Nothing here inserts a
manager row with hand-written SQL, so the tests exercise the same constraints,
triggers and RLS policies as production writes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from src.application.use_cases.manager_memory import ManagerMemoryService
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess, ManagerConversation
from src.infrastructure.agents.store_seam import PostgresTenantStore
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
)
from src.infrastructure.persistence.manager_memory import PostgresManagerMemoryRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

STORE_A2 = "cccccccc-2222-2222-2222-222222222222"


@dataclass
class ManagerRecords:
    """Identifiers of the native rows, grouped by the store they belong to."""

    owner: str
    other_owner: str
    foreign_owner: str
    access: ConversationAccess
    other_access: ConversationAccess
    foreign_access: ConversationAccess
    conversation_a: str
    conversation_a2: str
    conversation_multi: str
    conversation_other_owner_a: str
    conversation_foreign: str
    memory_a: str
    memory_a_rule: str
    memory_a2: str
    memory_foreign: str
    workspace_a: str
    workspace_a2: str
    cutoff: datetime

    def identity(self, *, store: str | None = DB_STORE_A) -> ProductIdentity:
        return ProductIdentity(DB_TENANT_A, self.owner, "owner", store)


def _member(pg_admin: Any, tenant: str, actor: str) -> None:
    pg_admin.execute("INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')", (actor, tenant))
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (str(uuid4()), tenant, actor),
    )


def _conversation(
    repo: PostgresManagerConversationRepository,
    access: ConversationAccess,
    stores: tuple[str, ...],
    body: str,
) -> str:
    now = datetime.now(UTC)
    conversation = ManagerConversation(
        conversation_id=str(uuid4()),
        tenant_id=access.tenant_id,
        owner_actor_id=access.actor_id,
        store_ids=stores,
        version=1,
        last_sequence=0,
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(hours=6),
        retention_policy_ref="retention:private-intake-v1",
    )
    created = repo.create(
        conversation,
        access,
        idempotency_key=f"create-{conversation.conversation_id}",
        request_hash="a" * 64,
        now=now,
    )
    repo.append_text(
        created.conversation_id,
        access,
        body,
        client_message_id=str(uuid4()),
        expected_version=created.version,
        idempotency_key=f"append-{conversation.conversation_id}",
        request_hash="b" * 64,
        now=datetime.now(UTC),
    )
    return created.conversation_id


def seed_manager_records(pg_admin: Any, app_conn_factory: Any) -> ManagerRecords:
    """Create native manager rows for two stores of tenant A and one of tenant B."""

    owner, other_owner, foreign_owner = str(uuid4()), str(uuid4()), str(uuid4())
    _member(pg_admin, DB_TENANT_A, owner)
    _member(pg_admin, DB_TENANT_A, other_owner)
    _member(pg_admin, DB_TENANT_B, foreign_owner)
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')", (STORE_A2, DB_TENANT_A)
    )
    both = frozenset({DB_STORE_A, STORE_A2})
    access = ConversationAccess(DB_TENANT_A, owner, both, role="owner")
    other_access = ConversationAccess(DB_TENANT_A, other_owner, both, role="owner")
    foreign_access = ConversationAccess(
        DB_TENANT_B, foreign_owner, frozenset({DB_STORE_B}), role="owner"
    )
    repo = PostgresManagerConversationRepository(app_conn_factory)
    conversation_a = _conversation(repo, access, (DB_STORE_A,), "A 매장 오늘 원가를 확인해 주세요.")
    conversation_a2 = _conversation(repo, access, (STORE_A2,), "A2 매장 재고를 알려 주세요.")
    conversation_multi = _conversation(
        repo, access, (DB_STORE_A, STORE_A2), "두 매장 공통 휴무일을 정리해 주세요."
    )
    conversation_other = _conversation(
        repo, other_access, (DB_STORE_A,), "다른 담당자의 비공개 질문입니다."
    )
    conversation_foreign = _conversation(
        repo, foreign_access, (DB_STORE_B,), "다른 고객사의 대화입니다."
    )

    def memory(actor_access: ConversationAccess, store: str, key: str, category: str) -> str:
        service = ManagerMemoryService(
            PostgresManagerMemoryRepository(app_conn_factory),
            retention_policy_ref="policy:manager-memory:test",
            retention_seconds=3600,
        )
        return service.save(
            actor_access,
            store_id=store,
            category=category,
            text=f"{store[:4]} 메모리 {key}",
            idempotency_key=key,
        ).memory_id

    memory_a = memory(access, DB_STORE_A, "memory-a-fact", "store_fact")
    memory_a_rule = memory(access, DB_STORE_A, "memory-a-rule", "behavior_rule")
    memory_a2 = memory(access, STORE_A2, "memory-a2-fact", "store_fact")
    memory_foreign = memory(foreign_access, DB_STORE_B, "memory-b-fact", "store_fact")

    def workspace(tenant: str, store: str, key: str) -> str:
        PostgresTenantStore(app_conn_factory, scope=GucTenantScope(tenant)).put(
            ("store", store), key, {"name": f"{store[:4]} 프로필"}
        )
        return f"store/{store}/{key}"

    workspace_a = workspace(DB_TENANT_A, DB_STORE_A, "profile.json")
    workspace_a2 = workspace(DB_TENANT_A, STORE_A2, "profile.json")
    return ManagerRecords(
        owner=owner,
        other_owner=other_owner,
        foreign_owner=foreign_owner,
        access=access,
        other_access=other_access,
        foreign_access=foreign_access,
        conversation_a=conversation_a,
        conversation_a2=conversation_a2,
        conversation_multi=conversation_multi,
        conversation_other_owner_a=conversation_other,
        conversation_foreign=conversation_foreign,
        memory_a=memory_a,
        memory_a_rule=memory_a_rule,
        memory_a2=memory_a2,
        memory_foreign=memory_foreign,
        workspace_a=workspace_a,
        workspace_a2=workspace_a2,
        cutoff=datetime.now(UTC),
    )
