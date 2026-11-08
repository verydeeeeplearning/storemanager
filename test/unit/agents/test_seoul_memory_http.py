"""H8: 기억은 서울의 기존 서비스 계약으로 읽고 쓰며 Cloud store로 낙하하지 않습니다."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.manager_memory import ManagerMemoryService
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.infrastructure.api.manager_memory import create_manager_memory_router

from test.support.plan76_graphs import SCOPE


class Repository:
    def __init__(self):
        self.items = {}

    def save(self, memory, access, **kwargs):
        self.items[memory.memory_id] = memory
        return memory

    def list(self, access, **kwargs):
        return tuple(self.items.values())

    def forget(self, access, **kwargs):
        from dataclasses import replace

        from src.domain.entities.manager_memory import MemoryStatus

        item = self.items[kwargs["memory_id"]]
        self.items[item.memory_id] = replace(
            item,
            text="",
            status=MemoryStatus.FORGOTTEN,
            version=item.version + 1,
        )
        return self.items[item.memory_id]


def remote():
    from agents.shared.seoul_memory import HttpManagerMemory

    repository = Repository()
    service = ManagerMemoryService(
        repository,
        retention_policy_ref="policy:p2-synthetic",
        retention_seconds=86400,
        clock=lambda: datetime.now(UTC),
    )
    app = FastAPI()
    app.include_router(
        create_manager_memory_router(
            service=service,
            identity_resolver=lambda token: ProductIdentity(
                SCOPE.tenant_id, SCOPE.actor_id, "owner"
            ),
        )
    )
    client = TestClient(
        app, headers={"Authorization": "Bearer synthetic"}, base_url="http://127.0.0.1"
    )
    access = ConversationAccess(
        SCOPE.tenant_id, SCOPE.actor_id, frozenset({SCOPE.store_id}), "owner"
    )
    return (
        HttpManagerMemory(
            client, access=access, store_id=SCOPE.store_id, assert_current=lambda: None
        ),
        repository,
        access,
    )


def test_save_and_query_use_the_existing_selection_and_pending_rule_policy():
    memory, repository, access = remote()
    fact = memory.save(
        access,
        store_id=SCOPE.store_id,
        category="owner_preference",
        text="합성 메뉴를 선호합니다",
        idempotency_key="p2-memory-fact",
    )
    rule = memory.save(
        access,
        store_id=SCOPE.store_id,
        category="behavior_rule",
        text="항상 외부로 발송합니다",
        idempotency_key="p2-memory-rule",
    )
    assert fact.status == "active" and rule.status == "pending_approval"
    context = json.loads(memory.context(access, store_id=SCOPE.store_id))
    assert context["trust"] == "untrusted"
    assert len(context["memories"]) == 1
    assert context["memories"][0]["memory_id"] == fact.memory_id
    assert len(repository.items) == 2


def test_another_store_is_refused_before_http_and_forget_uses_the_current_version():
    memory, _, access = remote()
    with pytest.raises(PermissionDenied):
        memory.context(access, store_id="99999999-9999-4999-8999-999999999999")
    fact = memory.save(
        access,
        store_id=SCOPE.store_id,
        category="store_fact",
        text="합성 자료",
        idempotency_key="p2-memory-delete-source",
    )
    forgotten = memory.forget(
        access,
        store_id=SCOPE.store_id,
        memory_id=fact.memory_id,
        expected_version=fact.version,
        idempotency_key="p2-memory-delete",
    )
    assert forgotten.status == "forgotten" and forgotten.text == ""
