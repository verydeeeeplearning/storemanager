"""P71-F056 B1: F07(재고·발주)와 F08(고객 문의) 직접 API의 서버 쪽 유료 자격 확인.

`PAID_FEATURES`(F05~F08, F10) 중 F05·F06만 서버 가드(`require_store_feature`)를 호출하고 있었다.
따라서 구독이 해지되었거나 결제가 끝나지 않은 테넌트도 F07·F08 API를 직접 호출하면 새 작업이
저장되었다. 이 시험은 실제 PG와 실제 라우터로 다음을 고정한다.

- 자격이 있는 테넌트는 같은 호출이 계속 성공한다(대조). 거부 시험만 있으면 모든 호출이
  이미 실패하는 환경에서도 통과하므로 같은 시험 안에서 성공 호출을 먼저 확인한다.
- 자격이 없는 상태(구독 없음, 결제 대기, 거절, 연체, 해지)에서는 새 작업과 멱등 재생이
  모두 403이고, 어떤 행도 늘어나지 않는다.
- 이미 저장된 기록의 목록·상세 조회는 해지 뒤에도 읽힌다(F06의 '보관 기록은 읽힌다' 규칙).
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.onboarding import BillingState
from src.infrastructure.api.customer_cases import PostgresCustomerCaseService
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_OWNER = "paid-gate-owner"
_STAFF = "paid-gate-staff"

# 구독 행이 없는 경우(None)와 활성이 아닌 모든 상태.
_UNPAID_STATES = [None, *[state.value for state in BillingState if state != BillingState.ACTIVE]]
_UNPAID_IDS = ["no_subscription" if state is None else state for state in _UNPAID_STATES]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _set_billing(pg_admin: Any, state: str | None) -> None:
    pg_admin.execute("DELETE FROM billing_subscriptions WHERE tenant_id=%s", (DB_TENANT_A,))
    if state is not None:
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,%s)",
            (str(uuid4()), DB_TENANT_A, state),
        )


def _count(pg_admin: Any, tables: tuple[str, ...]) -> dict[str, int]:
    return {
        table: pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]  # noqa: S608
        for table in tables
    }


@pytest.fixture
def seeded(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'Paid gate')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES (%s,%s,'A1','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A),
    )
    for actor, role in ((_OWNER, "owner"), (_STAFF, "staff")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    _set_billing(pg_admin, BillingState.ACTIVE.value)
    return pg_admin


@pytest.fixture
def client(seeded, app_conn_factory) -> TestClient:
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            internal_operations_service=PostgresInternalOperationsService(app_conn_factory),
            customer_case_service=PostgresCustomerCaseService(app_conn_factory),
        )
    )


# ---------------------------------------------------------------------------
# F07 재고·발주
# ---------------------------------------------------------------------------

_F07_TABLES = (
    "inventory_policies",
    "inventory_snapshots",
    "orders",
    "order_proposal_versions",
    "order_proposal_exports",
    "manual_order_attestations",
    "order_arrival_events",
)


def _policy_body(key: str, expected_version: int) -> dict[str, Any]:
    return {
        "storeId": DB_STORE_A,
        "expectedVersion": expected_version,
        "unit": "kg",
        "targetCoverDays": 3,
        "safetyStockUnits": 1,
        "leadTimeDays": 2,
        "packSize": 4,
        "minOrderQty": 6,
        "supplierId": "supplier-a",
        "freshnessMaxHours": 24,
        "idempotencyKey": key,
    }


def _snapshot_body(key: str) -> dict[str, Any]:
    return {
        "storeId": DB_STORE_A,
        "observedAt": "2026-07-14T09:00:00+09:00",
        "sourceMode": "USER_INPUT",
        "sourceWatermark": f"manual:{key}",
        "idempotencyKey": key,
        "lines": [
            {
                "sku": "beans",
                "quantity": 4,
                "unit": "kg",
                "dailyUsageUnits": 2,
                "unitCostKrw": 1000,
                "confidence": 0.9,
            }
        ],
    }


def _recommendation_body(key: str) -> dict[str, Any]:
    return {
        "storeId": DB_STORE_A,
        "sku": "beans",
        "name": "원두",
        "onHandUnits": 4,
        "dailyUsageUnits": 2,
        "unitCostKrw": 1000,
        "leadTimeDays": 2,
        "targetCoverDays": 3,
        "asOf": "2026-07-14",
        "idempotencyKey": key,
    }


def _version_body(key: str, expected_version: int) -> dict[str, Any]:
    return {
        "expectedVersion": expected_version,
        "idempotencyKey": key,
        "itemLines": [{"sku": "beans", "unit": "kg", "quantity": 12, "unitCostKrw": 1000}],
    }


def _export_body(key: str) -> dict[str, Any]:
    return {"proposalVersion": 1, "format": "csv", "idempotencyKey": key}


def _attestation_body(key: str) -> dict[str, Any]:
    return {
        "proposalVersion": 1,
        "orderedAt": "2026-07-14T10:00:00+09:00",
        "reference": "phone-order-42",
        "expectedArrival": "2026-07-16T12:00:00+09:00",
        "editedLines": [],
        "idempotencyKey": key,
    }


def _arrival_body(key: str) -> dict[str, Any]:
    return {
        "proposalVersion": 1,
        "arrivedAt": "2026-07-16T11:00:00+09:00",
        "eventType": "partial",
        "evidenceRef": f"manual:delivery-note:{key}",
        "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": 4}],
        "idempotencyKey": key,
    }


def _paid_f07_loop(client: TestClient) -> str:
    """자격이 있는 상태에서 F07 쓰기 경로가 성공함을 확인하고 발주안 ID를 돌려준다(대조)."""
    owner = _auth("owner")
    assert (
        client.put(
            "/v1/inventory/policies/beans", headers=owner, json=_policy_body("paid:policy:1", 0)
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/v1/inventory/snapshots", headers=owner, json=_snapshot_body("paid:snapshot:1")
        ).status_code
        == 201
    )
    assert (
        client.get(
            "/v1/inventory/status", headers=owner, params={"store_id": DB_STORE_A}
        ).status_code
        == 200
    )
    created = client.post(
        "/v1/ops/order-recommendations", headers=owner, json=_recommendation_body("paid:proposal")
    )
    assert created.status_code == 201, created.text
    proposal_id = created.json()["item"]["proposal_id"]
    base = f"/v1/order-proposals/{proposal_id}"
    assert (
        client.post(f"{base}/export", headers=owner, json=_export_body("paid:export:1")).status_code
        == 201
    )
    assert (
        client.post(
            f"{base}/manual-order-attestations",
            headers=owner,
            json=_attestation_body("paid:attestation:1"),
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"{base}/arrival-events", headers=owner, json=_arrival_body("paid:arrival:1")
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"{base}/versions", headers=owner, json=_version_body("paid:version:2", 1)
        ).status_code
        == 201
    )
    return proposal_id


def _f07_attempts(client: TestClient, proposal_id: str) -> list[tuple[str, Any]]:
    """해지 뒤에 보내는 쓰기 호출. 새 멱등 키와 이미 성공한 키의 재생을 모두 포함한다."""
    owner = _auth("owner")
    base = f"/v1/order-proposals/{proposal_id}"
    return [
        (
            "policy_new",
            lambda: client.put(
                "/v1/inventory/policies/beans",
                headers=owner,
                json=_policy_body("gate:policy:2", 1),
            ),
        ),
        (
            "snapshot_new",
            lambda: client.post(
                "/v1/inventory/snapshots", headers=owner, json=_snapshot_body("gate:snapshot:2")
            ),
        ),
        (
            "snapshot_replay",
            lambda: client.post(
                "/v1/inventory/snapshots", headers=owner, json=_snapshot_body("paid:snapshot:1")
            ),
        ),
        (
            "status_computed_read",
            lambda: client.get(
                "/v1/inventory/status", headers=owner, params={"store_id": DB_STORE_A}
            ),
        ),
        (
            "recommendation_new",
            lambda: client.post(
                "/v1/ops/order-recommendations",
                headers=owner,
                json=_recommendation_body("gate:proposal:2"),
            ),
        ),
        (
            "recommendation_replay",
            lambda: client.post(
                "/v1/ops/order-recommendations",
                headers=owner,
                json=_recommendation_body("paid:proposal"),
            ),
        ),
        (
            "version_new",
            lambda: client.post(
                f"{base}/versions", headers=owner, json=_version_body("gate:version:3", 2)
            ),
        ),
        (
            "export_new",
            lambda: client.post(
                f"{base}/export", headers=owner, json=_export_body("gate:export:2")
            ),
        ),
        (
            "export_replay",
            lambda: client.post(
                f"{base}/export", headers=owner, json=_export_body("paid:export:1")
            ),
        ),
        (
            "attestation_new",
            lambda: client.post(
                f"{base}/manual-order-attestations",
                headers=owner,
                json=_attestation_body("gate:attestation:2"),
            ),
        ),
        (
            "attestation_replay",
            lambda: client.post(
                f"{base}/manual-order-attestations",
                headers=owner,
                json=_attestation_body("paid:attestation:1"),
            ),
        ),
        (
            "arrival_new",
            lambda: client.post(
                f"{base}/arrival-events", headers=owner, json=_arrival_body("gate:arrival:2")
            ),
        ),
        (
            "arrival_replay",
            lambda: client.post(
                f"{base}/arrival-events", headers=owner, json=_arrival_body("paid:arrival:1")
            ),
        ),
    ]


@pytest.mark.parametrize("state", _UNPAID_STATES, ids=_UNPAID_IDS)
def test_f07_unpaid_tenant_cannot_use_direct_api_but_keeps_readable_records(
    client, seeded, state
) -> None:
    proposal_id = _paid_f07_loop(client)  # 대조: 같은 호출이 자격이 있으면 모두 성공한다.
    _set_billing(seeded, state)
    before = _count(seeded, _F07_TABLES)

    statuses = {name: call().status_code for name, call in _f07_attempts(client, proposal_id)}

    assert statuses == {name: 403 for name in statuses}, statuses
    assert _count(seeded, _F07_TABLES) == before
    # 보관된 기록은 해지 뒤에도 읽힌다.
    listed = client.get(
        "/v1/ops/order-recommendations",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
    )
    assert listed.status_code == 200
    detail = client.get(f"/v1/order-proposals/{proposal_id}", headers=_auth("owner"))
    assert detail.status_code == 200
    assert len(detail.json()["item"]["versions"]) == 2


def test_f07_access_returns_when_payment_is_active_again(client, seeded) -> None:
    proposal_id = _paid_f07_loop(client)
    _set_billing(seeded, BillingState.CANCELLED.value)
    assert (
        client.post(
            f"/v1/order-proposals/{proposal_id}/export",
            headers=_auth("owner"),
            json=_export_body("gate:export:cancelled"),
        ).status_code
        == 403
    )
    _set_billing(seeded, BillingState.ACTIVE.value)
    assert (
        client.post(
            f"/v1/order-proposals/{proposal_id}/export",
            headers=_auth("owner"),
            json=_export_body("gate:export:reactivated"),
        ).status_code
        == 201
    )


def test_f07_active_payment_does_not_open_a_draft_store(client, seeded) -> None:
    seeded.execute("UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE id=%s", (DB_STORE_A,))
    before = _count(seeded, _F07_TABLES)
    owner = _auth("owner")
    assert (
        client.post(
            "/v1/inventory/snapshots", headers=owner, json=_snapshot_body("draft:snapshot")
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/v1/ops/order-recommendations",
            headers=owner,
            json=_recommendation_body("draft:proposal"),
        ).status_code
        == 403
    )
    assert _count(seeded, _F07_TABLES) == before


# ---------------------------------------------------------------------------
# F08 고객 문의
# ---------------------------------------------------------------------------

_F08_TABLES = (
    "customer_cases",
    "customer_case_interactions",
    "customer_case_provider_receipts",
)


def _intake_payload(source: str = "review:google:review-42") -> dict[str, Any]:
    return {
        "storeId": DB_STORE_A,
        "caseType": "review_issue",
        "sourceRef": source,
        "channelRef": "google",
        "redactedBodyRef": "redacted:review-42:v1",
        "rawQuarantineRef": "quarantine:review-42",
        "occurredAt": "2026-07-14T09:00:00+09:00",
        "slaDueAt": "2026-07-15T09:00:00+09:00",
        "severity": "attention",
        "sensitivity": "normal",
        "externalMessageId": "google-review-42" if source.endswith("42") else f"msg-{source}",
    }


def _paid_f08_loop(client: TestClient) -> dict[str, Any]:
    """자격이 있는 상태에서 F08 쓰기 경로가 성공함을 확인한다(대조)."""
    owner = _auth("owner")
    params = {"storeId": DB_STORE_A}
    opened = client.post("/v1/customer-cases", headers=owner, json=_intake_payload())
    assert opened.status_code == 201, opened.text
    case_id = opened.json()["item"]["caseId"]
    base = f"/v1/customer-cases/{case_id}"
    requested = client.post(
        f"{base}/fact-requests",
        headers=owner,
        params=params,
        json={
            "expectedVersion": 1,
            "requestedFrom": "staff",
            "questionBundleRef": "redacted:fact-questions:review-42:v1",
            "purposeRef": "purpose:customer-response-grounding",
            "occurredAt": "2026-07-14T09:05:00+09:00",
        },
    )
    assert requested.status_code == 200, requested.text
    request_ref = requested.json()["item"]["factRequests"][0]["requestRef"]
    fact_body = {
        "expectedVersion": 3,
        "factRequestRef": request_ref,
        "redactedValueRef": "redacted:fact-value:review-42:v1",
        "redactedEvidenceRefs": ["redacted:staff-attestation:review-42:v1"],
        "idempotencyKey": "fact-response-review-42",
        "occurredAt": "2026-07-14T09:10:00+09:00",
    }
    answered = client.post(
        f"{base}/fact-responses", headers=_auth("staff"), params=params, json=fact_body
    )
    assert answered.status_code == 200, answered.text
    drafted = client.post(
        f"{base}/drafts",
        headers=owner,
        params=params,
        json={
            "expectedVersion": 4,
            "channel": "google",
            "brandVoiceVersion": "brand:v1",
            "bodyRef": "redacted-reply:42:v1",
            "bodySha256": "a" * 64,
            "modelOrRuleVersion": "gro01:reply:v1",
            "createdAt": "2026-07-14T10:00:00+09:00",
        },
    )
    assert drafted.status_code == 200, drafted.text
    return {
        "case_id": case_id,
        "fact_body": fact_body,
        "version": drafted.json()["item"]["version"],
    }


@pytest.mark.parametrize("state", _UNPAID_STATES, ids=_UNPAID_IDS)
def test_f08_unpaid_tenant_cannot_use_direct_api_but_keeps_readable_records(
    client, seeded, state
) -> None:
    loop = _paid_f08_loop(client)
    case_id, version = loop["case_id"], loop["version"]
    _set_billing(seeded, state)
    before = _count(seeded, _F08_TABLES)
    owner, staff = _auth("owner"), _auth("staff")
    params = {"storeId": DB_STORE_A}
    base = f"/v1/customer-cases/{case_id}"

    attempts = {
        "intake_new": client.post(
            "/v1/customer-cases", headers=owner, json=_intake_payload("review:google:other-7")
        ),
        "intake_replay": client.post("/v1/customer-cases", headers=owner, json=_intake_payload()),
        "fact_request": client.post(
            f"{base}/fact-requests",
            headers=owner,
            params=params,
            json={
                "expectedVersion": version,
                "requestedFrom": "staff",
                "questionBundleRef": "redacted:fact-questions:review-42:v2",
                "purposeRef": "purpose:customer-response-grounding",
                "occurredAt": "2026-07-14T11:05:00+09:00",
            },
        ),
        "fact_response_replay_staff": client.post(
            f"{base}/fact-responses", headers=staff, params=params, json=loop["fact_body"]
        ),
        "draft": client.post(
            f"{base}/drafts",
            headers=owner,
            params=params,
            json={
                "expectedVersion": version,
                "channel": "google",
                "brandVoiceVersion": "brand:v1",
                "bodyRef": "redacted-reply:42:v2",
                "bodySha256": "b" * 64,
                "modelOrRuleVersion": "gro01:reply:v1",
                "createdAt": "2026-07-14T11:10:00+09:00",
            },
        ),
        "manual_attestation": client.post(
            f"{base}/manual-publish-attestations",
            headers=owner,
            params=params,
            json={
                "expectedVersion": version,
                "channel": "google",
                "publishedAt": "2026-07-14T11:00:00+09:00",
                "externalReference": "google-ui:manual:42",
                "draftVersion": 1,
                "action": "response",
            },
        ),
        "customer_response": client.post(
            f"{base}/customer-response",
            headers=owner,
            params=params,
            json={
                "expectedVersion": version,
                "channel": "google",
                "redactedBodyRef": "redacted:review-42:followup",
                "sourceRef": "review:google:review-42:followup",
                "occurredAt": "2026-07-14T13:00:00+09:00",
                "externalMessageId": "google-review-42-followup",
            },
        ),
        "resolve": client.post(
            f"{base}/resolve",
            headers=owner,
            params=params,
            json={
                "expectedVersion": version,
                "code": "no_response",
                "humanAttestationRef": "owner:resolution:42",
                "occurredAt": "2026-07-14T12:00:00+09:00",
            },
        ),
    }

    assert {name: r.status_code for name, r in attempts.items()} == {
        name: 403 for name in attempts
    }, {name: (r.status_code, r.text) for name, r in attempts.items()}
    assert _count(seeded, _F08_TABLES) == before
    # 보관된 기록은 해지 뒤에도 읽힌다.
    listed = client.get("/v1/customer-cases", headers=owner, params=params)
    assert listed.status_code == 200
    assert [item["caseId"] for item in listed.json()["items"]] == [case_id]
    detail = client.get(base, headers=owner, params=params)
    assert detail.status_code == 200
    assert detail.json()["caseId"] == case_id


def test_f08_access_returns_when_payment_is_active_again(client, seeded) -> None:
    loop = _paid_f08_loop(client)
    base = f"/v1/customer-cases/{loop['case_id']}"
    body = {
        "expectedVersion": loop["version"],
        "code": "no_response",
        "humanAttestationRef": "owner:resolution:42",
        "occurredAt": "2026-07-14T12:00:00+09:00",
    }
    _set_billing(seeded, BillingState.CANCELLED.value)
    blocked = client.post(
        f"{base}/resolve", headers=_auth("owner"), params={"storeId": DB_STORE_A}, json=body
    )
    assert blocked.status_code == 403
    _set_billing(seeded, BillingState.ACTIVE.value)
    # 같은 호출이 자격 복원 뒤에는 인가 거부가 아닌 도메인 판단(대기 상태가 아니라 422)에 닿는다.
    restored = client.post(
        f"{base}/resolve", headers=_auth("owner"), params={"storeId": DB_STORE_A}, json=body
    )
    assert restored.status_code != 403


def test_f08_active_payment_does_not_open_a_draft_store(client, seeded) -> None:
    seeded.execute("UPDATE stores SET onboarding_state='STORE_DRAFT' WHERE id=%s", (DB_STORE_A,))
    before = _count(seeded, _F08_TABLES)
    response = client.post("/v1/customer-cases", headers=_auth("owner"), json=_intake_payload())
    assert response.status_code == 403
    assert _count(seeded, _F08_TABLES) == before
