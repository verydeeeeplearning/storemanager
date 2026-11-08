"""BaseStore HTTP 연결도 서울의 현재 매장 범위와 보호 기억 규칙에 묶입니다."""

from __future__ import annotations

import pytest
from agents.shared.seoul_store import SeoulStore
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.store.memory import InMemoryStore
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.infrastructure.api.agent_store import AgentStoreService, create_agent_store_router

from test.support.plan76_graphs import SCOPE


class Access:
    revoked = False

    def resolve(self, identity):
        if self.revoked:
            raise PermissionDenied("revoked")
        return ConversationAccess(
            identity.tenant_id, identity.actor_id, frozenset({SCOPE.store_id}), "owner"
        )


def clients():
    access, store = Access(), InMemoryStore()
    app = FastAPI()
    app.include_router(
        create_agent_store_router(
            service=AgentStoreService(access, lambda current: store),
            identity_resolver=lambda token: ProductIdentity(
                SCOPE.tenant_id, SCOPE.actor_id, "owner"
            ),
        )
    )
    http = TestClient(
        app, base_url="http://127.0.0.1", headers={"Authorization": "Bearer synthetic"}
    )
    return (
        SeoulStore(http, store_id=SCOPE.store_id, assert_current=lambda: None),
        http,
        access,
        store,
    )


def test_new_graph_store_reads_the_same_seoul_value_without_cloud_persistence():
    first, http, _, backing = clients()
    namespace = ("store", SCOPE.store_id)
    first.put(namespace, "p2.txt", {"content": "synthetic durable note"})
    second = SeoulStore(http, store_id=SCOPE.store_id, assert_current=lambda: None)
    assert second.get(namespace, "p2.txt").value == {"content": "synthetic durable note"}
    assert second.search(namespace)[0].key == "p2.txt"
    assert backing.get(namespace, "p2.txt").value == second.get(namespace, "p2.txt").value
    second.delete(namespace, "p2.txt")
    assert first.get(namespace, "p2.txt") is None


@pytest.mark.parametrize(
    "namespace",
    (
        ("store", "99999999-9999-4999-8999-999999999999"),
        ("manager_memory", SCOPE.store_id),
        (),
    ),
)
def test_known_foreign_or_protected_namespaces_are_refused(namespace):
    proxy, _, _, _ = clients()
    with pytest.raises((PermissionDenied, RuntimeError)):
        proxy.search(namespace)


def test_revocation_is_checked_at_the_seoul_endpoint_on_every_request():
    proxy, _, access, backing = clients()
    namespace = ("store", SCOPE.store_id)
    proxy.put(namespace, "safe", {"content": "synthetic"})
    access.revoked = True
    with pytest.raises(PermissionDenied):
        proxy.put(namespace, "safe", {"content": "forged"})
    assert backing.get(namespace, "safe").value["content"] == "synthetic"


def test_payload_cannot_select_another_tenant_and_shared_source_is_read_only():
    proxy, http, _, _ = clients()
    forged = http.post(
        "/v1/agent-store/batch",
        json={
            "store_id": SCOPE.store_id,
            "tenant_id": "other",
            "operations": [],
        },
    )
    assert forged.status_code == 422
    with pytest.raises(PermissionDenied):
        proxy.put(("shared",), "source", {"content": "overwrite"})


def test_server_container_binds_both_tool_closures_and_filesystem_to_seoul():
    from agents.shared.seoul_store import build_seoul_container, validate_seoul_container
    from src.infrastructure.agents.external.notifier import ConsoleNotifier

    proxy, _, _, _ = clients()
    container = build_seoul_container(store=proxy, notifier=ConsoleNotifier())
    assert container.store is proxy
    assert all(backend._store is proxy for backend in container.backend.routes.values())
    validate_seoul_container(container, SCOPE.store_id)


def test_cloud_runtime_store_fallback_is_rejected():
    from agents.shared.factory import GraphServerNotConfigured
    from agents.shared.seoul_store import validate_seoul_container
    from src.infrastructure.agents.config.container import build_container

    with pytest.raises(GraphServerNotConfigured):
        validate_seoul_container(build_container(store=InMemoryStore()), SCOPE.store_id)


@pytest.mark.parametrize("enabled", (False, True))
def test_real_api_app_keeps_remote_store_behind_its_own_disabled_by_default_flag(enabled):
    from src.infrastructure.api.feature_flags import Plan40FeatureFlags
    from src.infrastructure.api.main import create_app

    backing, access = InMemoryStore(), Access()
    app = create_app(
        readiness_probe=lambda: [],
        product_identity_resolver=lambda token: ProductIdentity(
            SCOPE.tenant_id, SCOPE.actor_id, "owner"
        ),
        agent_store_service=AgentStoreService(access, lambda current: backing),
        plan40_feature_flags=Plan40FeatureFlags({"AGENT_REMOTE_STORE": enabled}),
    )
    client = TestClient(app, headers={"Authorization": "Bearer synthetic"})
    response = client.post(
        "/v1/agent-store/batch",
        json={
            "store_id": SCOPE.store_id,
            "operations": [{"op": "get", "namespace": ["store", SCOPE.store_id], "key": "note"}],
        },
    )
    assert response.status_code == (200 if enabled else 503)
    assert response.json() == (
        {"results": [None]}
        if enabled
        else {
            "detail": "feature_disabled",
            "featureFlag": "AGENT_REMOTE_STORE",
        }
    )
