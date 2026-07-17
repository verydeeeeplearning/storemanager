from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.customer_cases import PostgresCustomerCaseService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "customer-owner"
_STAFF = "customer-staff"
_AUDITOR = "customer-auditor"
_MANAGER_B = "customer-manager-b"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1'),(%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor, store_id, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor, store_id, role),
        )


@pytest.fixture
def client(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            customer_case_service=PostgresCustomerCaseService(app_conn_factory),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _intake_payload() -> dict[str, object]:
    return {
        "storeId": DB_STORE_A,
        "caseType": "review_issue",
        "sourceRef": "review:google:review-42",
        "channelRef": "google",
        "redactedBodyRef": "redacted:review-42:v1",
        "rawQuarantineRef": "quarantine:review-42",
        "occurredAt": "2026-07-14T09:00:00+09:00",
        "slaDueAt": "2026-07-15T09:00:00+09:00",
        "severity": "attention",
        "sensitivity": "normal",
        "externalMessageId": "google-review-42",
    }


def test_manual_customer_case_full_loop_is_durable_and_has_no_external_effect(client, pg_admin):
    opened = client.post("/v1/customer-cases", headers=_auth("owner"), json=_intake_payload())
    assert opened.status_code == 201
    case_id = opened.json()["item"]["caseId"]
    assert opened.json()["item"]["state"] == "received"
    assert opened.json()["externalEffectPerformed"] is False
    assert "rawQuarantineRef" not in opened.text
    assert "quarantine:review-42" not in opened.text

    replay = client.post("/v1/customer-cases", headers=_auth("owner"), json=_intake_payload())
    assert replay.status_code == 201
    assert replay.json()["deduplicated"] is True
    assert replay.json()["item"]["caseId"] == case_id
    changed_binding = {
        **_intake_payload(),
        "sourceRef": "review:google:changed-binding",
    }
    assert (
        client.post("/v1/customer-cases", headers=_auth("owner"), json=changed_binding).status_code
        == 409
    )

    listed = client.get(
        "/v1/customer-cases",
        headers=_auth("auditor"),
        params={"storeId": DB_STORE_A},
    )
    assert listed.status_code == 200
    assert [item["caseId"] for item in listed.json()["items"]] == [case_id]

    draft = client.post(
        f"/v1/customer-cases/{case_id}/drafts",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 1,
            "channel": "google",
            "brandVoiceVersion": "brand:v1",
            "bodyRef": "redacted-reply:42:v1",
            "bodySha256": "a" * 64,
            "factualClaimRefs": ["fact:opening-hours:v3"],
            "policyWarnings": [],
            "modelOrRuleVersion": "gro01:reply:v1",
            "createdAt": "2026-07-14T10:00:00+09:00",
        },
    )
    assert draft.status_code == 200
    assert draft.json()["item"]["state"] == "draft_ready"
    assert draft.json()["item"]["version"] == 3  # durable received -> triaged -> draft
    assert draft.json()["item"]["drafts"][0]["bodyRef"] == "redacted-reply:42:v1"

    stale = client.post(
        f"/v1/customer-cases/{case_id}/drafts",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 1,
            "channel": "google",
            "brandVoiceVersion": "brand:v1",
            "bodyRef": "redacted-reply:42:stale",
            "bodySha256": "b" * 64,
            "modelOrRuleVersion": "gro01:reply:v1",
            "createdAt": "2026-07-14T10:30:00+09:00",
        },
    )
    assert stale.status_code == 409

    attested = client.post(
        f"/v1/customer-cases/{case_id}/manual-publish-attestations",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 3,
            "channel": "google",
            "publishedAt": "2026-07-14T11:00:00+09:00",
            "externalReference": "google-ui:manual:42",
            "draftVersion": 1,
            "action": "response",
        },
    )
    assert attested.status_code == 200
    assert attested.json()["item"]["state"] == "published_manually_attested"
    assert (
        attested.json()["item"]["manualPublishAttestations"][0]["evidenceBasis"]
        == "manual_attestation"
    )

    resolved = client.post(
        f"/v1/customer-cases/{case_id}/resolve",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 4,
            "code": "answered",
            "humanAttestationRef": "owner:resolution:42",
            "occurredAt": "2026-07-14T12:00:00+09:00",
        },
    )
    assert resolved.status_code == 200
    assert resolved.json()["item"]["state"] == "resolved"

    reopened = client.post(
        f"/v1/customer-cases/{case_id}/customer-response",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 5,
            "channel": "google",
            "redactedBodyRef": "redacted:review-42:followup",
            "rawQuarantineRef": "quarantine:review-42:followup",
            "sourceRef": "review:google:review-42:followup",
            "occurredAt": "2026-07-14T13:00:00+09:00",
            "reopenSignalRef": "customer_reply:google-review-42:2",
            "externalMessageId": "google-review-42-followup",
        },
    )
    assert reopened.status_code == 200
    assert reopened.json()["item"]["state"] == "reopened"
    assert reopened.json()["item"]["interactionCount"] == 2
    assert reopened.json()["externalEffectPerformed"] is False

    assert (
        pg_admin.execute(
            "SELECT count(*) FROM customer_cases WHERE case_id=%s", (case_id,)
        ).fetchone()["count"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) FROM customer_case_quarantine_refs WHERE case_id=%s", (case_id,)
        ).fetchone()["count"]
        == 2
    )
    manager_case = pg_admin.execute(
        "SELECT feature_id,source_ref,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND store_id=%s AND source_ref=%s",
        (DB_TENANT_A, DB_STORE_A, f"customer-case:{case_id}"),
    ).fetchone()
    assert manager_case == {
        "feature_id": "F08",
        "source_ref": f"customer-case:{case_id}",
        "lifecycle": "assessing",
        "approval_refs": [],
        "outbox_refs": [],
        "receipt_refs": [],
    }

    for forbidden in (
        f"/v1/customer-cases/{case_id}/publish",
        f"/v1/customer-cases/{case_id}/refund",
        f"/v1/customer-cases/{case_id}/vendor-send",
    ):
        assert client.post(forbidden, headers=_auth("owner")).status_code == 404


def test_fact_request_is_durable_scoped_and_never_claims_delivery(client, pg_admin):
    opened = client.post("/v1/customer-cases", headers=_auth("owner"), json=_intake_payload())
    case_id = opened.json()["item"]["caseId"]

    requested = client.post(
        f"/v1/customer-cases/{case_id}/fact-requests",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 1,
            "requestedFrom": "staff",
            "questionBundleRef": "redacted:fact-questions:review-42:v1",
            "purposeRef": "purpose:customer-response-grounding",
            "occurredAt": "2026-07-14T09:05:00+09:00",
        },
    )

    assert requested.status_code == 200
    item = requested.json()["item"]
    assert item["state"] == "facts_requested"
    assert item["version"] == 3
    assert item["externalEffectPerformed"] is False
    assert len(item["factRequests"]) == 1
    fact_request = item["factRequests"][0]
    assert fact_request["requestRef"].startswith("fact-request:")
    assert fact_request["requestedFrom"] == "staff"
    assert fact_request["questionBundleRef"] == "redacted:fact-questions:review-42:v1"
    assert fact_request["purposeRef"] == "purpose:customer-response-grounding"
    assert fact_request["requestedBy"] == _OWNER
    assert fact_request["status"] == "requested"
    assert fact_request["externalEffectPerformed"] is False
    row = pg_admin.execute(
        "SELECT direction,channel,redacted_body_ref,source_ref,external_message_id "
        "FROM customer_case_interactions WHERE tenant_id=%s AND case_id=%s "
        "AND interaction_ref LIKE 'fact-request:%%'",
        (DB_TENANT_A, case_id),
    ).fetchone()
    assert row == {
        "direction": "outbound",
        "channel": "internal_fact_request:staff",
        "redacted_body_ref": "redacted:fact-questions:review-42:v1",
        "source_ref": "purpose:customer-response-grounding",
        "external_message_id": None,
    }
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM customer_case_provider_receipts WHERE case_id=%s",
            (case_id,),
        ).fetchone()["count"]
        == 0
    )


@pytest.mark.security
def test_staff_fact_response_is_scoped_idempotent_and_projects_request_lifecycle(client, pg_admin):
    opened = client.post("/v1/customer-cases", headers=_auth("owner"), json=_intake_payload())
    case_id = opened.json()["item"]["caseId"]
    requested = client.post(
        f"/v1/customer-cases/{case_id}/fact-requests",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 1,
            "requestedFrom": "staff",
            "questionBundleRef": "redacted:fact-questions:review-42:v1",
            "purposeRef": "purpose:customer-response-grounding",
            "occurredAt": "2026-07-14T09:05:00+09:00",
        },
    )
    request_ref = requested.json()["item"]["factRequests"][0]["requestRef"]
    body = {
        "expectedVersion": 3,
        "factRequestRef": request_ref,
        "redactedValueRef": "redacted:fact-value:review-42:v1",
        "redactedEvidenceRefs": ["redacted:staff-attestation:review-42:v1"],
        "idempotencyKey": "fact-response-review-42",
        "occurredAt": "2026-07-14T09:10:00+09:00",
    }

    assert (
        client.post(
            f"/v1/customer-cases/{case_id}/fact-responses",
            headers=_auth("owner"),
            params={"storeId": DB_STORE_A},
            json={**body, "idempotencyKey": "owner-cannot-answer-staff"},
        ).status_code
        == 403
    )

    response = client.post(
        f"/v1/customer-cases/{case_id}/fact-responses",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
        json=body,
    )
    assert response.status_code == 200
    result = response.json()
    assert result["state"] == "triaged"
    assert result["version"] == 4
    assert result["factRequest"]["status"] == "responded"
    assert result["factRequest"]["responseRefs"] == [result["factResponse"]["responseRef"]]
    assert result["factResponse"]["respondedBy"] == _STAFF
    assert result["factResponse"]["respondedAs"] == "staff"
    assert result["factResponse"]["externalEffectPerformed"] is False

    replay = client.post(
        f"/v1/customer-cases/{case_id}/fact-responses",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
        json=body,
    )
    assert replay.status_code == 200
    assert replay.json()["deduplicated"] is True
    assert replay.json()["version"] == 4
    assert (
        client.post(
            f"/v1/customer-cases/{case_id}/fact-responses",
            headers=_auth("staff"),
            params={"storeId": DB_STORE_A},
            json={**body, "redactedValueRef": "redacted:changed-binding"},
        ).status_code
        == 409
    )

    rows = pg_admin.execute(
        "SELECT direction,channel,redacted_body_ref,source_ref,external_message_id "
        "FROM customer_case_interactions WHERE tenant_id=%s AND store_id=%s "
        "AND case_id=%s AND interaction_ref LIKE 'fact-response%%' "
        "ORDER BY interaction_ref",
        (DB_TENANT_A, DB_STORE_A, case_id),
    ).fetchall()
    assert len(rows) == 2
    assert all(row["direction"] == "inbound" for row in rows)
    assert all(row["external_message_id"] is None for row in rows)
    assert all(row["redacted_body_ref"].startswith("redacted:") for row in rows)
    assert {row["channel"] for row in rows} == {
        "internal_fact_response:staff",
        "internal_fact_response_evidence",
    }
    manager_case = pg_admin.execute(
        "SELECT lifecycle,receipt_refs FROM manager_cases WHERE tenant_id=%s "
        "AND store_id=%s AND source_ref=%s",
        (DB_TENANT_A, DB_STORE_A, f"customer-case:{case_id}"),
    ).fetchone()
    assert manager_case == {"lifecycle": "assessing", "receipt_refs": []}


@pytest.mark.security
def test_customer_case_api_enforces_role_store_tenant_and_safe_body_contract(client):
    assert (
        client.post(
            "/v1/customer-cases", headers=_auth("staff"), json=_intake_payload()
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/customer-cases",
            headers=_auth("tenant-b"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
    unsafe = {**_intake_payload(), "rawBody": "card=4111111111111111"}
    assert client.post("/v1/customer-cases", headers=_auth("owner"), json=unsafe).status_code == 422
