"""연결 설정 추가, 수정, 해제 (P71-F049 L2, 실 PostgreSQL).

## 무엇이 없었나

`pos_connections` 와 `review_connections` 행을 만드는 제품 경로가 `src/` 에 0건이었다. 행은
시험 시드와 운영자 DB 작업으로만 생겼다. 이 파일은 점주가 화면에서 연결을 추가, 수정, 해제하는
경로가 다음을 지키는지 잰다.

1. 권한과 경계: owner, hq_admin 만 쓴다. 다른 매장, 다른 테넌트는 거절하거나 없는 것으로 본다.
2. 자격 증명: 값을 받지 않고 저장하지 않는다. 새 행은 자격 참조가 비어 있는 '연결 대기' 이다.
3. 상태: 점주의 어떤 동작도 `active`(확인됨)를 만들지 못한다. DB 제약이 같은 규칙을 지킨다.
4. 해제: 수신이 멈추고, 연결 행, 수신 이력, 감사 기록은 남는다.
5. 중복: 같은 매장과 공급자는 연결 하나다. 해제된 행은 같은 행을 다시 대기로 만든다.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.connection_settings import ConnectionSettings
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.provider_connection import CONNECTION_CONSENT_VERSION
from src.domain.errors import IllegalTransition, InvalidValue
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.api.pos_webhooks import (
    POS_WEBHOOK_CONTRACT_VERSION,
    PostgresPosWebhookService,
    canonical_pos_webhook_bytes,
)
from src.infrastructure.api.review_webhooks import PostgresReviewWebhookService
from src.infrastructure.persistence.connection_settings import PostgresConnectionSettings

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.support.pos_webhook import sign_pos_webhook_envelope

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 13, 12, 0, 5, tzinfo=UTC)
_STORE_A2 = "00000000-0000-4000-8000-0000000000a2"
_OWNER = "c0000000-0000-4000-8000-000000000001"
_HQ = "c0000000-0000-4000-8000-000000000002"
_MANAGER = "c0000000-0000-4000-8000-000000000003"
_STAFF = "c0000000-0000-4000-8000-000000000004"
_AUDITOR = "c0000000-0000-4000-8000-000000000005"
_OWNER_B = "c0000000-0000-4000-8000-0000000000b1"
_WEBHOOK_REF = "cred://pos/store-a/webhook"
_ACCESS_REF = "cred://pos/store-a/access"
_WEBHOOK_SECRET = "webhook-secret-value"
_REVIEW_REF = "cred://review/naver/a"
_REVIEW_SECRET = "naver-webhook-secret"

_RAW = (
    b'{"items":[{"saleId":"row-1","businessDate":"2026-07-13",'
    b'"menuId":"americano","quantity":2,"amount":9000}]}'
)


@pytest.fixture
def world(seed_tenants, app_conn_factory, pg_admin):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')", (_STORE_A2, DB_TENANT_A)
    )
    for tenant, actor, store, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _HQ, None, "hq_admin"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_B, _OWNER_B, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant, actor, store, role),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "hq": ProductIdentity(DB_TENANT_A, _HQ, "hq_admin", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }
    secrets = {_WEBHOOK_REF: _WEBHOOK_SECRET, _ACCESS_REF: "access", _REVIEW_REF: _REVIEW_SECRET}
    adapter = PostgresConnectionSettings(app_conn_factory, now=lambda: _NOW)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        connection_settings_service=ConnectionSettings(adapter),
        manager_service=PostgresManagerService(app_conn_factory, now=lambda: _NOW),
        pos_webhook_service=PostgresPosWebhookService(
            app_conn_factory, secret_resolver=lambda ref: secrets.get(ref), now=lambda: _NOW
        ),
        review_webhook_service=PostgresReviewWebhookService(
            app_conn_factory, secret_resolver=lambda ref: secrets.get(ref)
        ),
    )
    return TestClient(app), ConnectionSettings(adapter), pg_admin


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create(client: TestClient, token: str = "owner", **overrides: Any):
    body: dict[str, Any] = {
        "store_id": DB_STORE_A,
        "connector": "pos",
        "provider": "tossplace",
        "external_ref": "M-1001",
        "consent_acknowledged": True,
    }
    body.update(overrides)
    return client.post("/v1/manager/connections", json=body, headers=_auth(token))


def _rows(pg_admin, table: str = "pos_connections") -> list[dict[str, Any]]:
    return pg_admin.execute(f"SELECT * FROM {table} ORDER BY connected_at, id").fetchall()  # noqa: S608


def _audit(pg_admin) -> list[dict[str, Any]]:
    return pg_admin.execute(
        "SELECT actor_id::text AS actor_id, action, target, diff_ref FROM audit_log "
        "WHERE action LIKE 'connection.%' ORDER BY ts, id"
    ).fetchall()


def _make_signed_row(pg_admin, *, status: str, connection_id: str) -> None:
    """수신 시험용: 자격 참조와 v2 계약이 있는 연결을 시드한다(운영자가 하는 일)."""
    pg_admin.execute(
        "INSERT INTO pos_connections(id,tenant_id,store_id,provider,merchant_ref,credential_ref,"
        "webhook_secret_ref,consent_version,status,contract_version,contract_migration_state) "
        "VALUES (%s,%s,%s,'tossplace','M-1001',%s,%s,'consent-v1',%s,'v2','active')",
        (connection_id, DB_TENANT_A, DB_STORE_A, _ACCESS_REF, _WEBHOOK_REF, status),
    )


def _post_pos_webhook(client: TestClient, connection_id: str, event_id: str = "evt-1"):
    parsed = json.loads(_RAW, parse_float=Decimal)
    canonical = canonical_pos_webhook_bytes(
        contract_version=POS_WEBHOOK_CONTRACT_VERSION,
        tenant_id=DB_TENANT_A,
        connection_id=connection_id,
        store_id=DB_STORE_A,
        provider="tossplace",
        event_id=event_id,
        occurred_at="2026-07-13T12:00:00Z",
        source_row_ids=("row-1",),
        payload=parsed,
    )
    return client.post(
        f"/v1/pos/webhooks/{DB_TENANT_A}/{connection_id}",
        content=_RAW,
        headers={
            "Content-Type": "application/json",
            "X-POS-Envelope-Version": POS_WEBHOOK_CONTRACT_VERSION,
            "X-POS-Event-Id": event_id,
            "X-POS-Occurred-At": "2026-07-13T12:00:00Z",
            "X-POS-Signature": sign_pos_webhook_envelope(_WEBHOOK_SECRET, canonical),
        },
    )


def _post_review_webhook(client: TestClient, connection_id: str, event_id: str = "evt-1"):
    body = json.dumps({"reviews": [{"id": "r-1", "rating": 5, "text": "좋아요"}]}).encode()
    digest = hmac.new(_REVIEW_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        f"/v1/growth/reviews/webhooks/{DB_TENANT_A}/{connection_id}",
        content=body,
        headers={
            "X-Review-Event-Id": event_id,
            "X-Review-Occurred-At": datetime.now(UTC).isoformat(),
            "X-Review-Signature": digest,
            "Content-Type": "application/json",
        },
    )


# ─────────────────────────────────────────────────────────────────────────────
# 추가: 연결 대기 행, 자격 증명 없음
# ─────────────────────────────────────────────────────────────────────────────
def test_owner_adds_a_pending_pos_connection_without_any_credential(world) -> None:
    client, _, pg_admin = world

    response = _create(client)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["outcome"] == "created"
    assert body["connector"] == "pos"
    assert body["provider"] == "tossplace"
    assert body["store_id"] == DB_STORE_A
    assert body["status"] == "pending"
    assert body["next_action"] == "wait_for_provider"
    assert body["revoked_at"] is None
    assert "M-1001" not in response.text, "외부 번호 원문은 응답에 되돌려 주지 않는다"
    (row,) = _rows(pg_admin)
    assert str(row["id"]) == body["connection_id"]
    assert row["status"] == "pending"
    assert row["credential_ref"] is None
    assert row["webhook_secret_ref"] is None
    assert row["merchant_ref"] == "M-1001"
    assert row["consent_version"] == CONNECTION_CONSENT_VERSION
    assert row["contract_version"] == "v1"
    assert row["contract_migration_state"] == "legacy"


def test_owner_adds_a_pending_review_connection_with_recorded_consent(world) -> None:
    client, _, pg_admin = world

    response = _create(
        client, connector="review", provider="google", external_ref="accounts/1/locations/2"
    )

    assert response.status_code == 201, response.text
    assert response.json()["connector"] == "review"
    (row,) = _rows(pg_admin, "review_connections")
    assert row["status"] == "pending"
    assert row["platform"] == "google"
    assert row["webhook_secret_ref"] is None
    assert row["consent_granted"] is True
    assert row["account_ref"] == "accounts/1/locations/2"


def test_an_external_ref_is_optional(world) -> None:
    client, _, pg_admin = world

    response = _create(client, external_ref=None)

    assert response.status_code == 201, response.text
    assert _rows(pg_admin)[0]["merchant_ref"] is None


def test_the_request_has_no_place_for_a_secret(world) -> None:
    """키, 토큰, 비밀번호는 필드로도, 본문 다른 곳으로도 받지 않는다."""
    client, _, pg_admin = world

    for extra in (
        {"credential": "sk-live-1234"},
        {"apiKey": "sk-live-1234"},
        {"accessToken": "t0k3n"},
        {"secret": "s3cret"},
        {"credential_ref": "cred://pos/x"},
        {"webhook_secret_ref": "cred://pos/y"},
    ):
        response = _create(client, **extra)
        assert response.status_code == 422, (extra, response.text)

    assert _rows(pg_admin) == []
    assert _audit(pg_admin) == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"provider": "google"},
        {"connector": "review", "provider": "tossplace"},
        {"connector": "sms"},
        {"external_ref": "cred://pos/secret"},
        {"external_ref": "two words"},
        {"external_ref": "x" * 121},
        {"consent_acknowledged": False},
        {"store_id": "not-a-uuid"},
    ],
)
def test_a_bad_request_writes_nothing(world, overrides) -> None:
    client, _, pg_admin = world

    response = _create(client, **overrides)

    assert response.status_code == 422, response.text
    assert _rows(pg_admin) == []
    assert _rows(pg_admin, "review_connections") == []
    assert _audit(pg_admin) == []


def test_a_missing_consent_field_is_refused(world) -> None:
    client, _, pg_admin = world
    body = {"store_id": DB_STORE_A, "connector": "pos", "provider": "tossplace"}

    response = client.post("/v1/manager/connections", json=body, headers=_auth("owner"))

    assert response.status_code == 422
    assert _rows(pg_admin) == []


# ─────────────────────────────────────────────────────────────────────────────
# 권한과 경계
# ─────────────────────────────────────────────────────────────────────────────
def test_head_office_can_add_for_any_store_of_the_tenant(world) -> None:
    client, _, pg_admin = world

    response = _create(client, "hq", store_id=_STORE_A2)

    assert response.status_code == 201, response.text
    assert str(_rows(pg_admin)[0]["store_id"]) == _STORE_A2


@pytest.mark.parametrize("token", ["manager", "staff", "auditor"])
def test_other_roles_cannot_add_edit_or_revoke(world, token) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]

    assert _create(client, token, provider="codef").status_code == 403
    edit = client.patch(
        f"/v1/manager/connections/pos/{created}",
        json={"external_ref": "M-2"},
        headers=_auth(token),
    )
    assert edit.status_code == 403
    revoke = client.post(
        f"/v1/manager/connections/pos/{created}/revoke",
        json={"confirmed": True},
        headers=_auth(token),
    )
    assert revoke.status_code == 403

    (row,) = _rows(pg_admin)
    assert row["status"] == "pending"
    assert row["merchant_ref"] == "M-1001"
    assert len(_audit(pg_admin)) == 1


def test_a_request_without_login_is_refused(world) -> None:
    client, _, pg_admin = world

    response = client.post(
        "/v1/manager/connections",
        json={
            "store_id": DB_STORE_A,
            "connector": "pos",
            "provider": "tossplace",
            "consent_acknowledged": True,
        },
    )

    assert response.status_code in {401, 403}
    assert _rows(pg_admin) == []


def test_a_store_of_another_tenant_is_refused_and_nothing_is_written(world) -> None:
    client, _, pg_admin = world

    response = _create(client, store_id=DB_STORE_B)

    assert response.status_code == 403
    assert _rows(pg_admin) == []
    assert _audit(pg_admin) == []


def test_another_tenant_cannot_see_edit_or_revoke_a_connection(world) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]

    edit = client.patch(
        f"/v1/manager/connections/pos/{created}",
        json={"external_ref": "HIJACK"},
        headers=_auth("owner-b"),
    )
    revoke = client.post(
        f"/v1/manager/connections/pos/{created}/revoke",
        json={"confirmed": True},
        headers=_auth("owner-b"),
    )

    assert edit.status_code == 404
    assert revoke.status_code == 404
    (row,) = _rows(pg_admin)
    assert row["status"] == "pending"
    assert row["merchant_ref"] == "M-1001"
    assert len(_audit(pg_admin)) == 1


def test_an_unknown_connection_id_is_404_not_a_server_error(world) -> None:
    client, _, _ = world

    response = client.post(
        f"/v1/manager/connections/pos/{uuid4()}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    assert response.status_code == 404


def test_a_connection_is_addressed_by_its_own_kind(world) -> None:
    """리뷰 연결 id 를 pos 경로로 부르면 찾지 못한다. 두 표의 id 공간을 섞지 않는다."""
    client, _, pg_admin = world
    review_id = _create(client, connector="review", provider="naver").json()["connection_id"]

    response = client.post(
        f"/v1/manager/connections/pos/{review_id}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    assert response.status_code == 404
    assert _rows(pg_admin, "review_connections")[0]["status"] == "pending"


# ─────────────────────────────────────────────────────────────────────────────
# 중복 정책
# ─────────────────────────────────────────────────────────────────────────────
def test_the_same_store_and_provider_is_one_connection(world) -> None:
    client, _, pg_admin = world
    assert _create(client).status_code == 201

    again = _create(client)

    assert again.status_code == 409
    assert again.json()["detail"] == "connection_already_exists"
    assert len(_rows(pg_admin)) == 1
    assert len(_audit(pg_admin)) == 1


def test_another_provider_or_another_store_is_allowed(world) -> None:
    client, _, pg_admin = world

    assert _create(client).status_code == 201
    assert _create(client, provider="codef", external_ref="M-2").status_code == 201
    assert _create(client, store_id=_STORE_A2, external_ref="M-3").status_code == 201
    assert _create(client, connector="review", provider="google").status_code == 201

    assert len(_rows(pg_admin)) == 3
    assert len(_rows(pg_admin, "review_connections")) == 1


def test_the_same_external_ref_cannot_be_active_in_two_stores_of_one_tenant(world) -> None:
    client, _, pg_admin = world
    assert _create(client, external_ref="M-77").status_code == 201

    clash = _create(client, store_id=_STORE_A2, external_ref="M-77")

    assert clash.status_code == 409
    assert clash.json()["detail"] == "external_ref_in_use"
    assert len(_rows(pg_admin)) == 1


def test_a_revoked_connection_frees_its_external_ref(world) -> None:
    client, _, _ = world
    first = _create(client, external_ref="M-77").json()["connection_id"]
    client.post(
        f"/v1/manager/connections/pos/{first}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    assert _create(client, store_id=_STORE_A2, external_ref="M-77").status_code == 201


def test_the_same_ref_in_another_tenant_is_not_a_clash_and_not_an_oracle(world) -> None:
    client, _, pg_admin = world
    assert _create(client, external_ref="M-77").status_code == 201

    other = _create(client, "owner-b", store_id=DB_STORE_B, external_ref="M-77")

    assert other.status_code == 201, other.text
    assert len(_rows(pg_admin)) == 2


# ─────────────────────────────────────────────────────────────────────────────
# 수정
# ─────────────────────────────────────────────────────────────────────────────
def test_editing_the_external_ref_keeps_a_pending_connection_pending(world) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]

    response = client.patch(
        f"/v1/manager/connections/pos/{created}",
        json={"external_ref": "M-2002"},
        headers=_auth("owner"),
    )

    assert response.status_code == 200, response.text
    assert response.json()["outcome"] == "updated"
    assert response.json()["status"] == "pending"
    assert _rows(pg_admin)[0]["merchant_ref"] == "M-2002"
    assert [row["action"] for row in _audit(pg_admin)] == [
        "connection.created",
        "connection.updated",
    ]


def test_an_unchanged_edit_is_a_no_op_without_an_audit_row(world) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]

    response = client.patch(
        f"/v1/manager/connections/pos/{created}",
        json={"external_ref": " M-1001 "},
        headers=_auth("owner"),
    )

    assert response.status_code == 200
    assert response.json()["outcome"] == "unchanged"
    assert len(_audit(pg_admin)) == 1


def test_clearing_the_external_ref_is_allowed(world) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]

    response = client.patch(
        f"/v1/manager/connections/pos/{created}",
        json={"external_ref": None},
        headers=_auth("owner"),
    )

    assert response.status_code == 200
    assert _rows(pg_admin)[0]["merchant_ref"] is None


def test_the_edit_body_accepts_only_the_external_ref(world) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]

    for body in (
        {},
        {"external_ref": "M-2", "status": "active"},
        {"external_ref": "M-2", "credential_ref": "cred://x"},
        {"status": "active"},
    ):
        response = client.patch(
            f"/v1/manager/connections/pos/{created}", json=body, headers=_auth("owner")
        )
        assert response.status_code == 422, (body, response.text)

    row = _rows(pg_admin)[0]
    assert row["status"] == "pending"
    assert row["merchant_ref"] == "M-1001"


def test_editing_a_verified_connection_stops_reception_until_it_is_verified_again(
    world,
) -> None:
    client, _, pg_admin = world
    connection_id = str(uuid4())
    _make_signed_row(pg_admin, status="active", connection_id=connection_id)
    assert _post_pos_webhook(client, connection_id, "before").status_code == 202

    edit = client.patch(
        f"/v1/manager/connections/pos/{connection_id}",
        json={"external_ref": "M-9999"},
        headers=_auth("owner"),
    )

    assert edit.status_code == 200
    assert edit.json()["status"] == "pending"
    after = _post_pos_webhook(client, connection_id, "after")
    assert after.status_code == 403
    events = pg_admin.execute("SELECT provider_event_id FROM pos_webhook_events").fetchall()
    assert [row["provider_event_id"] for row in events] == ["before"]


def test_a_revoked_connection_cannot_be_edited(world) -> None:
    client, _, _ = world
    created = _create(client).json()["connection_id"]
    client.post(
        f"/v1/manager/connections/pos/{created}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    response = client.patch(
        f"/v1/manager/connections/pos/{created}",
        json={"external_ref": "M-5"},
        headers=_auth("owner"),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "connection_state_conflict"


# ─────────────────────────────────────────────────────────────────────────────
# 해제: 수신 중지, 이력 보존, 감사
# ─────────────────────────────────────────────────────────────────────────────
def test_revoking_needs_an_explicit_confirmation(world) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]

    for body in ({}, {"confirmed": False}, {"confirmed": "yes"}):
        response = client.post(
            f"/v1/manager/connections/pos/{created}/revoke", json=body, headers=_auth("owner")
        )
        assert response.status_code == 422, (body, response.text)

    assert _rows(pg_admin)[0]["status"] == "pending"


def test_revoking_stops_pos_reception_and_keeps_history(world) -> None:
    client, _, pg_admin = world
    connection_id = str(uuid4())
    _make_signed_row(pg_admin, status="active", connection_id=connection_id)
    assert _post_pos_webhook(client, connection_id, "before").status_code == 202
    sales_before = pg_admin.execute("SELECT count(*) AS n FROM sales WHERE source='tossplace'")
    sales_before = sales_before.fetchone()["n"]

    revoke = client.post(
        f"/v1/manager/connections/pos/{connection_id}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    assert revoke.status_code == 200, revoke.text
    assert revoke.json()["status"] == "revoked"
    assert revoke.json()["next_action"] == "reconnect"
    assert revoke.json()["revoked_at"] is not None
    # 서명이 맞아도 새 이벤트는 받지 않는다. 새 이벤트 행과 판매 행이 늘지 않는다.
    rejected = _post_pos_webhook(client, connection_id, "after")
    assert rejected.status_code == 403
    events = pg_admin.execute("SELECT provider_event_id FROM pos_webhook_events").fetchall()
    assert [row["provider_event_id"] for row in events] == ["before"]
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM sales WHERE source='tossplace'").fetchone()["n"]
        == sales_before
    )
    # 이력은 남는다: 연결 행, 수신 이력, 감사 기록.
    (row,) = _rows(pg_admin)
    assert row["status"] == "revoked"
    assert row["revoked_at"] is not None
    assert [entry["action"] for entry in _audit(pg_admin)] == ["connection.revoked"]
    assert _audit(pg_admin)[0]["actor_id"] == _OWNER


def test_revoking_a_legacy_contract_connection_is_also_rejected_as_forbidden(world) -> None:
    """계약이 v2 active 가 아닌 행도 상태 검사가 먼저 나가서, 해제 뒤 응답이 403 으로 같다."""
    client, _, pg_admin = world
    connection_id = str(uuid4())
    _make_signed_row(pg_admin, status="revoked", connection_id=connection_id)
    pg_admin.execute(
        "UPDATE pos_connections SET contract_version='v1', contract_migration_state='legacy' "
        "WHERE id=%s",
        (connection_id,),
    )

    assert _post_pos_webhook(client, connection_id).status_code == 403
    assert pg_admin.execute("SELECT count(*) AS n FROM pos_webhook_events").fetchone()["n"] == 0


def test_a_pending_connection_does_not_receive_even_if_secrets_exist(world) -> None:
    client, _, pg_admin = world
    connection_id = str(uuid4())
    _make_signed_row(pg_admin, status="pending", connection_id=connection_id)

    assert _post_pos_webhook(client, connection_id).status_code == 403
    assert pg_admin.execute("SELECT count(*) AS n FROM pos_webhook_events").fetchone()["n"] == 0


def test_revoking_stops_review_reception(world) -> None:
    client, _, pg_admin = world
    connection_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO review_connections(id,tenant_id,store_id,platform,webhook_secret_ref,"
        "consent_granted,status) VALUES (%s,%s,%s,'naver',%s,true,'active')",
        (connection_id, DB_TENANT_A, DB_STORE_A, _REVIEW_REF),
    )
    assert _post_review_webhook(client, connection_id, "before").status_code == 202

    revoke = client.post(
        f"/v1/manager/connections/review/{connection_id}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    assert revoke.status_code == 200, revoke.text
    assert _post_review_webhook(client, connection_id, "after").status_code == 404
    events = pg_admin.execute("SELECT event_id FROM review_webhook_events").fetchall()
    assert [row["event_id"] for row in events] == ["before"]
    assert _rows(pg_admin, "review_connections")[0]["status"] == "revoked"


def test_revoking_twice_is_idempotent(world) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]
    url = f"/v1/manager/connections/pos/{created}/revoke"

    first = client.post(url, json={"confirmed": True}, headers=_auth("owner"))
    second = client.post(url, json={"confirmed": True}, headers=_auth("owner"))

    assert first.status_code == 200
    assert first.json()["outcome"] == "revoked"
    assert second.status_code == 200
    assert second.json()["outcome"] == "unchanged"
    assert [row["action"] for row in _audit(pg_admin)] == [
        "connection.created",
        "connection.revoked",
    ]


def test_revoking_a_connection_does_not_touch_its_neighbours(world) -> None:
    client, _, pg_admin = world
    target = _create(client).json()["connection_id"]
    other_provider = _create(client, provider="codef", external_ref="M-2").json()["connection_id"]
    other_store = _create(client, store_id=_STORE_A2, external_ref="M-3").json()["connection_id"]

    client.post(
        f"/v1/manager/connections/pos/{target}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    statuses = {str(row["id"]): row["status"] for row in _rows(pg_admin)}
    assert statuses == {target: "revoked", other_provider: "pending", other_store: "pending"}


def test_the_audit_row_never_carries_a_reference_value(world) -> None:
    client, _, pg_admin = world
    created = _create(client, external_ref="M-SENSITIVE-1").json()["connection_id"]
    client.patch(
        f"/v1/manager/connections/pos/{created}",
        json={"external_ref": "M-SENSITIVE-2"},
        headers=_auth("owner"),
    )
    client.post(
        f"/v1/manager/connections/pos/{created}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    entries = _audit(pg_admin)

    assert [entry["action"] for entry in entries] == [
        "connection.created",
        "connection.updated",
        "connection.revoked",
    ]
    assert all(entry["target"] == f"pos:{created}" for entry in entries)
    assert all(entry["actor_id"] == _OWNER for entry in entries)
    blob = json.dumps([entry["diff_ref"] for entry in entries])
    assert "M-SENSITIVE" not in blob
    assert "cred://" not in blob
    diff = json.loads(entries[2]["diff_ref"])
    assert diff["from"] == "pending"
    assert diff["to"] == "revoked"
    assert diff["store_id"] == DB_STORE_A
    assert diff["provider"] == "tossplace"


# ─────────────────────────────────────────────────────────────────────────────
# 재연결
# ─────────────────────────────────────────────────────────────────────────────
def test_adding_after_revoking_reuses_the_row_as_pending(world) -> None:
    client, _, pg_admin = world
    first = _create(client).json()["connection_id"]
    client.post(
        f"/v1/manager/connections/pos/{first}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    again = _create(client, external_ref="M-3003")

    assert again.status_code == 201, again.text
    assert again.json()["outcome"] == "reconnected"
    assert again.json()["connection_id"] == first
    assert again.json()["status"] == "pending"
    assert again.json()["revoked_at"] is None
    (row,) = _rows(pg_admin)
    assert row["merchant_ref"] == "M-3003"
    assert row["revoked_at"] is None
    assert [entry["action"] for entry in _audit(pg_admin)] == [
        "connection.created",
        "connection.revoked",
        "connection.reconnected",
    ]


def test_a_reconnected_row_with_old_references_still_does_not_receive(world) -> None:
    client, _, pg_admin = world
    connection_id = str(uuid4())
    _make_signed_row(pg_admin, status="active", connection_id=connection_id)
    client.post(
        f"/v1/manager/connections/pos/{connection_id}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    reconnect = _create(client)

    assert reconnect.status_code == 201, reconnect.text
    assert reconnect.json()["connection_id"] == connection_id
    assert _post_pos_webhook(client, connection_id, "after").status_code == 403


# ─────────────────────────────────────────────────────────────────────────────
# DB 제약: 우회 쓰기도 같은 규칙을 만난다
# ─────────────────────────────────────────────────────────────────────────────
def test_the_database_refuses_an_active_connection_without_references(world) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]

    with pytest.raises(psycopg.errors.CheckViolation):
        pg_admin.execute("UPDATE pos_connections SET status='active' WHERE id=%s", (created,))
    review = _create(client, connector="review", provider="naver").json()["connection_id"]
    with pytest.raises(psycopg.errors.CheckViolation):
        pg_admin.execute("UPDATE review_connections SET status='active' WHERE id=%s", (review,))


def test_the_database_refuses_a_status_outside_the_vocabulary(world) -> None:
    client, _, pg_admin = world
    created = _create(client).json()["connection_id"]

    for status in ("inactive", "enabled", ""):
        with pytest.raises(psycopg.errors.CheckViolation):
            pg_admin.execute("UPDATE pos_connections SET status=%s WHERE id=%s", (status, created))


# ─────────────────────────────────────────────────────────────────────────────
# 확인 결과 기록: 사람이 아니라 서버 쪽 호출자만
# ─────────────────────────────────────────────────────────────────────────────
def test_verification_needs_references_and_moves_the_state(world) -> None:
    client, use_case, pg_admin = world
    created = _create(client).json()["connection_id"]

    with pytest.raises(InvalidValue):
        use_case.record_verification(
            DB_TENANT_A, connector="pos", connection_id=created, outcome="verified", reason=None
        )
    assert _rows(pg_admin)[0]["status"] == "pending"

    pg_admin.execute(
        "UPDATE pos_connections SET credential_ref=%s, webhook_secret_ref=%s WHERE id=%s",
        (_ACCESS_REF, _WEBHOOK_REF, created),
    )
    verified = use_case.record_verification(
        DB_TENANT_A, connector="pos", connection_id=created, outcome="verified", reason=None
    )
    assert verified.record.status == "active"
    assert verified.record.next_action == "none"

    failed = use_case.record_verification(
        DB_TENANT_A,
        connector="pos",
        connection_id=created,
        outcome="failed",
        reason="credential_rejected",
    )
    assert failed.record.status == "error"
    assert failed.record.status_reason == "credential_rejected"
    assert failed.record.next_action == "fix_or_use_alternative"
    entries = _audit(pg_admin)
    assert [entry["action"] for entry in entries] == [
        "connection.created",
        "connection.verified",
        "connection.failed",
    ]
    assert entries[1]["actor_id"] is None


def test_a_revoked_connection_cannot_be_verified(world) -> None:
    client, use_case, pg_admin = world
    created = _create(client).json()["connection_id"]
    client.post(
        f"/v1/manager/connections/pos/{created}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )
    pg_admin.execute(
        "UPDATE pos_connections SET credential_ref=%s, webhook_secret_ref=%s WHERE id=%s",
        (_ACCESS_REF, _WEBHOOK_REF, created),
    )

    with pytest.raises(IllegalTransition):
        use_case.record_verification(
            DB_TENANT_A, connector="pos", connection_id=created, outcome="verified", reason=None
        )
    assert _rows(pg_admin)[0]["status"] == "revoked"


# ─────────────────────────────────────────────────────────────────────────────
# 읽기: 목록에 두 종류와 새 상태가 나온다
# ─────────────────────────────────────────────────────────────────────────────
def test_the_list_shows_both_kinds_statuses_and_next_actions_without_values(world) -> None:
    client, _, _ = world
    pos = _create(client, external_ref="M-LIST-1").json()["connection_id"]
    review = _create(client, connector="review", provider="google", external_ref="loc-LIST").json()[
        "connection_id"
    ]
    revoked = _create(client, provider="codef", external_ref="M-LIST-2").json()["connection_id"]
    client.post(
        f"/v1/manager/connections/pos/{revoked}/revoke",
        json={"confirmed": True},
        headers=_auth("owner"),
    )

    response = client.get("/v1/manager/connections", headers=_auth("manager"))

    assert response.status_code == 200, response.text
    items = {item["connection_id"]: item for item in response.json()["items"]}
    assert set(items) == {pos, review, revoked}
    assert items[pos]["connector"] == "pos"
    assert items[pos]["status"] == "pending"
    assert items[pos]["next_action"] == "wait_for_provider"
    assert items[pos]["external_ref_set"] is True
    assert items[review]["connector"] == "review"
    assert items[review]["provider"] == "google"
    assert items[review]["received_event_count"] == 0
    assert items[revoked]["status"] == "revoked"
    assert items[revoked]["next_action"] == "reconnect"
    assert items[revoked]["revoked_at"] is not None
    assert "M-LIST" not in response.text and "loc-LIST" not in response.text
    assert "cred://" not in response.text


def test_a_review_connection_reports_its_received_events(world) -> None:
    client, _, pg_admin = world
    connection_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO review_connections(id,tenant_id,store_id,platform,webhook_secret_ref,"
        "consent_granted,status,account_ref) VALUES (%s,%s,%s,'naver',%s,true,'active','acct')",
        (connection_id, DB_TENANT_A, DB_STORE_A, _REVIEW_REF),
    )
    assert _post_review_webhook(client, connection_id).status_code == 202

    response = client.get("/v1/manager/connections", headers=_auth("owner"))

    (item,) = response.json()["items"]
    assert item["connector"] == "review"
    assert item["received_event_count"] == 1
    assert item["last_received_at"] is not None
    assert item["data_evidence"] == "webhook_event_ledger"


def test_staff_cannot_read_the_list(world) -> None:
    client, _, _ = world

    assert client.get("/v1/manager/connections", headers=_auth("staff")).status_code == 403
