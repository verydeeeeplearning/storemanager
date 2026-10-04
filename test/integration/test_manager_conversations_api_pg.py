"""PLAN68 K03: authenticated app -> use case -> private app-role PostgreSQL.

The processor readiness seam is controlled; this proves durable intake, not K04
model processing or autonomous work completion.
"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.manager_conversations import ManagerConversations
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess, ConversationMessage
from src.domain.services.conversation_cursor import ConversationCursorCodec
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
)

pytestmark = pytest.mark.integration
BASE = "/v1/manager/conversations"
KEY = b"plan68-api-test-cursor-secret-32-bytes"


@pytest.fixture
def intake(seed_tenants, pg_admin, app_conn_factory, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)
    monkeypatch.delenv("MANAGER_CONVERSATIONS_ENABLED", raising=False)
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    actors = {token: str(uuid4()) for token in ("owner", "other")}
    for actor in actors.values():
        pg_admin.execute(
            "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')", (actor, tenant)
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
            "VALUES (%s,%s,%s,'owner','active')",
            (str(uuid4()), tenant, actor),
        )

    def client(*, ready=True, selected_store_id=None):
        service = ManagerConversations(
            PostgresManagerConversationRepository(app_conn_factory),
            PostgresManagerConversationAccess(app_conn_factory),
            cursor_codec=ConversationCursorCodec(KEY),
            retention_policy_ref="retention:synthetic-intake-test",
            retention_seconds=3600,
            processing_ready=lambda: ready,
        )
        return TestClient(
            create_app(
                product_identity_resolver=lambda token: ProductIdentity(
                    tenant, actors[token], "owner", selected_store_id
                ),
                manager_conversations_service=service,
                manager_message_processing_ready=lambda: ready,
            )
        )

    return {
        "client": client,
        "admin": pg_admin,
        "tenant": tenant,
        "store": store,
        "other_store": seed_tenants["store_b"],
        "actors": actors,
        "app_factory": app_conn_factory,
    }


def headers(key, *, actor="owner"):
    return {"Authorization": f"Bearer {actor}", "Idempotency-Key": key}


def create(client, intake):
    response = client.post(BASE, headers=headers("create"), json={"store_ids": [intake["store"]]})
    assert response.status_code == 201, response.text
    return response.json()["conversation_id"]


def test_app_intake_replay_and_new_service_read_the_same_private_message(intake):
    client = intake["client"]()
    conversation_id = create(client, intake)
    path = f"{BASE}/{conversation_id}/messages"
    body = {
        "client_message_id": str(uuid4()),
        "message": "오늘 마진을 확인해 줘",
        "expected_version": 1,
    }
    first = client.post(path, headers=headers("message"), json=body)
    assert first.status_code == 201, first.text
    replay = client.post(path, headers=headers("message"), json=body)
    assert replay.status_code == 201
    assert replay.json() == first.json()
    assert first.json()["processing"]["status"] == "pending"
    fresh = intake["client"]()
    history = fresh.get(path, headers=headers("read"))
    assert history.status_code == 200, history.text
    assert history.json()["items"][0]["text"] == body["message"]
    assert history.json()["items"][0]["processing"]["status"] == "pending"
    assert fresh.get(path, headers=headers("read", actor="other")).status_code == 404
    for table in (
        "agent_conversation_contents",
        "agent_conversation_messages",
        "agent_message_processing",
    ):
        count = intake["admin"].execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        assert count == 1


def test_atomic_worker_result_is_visible_after_api_recreation(intake, admin_conn_factory):
    from src.infrastructure.persistence.manager_message_processing import (
        PostgresManagerMessageProcessingRepository,
    )

    client = intake["client"]()
    conversation_id = create(client, intake)
    path = f"{BASE}/{conversation_id}/messages"
    accepted = client.post(
        path,
        headers=headers("message"),
        json={
            "client_message_id": str(uuid4()),
            "message": "마진 자료를 확인해 줘",
            "expected_version": 1,
        },
    )
    assert accepted.status_code == 201, accepted.text
    message_id = accepted.json()["message_id"]
    access = ConversationAccess(
        intake["tenant"], intake["actors"]["owner"], frozenset({intake["store"]}), "owner"
    )
    repository = PostgresManagerMessageProcessingRepository(
        intake["app_factory"], maintenance_conn_factory=admin_conn_factory
    )
    claimed = repository.claim(
        message_id,
        access,
        owner="api-test-worker",
        now=datetime.now(UTC),
        lease_seconds=30,
        max_attempts=3,
    )
    now = datetime.now(UTC)
    prepared = repository.prepare_content(
        conversation_id, access, "원가 자료가 부족해 확인이 필요합니다.", now=now
    )
    answer = ConversationMessage(
        intake["tenant"],
        conversation_id,
        str(uuid4()),
        str(uuid4()),
        2,
        "assistant",
        prepared,
        now,
    )
    repository.complete(
        message_id,
        access,
        answer,
        owner="api-test-worker",
        expected_generation=claimed.claim_generation,
        now=datetime.now(UTC),
    )
    fresh = intake["client"]()
    history = fresh.get(path, headers=headers("read"))
    assert history.status_code == 200, history.text
    items = history.json()["items"]
    assert [item["message_id"] for item in items] == [message_id, answer.message_id]
    assert items[0]["processing"]["status"] == "completed"
    assert items[0]["processing"]["result_message_id"] == answer.message_id
    assert items[1]["text"] == "원가 자료가 부족해 확인이 필요합니다."
    assert items[1]["processing"] is None
    # This tests stored controlled output, not a model/intent/case consumer.


def test_cursor_does_not_add_new_messages_to_an_existing_page_snapshot(intake):
    client = intake["client"]()
    conversation_id = create(client, intake)
    path = f"{BASE}/{conversation_id}/messages"
    for sequence in range(1, 4):
        response = client.post(
            path,
            headers=headers(f"message-{sequence}"),
            json={
                "client_message_id": str(uuid4()),
                "message": f"업무 확인 {sequence}",
                "expected_version": sequence,
            },
        )
        assert response.status_code == 201, response.text
    first = client.get(path, headers=headers("read"), params={"limit": 2}).json()
    later = client.post(
        path,
        headers=headers("message-4"),
        json={
            "client_message_id": str(uuid4()),
            "message": "새 업무 확인",
            "expected_version": 4,
        },
    )
    assert later.status_code == 201, later.text
    second = client.get(
        path, headers=headers("read"), params={"limit": 2, "cursor": first["next_cursor"]}
    )
    assert second.status_code == 200, second.text
    assert [row["sequence"] for row in second.json()["items"]] == [3]
    assert second.json()["next_cursor"] is None


def test_revocation_blocks_history_and_previously_accepted_idempotency_replay(intake):
    client = intake["client"]()
    conversation_id = create(client, intake)
    path = f"{BASE}/{conversation_id}/messages"
    body = {"client_message_id": str(uuid4()), "message": "자료 확인", "expected_version": 1}
    assert client.post(path, headers=headers("message"), json=body).status_code == 201
    intake["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (intake["actors"]["owner"],),
    )
    assert client.get(path, headers=headers("read")).status_code == 404
    assert client.post(path, headers=headers("message"), json=body).status_code == 404
    assert (
        intake["admin"]
        .execute("SELECT count(*) AS n FROM agent_conversation_messages")
        .fetchone()["n"]
        == 1
    )


def test_no_processor_means_no_content_or_message_write(intake):
    client = intake["client"](ready=False)
    conversation_id = create(client, intake)
    response = client.post(
        f"{BASE}/{conversation_id}/messages",
        headers=headers("message"),
        json={
            "client_message_id": str(uuid4()),
            "message": "자료 확인",
            "expected_version": 1,
        },
    )
    assert response.status_code == 503
    assert (
        intake["admin"]
        .execute("SELECT count(*) AS n FROM agent_conversation_contents")
        .fetchone()["n"]
        == 0
    )


def test_other_tenant_store_is_rejected_before_any_conversation_is_created(intake):
    response = intake["client"]().post(
        BASE, headers=headers("create"), json={"store_ids": [intake["other_store"]]}
    )
    assert response.status_code == 404
    assert (
        intake["admin"].execute("SELECT count(*) AS n FROM agent_conversations").fetchone()["n"]
        == 0
    )


def test_owner_selected_store_is_context_not_a_reduction_of_tenant_wide_authority(intake):
    extra = str(uuid4())
    intake["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'second store')",
        (extra, intake["tenant"]),
    )
    client = intake["client"](selected_store_id=intake["store"])
    created = client.post(
        BASE, headers=headers("multi-store"), json={"store_ids": [intake["store"], extra]}
    )
    assert created.status_code == 201, created.text
    detail = client.get(f"{BASE}/{created.json()['conversation_id']}", headers=headers("read"))
    assert detail.status_code == 200
    assert set(detail.json()["store_ids"]) == {intake["store"], extra}


def test_revisit_lists_own_conversations_newest_first_across_pages(intake):
    """PLAN_68 §15.2: 앱을 다시 열면 같은 대화를 목록에서 다시 찾을 수 있다."""
    client = intake["client"]()
    created = []
    for n in range(3):
        response = client.post(
            BASE, headers=headers(f"create-{n}"), json={"store_ids": [intake["store"]]}
        )
        assert response.status_code == 201, response.text
        created.append(response.json()["conversation_id"])

    fresh = intake["client"]()
    first = fresh.get(BASE, params={"limit": 2}, headers=headers("list"))
    assert first.status_code == 200, first.text
    assert first.headers["Cache-Control"] == "private, no-store"
    assert [item["conversation_id"] for item in first.json()["items"]] == created[:0:-1]
    assert first.json()["items"][0]["store_ids"] == [intake["store"]]
    cursor = first.json()["next_cursor"]
    assert cursor

    second = fresh.get(BASE, params={"limit": 2, "cursor": cursor}, headers=headers("list"))
    assert second.status_code == 200, second.text
    assert [item["conversation_id"] for item in second.json()["items"]] == [created[0]]
    assert second.json()["next_cursor"] is None

    # A cursor issued to one actor cannot page through another actor's list.
    other = fresh.get(
        BASE, params={"limit": 2, "cursor": cursor}, headers=headers("list", actor="other")
    )
    assert other.status_code == 422
    empty = fresh.get(BASE, headers=headers("list", actor="other"))
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "next_cursor": None}
