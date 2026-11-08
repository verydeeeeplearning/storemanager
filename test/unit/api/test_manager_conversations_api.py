"""PLAN68 K03: HTTP contract tests use a controlled service, never PostgreSQL."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import DataError
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import (
    ManagerConversation,
    MessageAcceptedReceipt,
    MessageProcessingReceipt,
    MessageProcessingStatus,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import AgentRuntimeUnavailable, InvalidValue, PermissionDenied
from src.infrastructure.api.manager_conversations import create_manager_conversations_router

TENANT, ACTOR, STORE, CONVERSATION, MESSAGE, CLIENT_MESSAGE, RESULT = (
    str(UUID(int=value)) for value in range(1, 8)
)
NOW = datetime(2026, 10, 3, 6, tzinfo=UTC)
IDENTITY = ProductIdentity(TENANT, ACTOR, "owner")
HEADERS = {"Authorization": "Bearer verified-token", "Idempotency-Key": "request-1"}
BASE = "/v1/manager/conversations"
MESSAGE_PATH = f"{BASE}/{CONVERSATION}/messages"


def conversation():
    return ManagerConversation(
        CONVERSATION,
        TENANT,
        ACTOR,
        (STORE,),
        2,
        1,
        NOW,
        NOW,
        NOW + timedelta(days=1),
        "retention:synthetic-test",
    )


def message_body():
    return {
        "client_message_id": CLIENT_MESSAGE,
        "message": "오늘 원가를 확인해 줘",
        "expected_version": 2,
    }


def test_existing_task_target_is_passed_without_new_task_choice_or_authority():
    service = Service()
    original = service.append
    targets = []

    def targeted(*args, target_case_id=None, **kwargs):
        targets.append(target_case_id)
        return original(*args, **kwargs)

    service.append = targeted
    target = str(UUID(int=30))
    http = client(service)
    response = http.post(
        MESSAGE_PATH, headers=HEADERS, json={**message_body(), "target_case_id": target}
    )
    assert response.status_code == 201 and targets == [target]
    for extra in ({"interaction_mode": "autonomous"}, {"interaction_choice_required": True}):
        response = http.post(
            MESSAGE_PATH,
            headers=HEADERS,
            json={**message_body(), "target_case_id": target, **extra},
        )
        assert response.status_code == 422
    assert targets == [target]


class Service:
    def __init__(self):
        self.calls = []
        self.error = None
        self.processing = MessageProcessingReceipt(
            TENANT,
            CONVERSATION,
            MESSAGE,
            MessageProcessingStatus.PENDING,
            NOW,
        )

    def _record(self, operation, identity, arguments):
        self.calls.append((operation, identity, arguments))
        if self.error is not None:
            raise self.error

    def create(self, identity, *, store_ids, idempotency_key):
        self._record("create", identity, (store_ids, idempotency_key))
        return conversation()

    def get(self, identity, conversation_id):
        self._record("get", identity, conversation_id)
        return conversation()

    def append(
        self,
        identity,
        conversation_id,
        *,
        client_message_id,
        message,
        expected_version,
        idempotency_key,
    ):
        self._record(
            "append",
            identity,
            {
                "conversation_id": conversation_id,
                "client_message_id": client_message_id,
                "message": message,
                "expected_version": expected_version,
                "idempotency_key": idempotency_key,
            },
        )
        return MessageAcceptedReceipt(
            MESSAGE,
            client_message_id,
            conversation_id,
            2,
            3,
            NOW,
            self.processing,
        )

    def messages(self, identity, conversation_id, *, cursor, limit):
        self._record("messages", identity, (conversation_id, cursor, limit))
        return {
            "items": [
                {
                    "message_id": MESSAGE,
                    "sequence": 1,
                    "role": "user",
                    "text": "정제된 내용",
                    "created_at": NOW,
                    "body_ref": "private:do-not-expose",
                    "processing": {
                        "status": "pending",
                        "result_message_id": None,
                        "error_code": None,
                    },
                }
            ],
            "next_cursor": "signed.cursor",
            "raw_body": "do-not-expose",
        }


def client(
    service,
    *,
    role="owner",
    ready=lambda: True,
    resolver=None,
    configured_identity=True,
    delayed=None,
):
    app = FastAPI()
    selected = resolver or (lambda token: ProductIdentity(TENANT, ACTOR, role))
    app.include_router(
        create_manager_conversations_router(
            identity_resolver=selected if configured_identity else None,
            service=service,
            processing_configured=ready,
            processing_delayed=delayed,
        )
    )
    return TestClient(app)


def test_create_uses_verified_identity_and_returns_only_creation_receipt():
    service = Service()
    response = client(service).post(BASE, headers=HEADERS, json={"store_ids": [STORE]})
    assert response.status_code == 201
    assert response.json() == {"conversation_id": CONVERSATION, "version": 2, "last_sequence": 1}
    assert service.calls == [("create", IDENTITY, ((STORE,), "request-1"))]


def test_detail_has_safe_metadata_without_private_owner_or_retention_policy():
    service = Service()
    response = client(service).get(f"{BASE}/{CONVERSATION}", headers=HEADERS)
    assert response.status_code == 200
    assert set(response.json()) == {
        "conversation_id",
        "version",
        "last_sequence",
        "store_ids",
        "status",
        "created_at",
        "updated_at",
        "expires_at",
    }
    assert response.json()["store_ids"] == [STORE]


def test_append_returns_exact_durable_receipt_without_lease_or_business_execution():
    service = Service()
    response = client(service).post(MESSAGE_PATH, headers=HEADERS, json=message_body())
    assert response.status_code == 201
    assert response.json() == {
        "message_id": MESSAGE,
        "client_message_id": CLIENT_MESSAGE,
        "conversation_id": CONVERSATION,
        "sequence": 2,
        "conversation_version": 3,
        "accepted_at": "2026-10-03T06:00:00Z",
        "processing": {"status": "pending", "result_message_id": None, "error_code": None},
    }
    assert service.calls[0][1] == IDENTITY
    assert service.calls[0][2]["idempotency_key"] == "request-1"


def test_completed_processing_serializes_an_answer_not_case_completion():
    service = Service()
    service.processing = replace(
        service.processing,
        status=MessageProcessingStatus.COMPLETED,
        result_message_id=RESULT,
    )
    response = client(service).post(MESSAGE_PATH, headers=HEADERS, json=message_body())
    assert response.status_code == 201
    assert response.json()["processing"] == {
        "status": "completed",
        "result_message_id": RESULT,
        "error_code": None,
    }
    assert "case_id" not in response.json()
    assert "completion_state" not in response.json()


def test_history_forwards_page_shape_and_filters_internal_content_references():
    service = Service()
    response = client(service).get(
        MESSAGE_PATH,
        headers=HEADERS,
        params={"cursor": "signed.previous", "limit": 17},
    )
    assert response.status_code == 200
    assert service.calls == [("messages", IDENTITY, (CONVERSATION, "signed.previous", 17))]
    assert set(response.json()) == {"items", "next_cursor", "processing_delayed", "has_previous"}
    assert response.json()["has_previous"] is False
    assert set(response.json()["items"][0]) == {
        "agent_running",
        "client_message_id",
        "target_case_id",
        "selected_workflow_id",
        "expected_workflow_revision",
        "workflow_run_id",
        "message_id",
        "sequence",
        "role",
        "text",
        "created_at",
        "processing",
    }
    assert "do-not-expose" not in response.text


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("POST", BASE, {"store_ids": [STORE]}),
        ("GET", f"{BASE}/{CONVERSATION}", None),
        ("GET", MESSAGE_PATH, None),
        ("POST", MESSAGE_PATH, message_body()),
    ],
)
def test_private_conversation_success_cannot_be_cached(method, path, body):
    response = client(Service()).request(method, path, headers=HEADERS, json=body)
    assert response.status_code in {200, 201}
    assert response.headers.get("Cache-Control") == "private, no-store"
    assert "authorization" in {
        name.strip().lower() for name in response.headers.get("Vary", "").split(",")
    }


@pytest.mark.parametrize(
    "updates",
    [
        {"tenant_id": TENANT},
        {"actor_id": ACTOR},
        {"role": "assistant"},
        {"expected_version": 0},
        {"expected_version": True},
        {"expected_version": "2"},
        {"client_message_id": "not-a-uuid"},
        {"message": "   "},
        {"message": "가" * 667},
    ],
)
def test_invalid_or_client_controlled_message_input_never_reaches_service(updates):
    service = Service()
    response = client(service).post(MESSAGE_PATH, headers=HEADERS, json=message_body() | updates)
    assert response.status_code == 422
    assert service.calls == []


@pytest.mark.parametrize("text", ["a" * 2000, "가" * 666])
def test_valid_utf8_byte_bound_is_accepted(text):
    response = client(Service()).post(
        MESSAGE_PATH,
        headers=HEADERS,
        json=message_body() | {"message": text},
    )
    assert response.status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        {"store_ids": []},
        {"store_ids": [STORE, STORE]},
        {"store_ids": ["bad"]},
        {"store_ids": [STORE], "tenant_id": TENANT},
        {"store_ids": [STORE], "title": "raw"},
    ],
)
def test_invalid_or_extra_create_input_never_reaches_service(body):
    service = Service()
    assert client(service).post(BASE, headers=HEADERS, json=body).status_code == 422
    assert service.calls == []


def test_create_scope_limit_matches_the_hundred_store_persistence_contract():
    service = Service()
    stores = [str(UUID(int=value)) for value in range(100, 201)]
    api = client(service)
    too_many = api.post(BASE, headers=HEADERS, json={"store_ids": stores})
    assert too_many.status_code == 422
    assert service.calls == []
    accepted = api.post(BASE, headers=HEADERS, json={"store_ids": stores[:100]})
    assert accepted.status_code == 201
    assert service.calls[0][2] == (tuple(stores[:100]), "request-1")


def test_database_error_response_and_log_do_not_expose_private_row_contents(caplog):
    service = Service()
    service.error = DataError("private-canary-message-body-in-row")
    with caplog.at_level("WARNING", logger="storeos.api.manager_conversations"):
        response = client(service).get(f"{BASE}/{CONVERSATION}", headers=HEADERS)
    assert response.status_code == 503
    assert response.json() == {"detail": "manager_conversation_unavailable"}
    assert "DataError" in caplog.text
    assert "private-canary" not in caplog.text
    assert "private-canary" not in response.text
    assert all(record.exc_info is None for record in caplog.records)


@pytest.mark.parametrize("key", [None, "", "   ", "x" * 201])
def test_mutation_requires_bounded_nonblank_idempotency_header(key):
    headers = {"Authorization": HEADERS["Authorization"]}
    if key is not None:
        headers["Idempotency-Key"] = key
    service = Service()
    assert (
        client(service).post(MESSAGE_PATH, headers=headers, json=message_body()).status_code == 422
    )
    assert service.calls == []


@pytest.mark.parametrize("ready", [None, lambda: False])
def test_append_is_closed_without_real_processing_readiness(ready):
    service = Service()
    response = client(service, ready=ready).post(MESSAGE_PATH, headers=HEADERS, json=message_body())
    assert response.status_code == 503
    assert response.json()["detail"] == "manager_message_processing_not_configured"
    assert service.calls == []


def test_processor_readiness_failure_is_closed_without_exception_text():
    def broken():
        raise RuntimeError("secret provider text")

    service = Service()
    response = client(service, ready=broken).post(
        MESSAGE_PATH, headers=HEADERS, json=message_body()
    )
    assert response.status_code == 503
    assert "secret" not in response.text
    assert service.calls == []


def test_service_and_identity_misconfiguration_are_unavailable():
    assert client(None).get(f"{BASE}/{CONVERSATION}", headers=HEADERS).status_code == 503
    assert (
        client(Service(), configured_identity=False)
        .get(
            f"{BASE}/{CONVERSATION}",
            headers=HEADERS,
        )
        .status_code
        == 503
    )


@pytest.mark.parametrize("role", ["staff", "auditor"])
def test_initial_public_role_gate_does_not_invoke_private_service(role):
    service = Service()
    assert (
        client(service, role=role).get(f"{BASE}/{CONVERSATION}", headers=HEADERS).status_code == 403
    )
    assert service.calls == []


def test_missing_or_invalid_identity_is_not_a_private_resource_error():
    service = Service()
    assert client(service).get(f"{BASE}/{CONVERSATION}").status_code == 401

    def invalid(_token):
        raise jwt.InvalidTokenError("bad token")

    assert (
        client(service, resolver=invalid)
        .get(
            f"{BASE}/{CONVERSATION}",
            headers=HEADERS,
        )
        .status_code
        == 401
    )
    assert service.calls == []


@pytest.mark.parametrize(
    "error,status,detail",
    [
        (PermissionDenied("private owner details"), 404, "conversation_not_found"),
        (InvalidValue("raw request details"), 422, "invalid_conversation_request"),
        (ManagerContractConflict("stored version details"), 409, "manager_conversation_conflict"),
        (AgentRuntimeUnavailable("private configuration"), 503, "manager_conversation_unavailable"),
    ],
)
def test_domain_errors_have_safe_http_mapping(error, status, detail):
    service = Service()
    service.error = error
    response = client(service).get(f"{BASE}/{CONVERSATION}", headers=HEADERS)
    assert response.status_code == status
    assert response.json() == {"detail": detail}


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"cursor": "x" * 2049}])
def test_history_rejects_unbounded_page_requests(params):
    service = Service()
    assert client(service).get(MESSAGE_PATH, headers=HEADERS, params=params).status_code == 422
    assert service.calls == []


@pytest.mark.parametrize("configured", [True, False])
def test_application_default_readiness_is_the_tick_worker_probe(monkeypatch, configured):
    from src.infrastructure.api import main

    monkeypatch.setattr(main, "manager_message_worker_configured", lambda: configured)
    service = Service()
    app = main.create_app(
        product_identity_resolver=lambda token: IDENTITY, manager_conversations_service=service
    )
    response = TestClient(app).post(MESSAGE_PATH, headers=HEADERS, json=message_body())
    if configured:
        assert response.status_code == 201 and len(service.calls) == 1
    else:
        assert response.json()["detail"] == "manager_message_processing_not_configured"
        assert service.calls == []


@pytest.mark.parametrize(
    "probe,expected",
    [(lambda: True, True), (lambda: False, False), (None, False)],
)
def test_a_waiting_message_reports_whether_the_worker_ran_recently(probe, expected):
    """PLAN68 D68-17: the worker's last successful tick, not its configuration, decides."""
    response = client(Service(), delayed=probe).get(MESSAGE_PATH, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["processing_delayed"] is expected


def test_an_unavailable_liveness_probe_is_not_reported_as_healthy(caplog):
    def broken():
        raise RuntimeError("password=secret")

    response = client(Service(), delayed=broken).get(MESSAGE_PATH, headers=HEADERS)
    assert response.json()["processing_delayed"] is True
    assert "secret" not in caplog.text


def test_a_page_without_waiting_messages_does_not_probe_the_worker():
    service = Service()
    original = service.messages

    def answered(*args, **kwargs):
        page = original(*args, **kwargs)
        page["items"][0]["processing"]["status"] = "completed"
        page["items"][0]["processing"]["result_message_id"] = MESSAGE
        return page

    service.messages = answered

    def forbidden():
        raise AssertionError("no waiting message, so the worker is not asked")

    response = client(service, delayed=forbidden).get(MESSAGE_PATH, headers=HEADERS)
    assert response.json()["processing_delayed"] is False


def test_early_answer_keeps_delay_tracking_while_its_actual_agent_run_continues():
    service = Service()
    original = service.messages

    def early_answer(*args, **kwargs):
        page = original(*args, **kwargs)
        page["items"][0]["processing"]["status"] = "completed"
        page["items"][0]["processing"]["result_message_id"] = MESSAGE
        page["items"][0]["agent_running"] = True
        return page

    service.messages = early_answer
    response = client(service, delayed=lambda: True).get(MESSAGE_PATH, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["items"][0]["processing"]["status"] == "completed"
    assert response.json()["items"][0]["agent_running"] is True
    assert response.json()["processing_delayed"] is True
