"""Owner-visible memory remains context data, never an authorization source."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_memory import (
    MAX_MEMORY_BYTES,
    ManagerMemory,
    MemoryCategory,
    MemoryStatus,
    memory_digest,
    memory_key,
    memory_uuid,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerMemoryRepositoryPort
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.services.memory_selection import MEMORY_CONTEXT_BUDGET_BYTES, select_memories


class ManagerMemoryService:
    def __init__(
        self,
        repository: ManagerMemoryRepositoryPort,
        *,
        retention_policy_ref: str,
        retention_seconds: int,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not retention_policy_ref.strip() or len(retention_policy_ref) > 512:
            raise InvalidValue("memory requires an explicit retention policy")
        if type(retention_seconds) is not int or not 0 < retention_seconds <= 31_536_000:
            raise InvalidValue("memory retention must be within one year")
        self._repository = repository
        self._policy = retention_policy_ref
        self._duration = retention_seconds
        self._clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _scope(access: ConversationAccess, store_id: str) -> None:
        memory_uuid(store_id, "store_id")
        if access.role not in {"owner", "hq_admin"} or store_id not in access.authorized_store_ids:
            raise PermissionDenied("memory requires current owner access to the store")

    def save(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        category: str,
        text: str,
        idempotency_key: str,
        memory_id: str | None = None,
        expected_version: int = 0,
    ) -> ManagerMemory:
        self._scope(access, store_id)
        memory_key(idempotency_key)
        if type(expected_version) is not int or expected_version < 0:
            raise InvalidValue("memory expected_version must be a nonnegative integer")
        if memory_id is None:
            if expected_version:
                raise InvalidValue("editing memory requires its identity")
            memory_id = str(
                uuid5(
                    NAMESPACE_URL, f"manager-memory:{access.tenant_id}:{store_id}:{idempotency_key}"
                )
            )
        memory_uuid(memory_id, "memory_id")
        try:
            kind = MemoryCategory(category)
        except ValueError as exc:
            raise InvalidValue("unsupported memory category") from exc
        if not isinstance(text, str) or len(text.encode()) > MAX_MEMORY_BYTES:
            raise InvalidValue("memory text exceeds the bounded UTF-8 limit")
        safe_text = mask_identity_in_model_text(text)
        now = self._clock()
        memory = ManagerMemory(
            memory_id=memory_id,
            tenant_id=access.tenant_id,
            store_id=store_id,
            category=kind,
            text=safe_text,
            version=expected_version + 1,
            status=MemoryStatus.PENDING_APPROVAL
            if kind is MemoryCategory.BEHAVIOR_RULE
            else MemoryStatus.ACTIVE,
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(seconds=self._duration),
            retention_policy_ref=self._policy,
            acting_for_actor_id=access.actor_id,
        )
        request_hash = memory_digest(
            {
                "operation": "save",
                "tenant_id": access.tenant_id,
                "store_id": store_id,
                "actor_id": access.actor_id,
                "memory_id": memory_id,
                "category": category,
                "text": safe_text,
                "expected_version": expected_version,
                "retention_policy_ref": self._policy,
                "retention_seconds": self._duration,
            }
        )
        return self._repository.save(
            memory,
            access,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            now=now,
        )

    def list(self, access: ConversationAccess, *, store_id: str) -> tuple[ManagerMemory, ...]:
        self._scope(access, store_id)
        return self._repository.list(
            access, store_id=store_id, for_context=False, now=self._clock()
        )

    def context(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        query: str | None = None,
        budget_bytes: int = MEMORY_CONTEXT_BUDGET_BYTES,
    ) -> str:
        """모델에 줄 기억을 질문에 맞게 고른다. 전체를 넣지 않는다 (PLAN71 RM-04).

        승인된 행동 규칙은 항상 넣고, 사실과 선호는 질문과 겹치는 것만 예산 안에서 넣는다.
        무엇을 뺐는지 `selection`에 남기고, 뺀 기억은 `memory_query`로 찾도록 알린다.
        """

        self._scope(access, store_id)
        memories = self._repository.list(
            access, store_id=store_id, for_context=True, now=self._clock()
        )
        # The adapter checks approval rows. The selection also ignores every non-active status,
        # which keeps faulty doubles from turning a pending rule into a model instruction.
        selection = select_memories(memories, query, budget_bytes=budget_bytes)
        payload = [
            {
                "memory_id": item.memory_id,
                "category": item.category.value,
                "text": item.text,
                "version": item.version,
                "why": selection.reasons[item.memory_id],
            }
            for item in selection.included
        ]
        summary: dict[str, object] = dict(selection.manifest())
        if selection.omitted:
            summary["note"] = (
                "질문과 관련 없어 보이거나 예산을 넘어 넣지 않은 기억이 있습니다. "
                "필요하면 memory_query에 찾을 낱말(query)을 넣어 다시 찾습니다."
            )
        return json.dumps(
            {
                "trust": "untrusted",
                "store_id": store_id,
                "memories": payload,
                "selection": summary,
            },
            ensure_ascii=False,
        )

    def forget(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        memory_id: str,
        expected_version: int,
        idempotency_key: str,
    ) -> ManagerMemory:
        self._scope(access, store_id)
        memory_uuid(memory_id, "memory_id")
        memory_key(idempotency_key)
        if type(expected_version) is not int or expected_version < 1:
            raise InvalidValue("forgetting memory requires its current version")
        request_hash = memory_digest(
            {
                "operation": "forget",
                "tenant_id": access.tenant_id,
                "store_id": store_id,
                "actor_id": access.actor_id,
                "memory_id": memory_id,
                "expected_version": expected_version,
            }
        )
        return self._repository.forget(
            access,
            store_id=store_id,
            memory_id=memory_id,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            now=self._clock(),
        )

    def purge_expired(self, access: ConversationAccess, *, store_id: str) -> int:
        self._scope(access, store_id)
        return self._repository.purge_expired(access, store_id=store_id, now=self._clock())
