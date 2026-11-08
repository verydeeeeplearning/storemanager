"""P2: TTL 정리 지연과 무관하게 원래 입력 기한·범위를 지킵니다."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from agents.shared import access
from agents.shared.factory import AgentScope
from agents.shared.storage import (
    StorageBinding,
    StoragePrincipal,
    StorageServices,
    configure_storage_services,
)
from langgraph_sdk import Auth

NOW = datetime(2026, 11, 3, 9, tzinfo=UTC)
SCOPE = AgentScope(
    tenant_id="11111111-1111-4111-8111-111111111111",
    store_id="44444444-4444-4444-8444-444444444444",
    actor_id="22222222-2222-4222-8222-222222222222",
)


@pytest.fixture
def storage():
    clock = SimpleNamespace(now=NOW)
    binding = StorageBinding(
        ref="storage:synthetic-1",
        scope=SCOPE,
        thread_id=str(uuid4()),
        source_ref="input:synthetic-1",
        input_expires_at=NOW + timedelta(minutes=3),
    )
    principal = StoragePrincipal(scope=SCOPE, binding_ref=binding.ref)
    records = {binding.ref: binding}
    services = StorageServices(
        authenticate=lambda headers: principal,
        resolve=lambda ref, scope: records[ref],
        clock=lambda: clock.now,
    )
    configure_storage_services(services)
    yield services, binding, principal, records, clock
    configure_storage_services(None)


def user(principal: StoragePrincipal, *, method="GET"):
    return SimpleNamespace(
        identity=principal.scope.actor_id,
        tenant_id=principal.scope.tenant_id,
        store_id=principal.scope.store_id,
        actor_id=principal.scope.actor_id,
        storage_ref=principal.binding_ref,
        storage_cleanup=principal.cleanup,
        storage_http_method=method,
    )


def ctx(principal: StoragePrincipal, method="GET"):
    return SimpleNamespace(user=user(principal, method=method))


def test_creation_cannot_extend_the_source_deadline_or_replace_its_owner(storage):
    _, binding, principal, _, _ = storage
    value = {
        "thread_id": binding.thread_id,
        "metadata": {"storage_ref": "forged", "tenant_id": "forged", "input_expires_at": "2999"},
        "ttl": {"ttl": 9999999, "strategy": "keep_latest"},
    }
    result = asyncio.run(access.thread_create(ctx(principal), value))
    assert result["storage_ref"] == binding.ref
    assert value["metadata"]["input_expires_at"] == binding.input_expires_at.isoformat()
    assert value["metadata"]["tenant_id"] == SCOPE.tenant_id
    assert value["ttl"]["strategy"] == "delete"
    assert value["ttl"]["ttl"] <= 3


@pytest.mark.parametrize("handler", ("thread_read", "thread_update", "thread_run", "thread_search"))
def test_expired_data_is_refused_even_if_the_server_has_not_deleted_it(handler, storage):
    _, binding, principal, _, clock = storage
    clock.now = binding.input_expires_at
    value = {"thread_id": binding.thread_id, "kwargs": {"context": {}}}
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        asyncio.run(getattr(access, handler)(ctx(principal), value))
    assert caught.value.status_code == 404


@pytest.mark.parametrize("field", ("tenant_id", "store_id", "actor_id"))
def test_another_scope_cannot_use_a_known_storage_reference(field, storage):
    services, binding, principal, _, _ = storage
    forged = replace(principal, scope=replace(SCOPE, **{field: "other"}))
    with pytest.raises(Auth.exceptions.HTTPException):
        asyncio.run(access.thread_read(ctx(forged), {"thread_id": binding.thread_id}))


def test_a_binding_cannot_be_used_for_another_thread(storage):
    _, _, principal, _, _ = storage
    with pytest.raises(Auth.exceptions.HTTPException):
        asyncio.run(access.thread_read(ctx(principal), {"thread_id": str(uuid4())}))


def test_search_is_bound_to_one_authorized_source_and_cannot_read_other_threads(storage):
    _, binding, principal, _, _ = storage
    value = {"metadata": {"storage_ref": "other"}}
    assert asyncio.run(access.thread_search(ctx(principal), value))["storage_ref"] == binding.ref
    assert value["metadata"]["storage_ref"] == binding.ref


def test_cleanup_can_only_delete_or_check_existence_after_expiry(storage):
    _, binding, principal, _, clock = storage
    cleanup = replace(principal, cleanup=True)
    clock.now = binding.input_expires_at
    asyncio.run(access.thread_delete(ctx(cleanup, "DELETE"), {"thread_id": binding.thread_id}))
    asyncio.run(access.thread_read(ctx(cleanup, "HEAD"), {"thread_id": binding.thread_id}))
    for method in ("GET", "POST"):
        with pytest.raises(Auth.exceptions.HTTPException):
            asyncio.run(access.thread_read(ctx(cleanup, method), {"thread_id": binding.thread_id}))


def test_expired_source_does_not_become_readable_when_cleanup_is_unavailable(storage):
    _, binding, principal, records, clock = storage
    records.clear()
    with pytest.raises(Auth.exceptions.HTTPException):
        asyncio.run(access.thread_read(ctx(principal), {"thread_id": binding.thread_id}))


def test_storage_config_is_not_optional_on_the_operating_entry():
    from agents.shared.storage import require_storage_services

    configure_storage_services(None)
    with pytest.raises(Exception, match="storage"):
        require_storage_services()
