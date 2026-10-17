"""The production app exposes the supplied durable service without opening processing."""

from fastapi.testclient import TestClient
from src.infrastructure.api.main import create_app
from test.unit.api.test_manager_conversations_api import (
    BASE,
    HEADERS,
    IDENTITY,
    MESSAGE_PATH,
    STORE,
    Service,
    message_body,
)


def test_actual_app_registers_manager_metadata_and_keeps_processing_closed(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)
    monkeypatch.delenv("MANAGER_CONVERSATIONS_ENABLED", raising=False)
    service = Service()
    app = create_app(
        product_identity_resolver=lambda token: IDENTITY, manager_conversations_service=service
    )
    client = TestClient(app)
    created = client.post(BASE, headers=HEADERS, json={"store_ids": [STORE]})
    assert created.status_code == 201
    blocked = client.post(MESSAGE_PATH, headers=HEADERS, json=message_body())
    assert blocked.status_code == 503
    assert [call[0] for call in service.calls] == ["create"]
    # 질문 패널 API 는 PLAN70 Phase 8 8.7 2단계에서 지웠다. 조회는 매니저 도구가 맡는다.
    assert "/v1/assistant/conversations" not in app.openapi()["paths"]
    assert not [path for path in app.openapi()["paths"] if path.startswith("/v1/assistant")]


def test_actual_app_can_bind_an_explicit_controlled_processor_for_local_acceptance(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)
    app = create_app(
        product_identity_resolver=lambda token: IDENTITY,
        manager_conversations_service=Service(),
        manager_message_processing_ready=lambda: True,
    )
    response = TestClient(app).post(MESSAGE_PATH, headers=HEADERS, json=message_body())
    assert response.status_code == 201
    assert response.json()["processing"]["status"] == "pending"
