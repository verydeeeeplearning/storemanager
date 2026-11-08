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
    # P71-F056: F08 서버 가드가 요구하는 정당한 유료 자격(구독 PAYMENT_ACTIVE).
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), DB_TENANT_A),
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
def service(_seed, app_conn_factory):
    return PostgresCustomerCaseService(app_conn_factory)


@pytest.fixture
def client(service):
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
            customer_case_service=service,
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
    # 응답을 기록하면 고객 확인 대기로 간다. 중간 상태도 한 트랜잭션에서 지나간다(version +2).
    assert attested.json()["item"]["state"] == "waiting_customer"
    assert attested.json()["item"]["version"] == 5
    assert (
        attested.json()["item"]["manualPublishAttestations"][0]["evidenceBasis"]
        == "manual_attestation"
    )

    # 고객 확인이 없으면 답변류 사유로 종결할 수 없고, 고객 회신 없음 사유로만 종결한다.
    premature = client.post(
        f"/v1/customer-cases/{case_id}/resolve",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 5,
            "code": "answered",
            "humanAttestationRef": "owner:resolution:42",
            "occurredAt": "2026-07-14T12:00:00+09:00",
        },
    )
    assert premature.status_code == 422
    resolved = client.post(
        f"/v1/customer-cases/{case_id}/resolve",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 5,
            "code": "no_response",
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
            "expectedVersion": 6,
            "channel": "google",
            "redactedBodyRef": "redacted:review-42:followup",
            "rawQuarantineRef": "quarantine:review-42:followup",
            "sourceRef": "review:google:review-42:followup",
            "occurredAt": "2026-07-14T13:00:00+09:00",
            "externalMessageId": "google-review-42-followup",
        },
    )
    assert reopened.status_code == 200
    assert reopened.json()["item"]["state"] == "reopened"
    assert reopened.json()["item"]["interactionCount"] == 2
    # 신호는 요청자가 고른 값이 아니라 서버가 확인한 고객 상호작용에서 유도한 값이다.
    assert reopened.json()["item"]["reopenSignalRefs"] == [
        "customer_reply:google:google-review-42-followup"
    ]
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
    reopened_event = pg_admin.execute(
        "SELECT evidence_refs FROM manager_case_events "
        "WHERE tenant_id=%s AND event_type='case.reopened'",
        (DB_TENANT_A,),
    ).fetchall()
    assert [row["evidence_refs"] for row in reopened_event] == [
        ["customer_reply:google:google-review-42-followup"]
    ]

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


def _case_at_waiting_customer(client) -> str:
    """접수, 초안, 게시 진술을 거쳐 고객 확인을 기다리는 사건 하나를 만든다."""
    opened = client.post("/v1/customer-cases", headers=_auth("owner"), json=_intake_payload())
    case_id = opened.json()["item"]["caseId"]
    drafted = client.post(
        f"/v1/customer-cases/{case_id}/drafts",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 1,
            "channel": "google",
            "brandVoiceVersion": "brand:v1",
            "bodyRef": "redacted-reply:42:v1",
            "bodySha256": "a" * 64,
            "factualClaimRefs": [],
            "policyWarnings": [],
            "modelOrRuleVersion": "gro01:reply:v1",
            "createdAt": "2026-07-14T10:00:00+09:00",
        },
    )
    assert drafted.status_code == 200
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
    return case_id


def _reopen_body(version: int, **overrides: object) -> dict[str, object]:
    return {
        "expectedVersion": version,
        "channel": "google",
        "redactedBodyRef": "redacted:review-42:followup",
        "sourceRef": "review:google:review-42:followup",
        "occurredAt": "2026-07-14T13:00:00+09:00",
        "externalMessageId": "google-review-42-followup",
        **overrides,
    }


def _case_row(pg_admin, case_id: str) -> dict[str, object]:
    return pg_admin.execute(
        "SELECT state, version, reopen_signal_refs FROM customer_cases WHERE case_id=%s",
        (case_id,),
    ).fetchone()


def test_recorded_response_is_listed_as_waiting_customer_and_never_as_resolved(client, pg_admin):
    case_id = _case_at_waiting_customer(client)

    assert _case_row(pg_admin, case_id)["state"] == "waiting_customer"
    listed = client.get(
        "/v1/customer-cases",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A, "state": "waiting_customer"},
    )
    assert [item["caseId"] for item in listed.json()["items"]] == [case_id]
    assert (
        pg_admin.execute(
            "SELECT count(*) FROM customer_case_resolutions WHERE case_id=%s", (case_id,)
        ).fetchone()["count"]
        == 0
    )


def test_closing_a_waiting_case_without_customer_confirmation_is_refused(client, pg_admin):
    case_id = _case_at_waiting_customer(client)

    for code in ("answered", "corrected", "replaced_manually", "refunded_manually"):
        refused = client.post(
            f"/v1/customer-cases/{case_id}/resolve",
            headers=_auth("owner"),
            params={"storeId": DB_STORE_A},
            json={
                "expectedVersion": 5,
                "code": code,
                "humanAttestationRef": "owner:resolution:42",
                "occurredAt": "2026-07-14T12:00:00+09:00",
                "factRefs": ["manual_response_attested"],
            },
        )
        assert refused.status_code == 422, code
    row = _case_row(pg_admin, case_id)
    assert (row["state"], row["version"]) == ("waiting_customer", 5)
    assert (
        pg_admin.execute(
            "SELECT count(*) FROM customer_case_resolutions WHERE case_id=%s", (case_id,)
        ).fetchone()["count"]
        == 0
    )

    closed = client.post(
        f"/v1/customer-cases/{case_id}/resolve",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 5,
            "code": "no_response",
            "humanAttestationRef": "owner:resolution:42",
            "occurredAt": "2026-07-14T12:00:00+09:00",
        },
    )
    assert closed.status_code == 200
    assert closed.json()["item"]["resolutions"][0]["code"] == "no_response"


def test_no_response_cannot_close_a_case_that_never_waited_for_the_customer(client):
    opened = client.post("/v1/customer-cases", headers=_auth("owner"), json=_intake_payload())
    case_id = opened.json()["item"]["caseId"]

    refused = client.post(
        f"/v1/customer-cases/{case_id}/resolve",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 1,
            "code": "no_response",
            "humanAttestationRef": "owner:resolution:42",
            "occurredAt": "2026-07-14T12:00:00+09:00",
        },
    )
    assert refused.status_code == 422


def test_reopen_signal_chosen_in_the_request_body_is_not_accepted(client, pg_admin):
    case_id = _case_at_waiting_customer(client)

    forged = client.post(
        f"/v1/customer-cases/{case_id}/customer-response",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json=_reopen_body(5, reopenSignalRef="customer_reply:anything-i-like"),
    )

    assert forged.status_code == 422
    row = _case_row(pg_admin, case_id)
    assert (row["state"], row["version"], row["reopen_signal_refs"]) == (
        "waiting_customer",
        5,
        [],
    )


@pytest.mark.parametrize(
    ("label", "overrides"),
    [
        ("channel the case does not know", {"channel": "naver"}),
        ("internal channel", {"channel": "internal_fact_response:staff"}),
        ("replayed earlier body", {"redactedBodyRef": "redacted:review-42:v1"}),
        ("replayed earlier source", {"sourceRef": "review:google:review-42"}),
        ("not newer than the response", {"occurredAt": "2026-07-14T11:00:00+09:00"}),
        ("dated in the future", {"occurredAt": "2099-01-01T00:00:00+09:00"}),
    ],
)
def test_reopen_requires_a_new_customer_signal_the_server_can_verify(
    client, pg_admin, label, overrides
):
    case_id = _case_at_waiting_customer(client)

    refused = client.post(
        f"/v1/customer-cases/{case_id}/customer-response",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json=_reopen_body(5, **overrides),
    )

    assert refused.status_code == 422, label
    row = _case_row(pg_admin, case_id)
    assert (row["state"], row["version"], row["reopen_signal_refs"]) == (
        "waiting_customer",
        5,
        [],
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) FROM customer_case_interactions WHERE case_id=%s", (case_id,)
        ).fetchone()["count"]
        == 1
    )


def test_verified_customer_reply_reopens_a_waiting_case_with_a_derived_signal(client, pg_admin):
    case_id = _case_at_waiting_customer(client)

    reopened = client.post(
        f"/v1/customer-cases/{case_id}/customer-response",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json=_reopen_body(5),
    )

    assert reopened.status_code == 200
    assert reopened.json()["item"]["state"] == "reopened"
    assert reopened.json()["item"]["reopenSignalRefs"] == [
        "customer_reply:google:google-review-42-followup"
    ]
    assert _case_row(pg_admin, case_id)["reopen_signal_refs"] == [
        "customer_reply:google:google-review-42-followup"
    ]
    replay = client.post(
        f"/v1/customer-cases/{case_id}/customer-response",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json=_reopen_body(6),
    )
    assert replay.status_code in {409, 422}


# --- RM-06: 사건 원장 저장과 매니저 Case 전이는 한 트랜잭션이다 ----------------------------------


class _CrashAfterLedger:
    """사건 원장을 쓴 뒤 Case 전이에서 한 번 죽는 projector. 나머지는 실제 projector에 위임한다."""

    def __init__(self, real):
        self._real = real
        self.crashed = 0

    def __getattr__(self, name):
        return getattr(self._real, name)

    def _crash_once(self) -> None:
        if not self.crashed:
            self.crashed += 1
            raise RuntimeError("worker died after the ledger write")

    def transition(self, *args, **kwargs):
        self._crash_once()
        return self._real.transition(*args, **kwargs)

    def transition_in_transaction(self, *args, **kwargs):
        self._crash_once()
        return self._real.transition_in_transaction(*args, **kwargs)


def _manager_lifecycle(pg_admin, case_id: str) -> str:
    return pg_admin.execute(
        "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND store_id=%s AND source_ref=%s",
        (DB_TENANT_A, DB_STORE_A, f"customer-case:{case_id}"),
    ).fetchone()["lifecycle"]


_RESOLVE_BODY = {
    "expectedVersion": 5,
    "code": "no_response",
    "humanAttestationRef": "owner:resolution:42",
    "occurredAt": "2026-07-14T12:00:00+09:00",
}


@pytest.mark.parametrize(
    ("path", "body", "expected_lifecycle"),
    [
        ("resolve", _RESOLVE_BODY, "resolved"),
        ("customer-response", _reopen_body(5), "assessing"),
    ],
)
def test_a_crash_between_the_case_ledger_and_its_manager_transition_leaves_neither(
    client, service, pg_admin, path, body, expected_lifecycle
):
    case_id = _case_at_waiting_customer(client)
    lifecycle_before = _manager_lifecycle(pg_admin, case_id)
    service._case_projector = _CrashAfterLedger(service._case_projector)

    with pytest.raises(RuntimeError, match="worker died"):
        client.post(
            f"/v1/customer-cases/{case_id}/{path}",
            headers=_auth("owner"),
            params={"storeId": DB_STORE_A},
            json=body,
        )

    # 사건 원장만 앞서가면 같은 요청을 다시 보내도 버전 충돌로 막혀 매니저 Case가 영원히 어긋난다.
    row = _case_row(pg_admin, case_id)
    assert (row["state"], row["version"]) == ("waiting_customer", 5)
    assert _manager_lifecycle(pg_admin, case_id) == lifecycle_before
    assert (
        pg_admin.execute(
            "SELECT count(*) FROM customer_case_resolutions WHERE case_id=%s", (case_id,)
        ).fetchone()["count"]
        == 0
    )

    retried = client.post(
        f"/v1/customer-cases/{case_id}/{path}",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json=body,
    )

    assert retried.status_code == 200
    assert _case_row(pg_admin, case_id)["version"] == 6
    assert _manager_lifecycle(pg_admin, case_id) == expected_lifecycle


def test_a_crash_after_a_fact_response_ledger_write_does_not_strand_the_manager_case(
    client, service, pg_admin
):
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
    body = {
        "expectedVersion": 3,
        "factRequestRef": requested.json()["item"]["factRequests"][0]["requestRef"],
        "redactedValueRef": "redacted:fact-value:review-42:v1",
        "redactedEvidenceRefs": ["redacted:staff-attestation:review-42:v1"],
        "idempotencyKey": "fact-response-review-42",
        "occurredAt": "2026-07-14T09:10:00+09:00",
    }
    lifecycle_before = _manager_lifecycle(pg_admin, case_id)
    service._case_projector = _CrashAfterLedger(service._case_projector)

    with pytest.raises(RuntimeError, match="worker died"):
        client.post(
            f"/v1/customer-cases/{case_id}/fact-responses",
            headers=_auth("staff"),
            params={"storeId": DB_STORE_A},
            json=body,
        )

    # 같은 요청의 재시도는 '이미 저장됨'으로 끝나 Case 전이를 다시 만들지 못한다.
    row = _case_row(pg_admin, case_id)
    assert (row["state"], row["version"]) == ("facts_requested", 3)
    assert _manager_lifecycle(pg_admin, case_id) == lifecycle_before

    retried = client.post(
        f"/v1/customer-cases/{case_id}/fact-responses",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
        json=body,
    )

    assert retried.status_code == 200 and retried.json()["version"] == 4
    assert _manager_lifecycle(pg_admin, case_id) == "assessing"


def _draft_body(case_version: int, channel: str = "google", **extra) -> dict[str, object]:
    return {
        "expectedVersion": case_version,
        "channel": channel,
        "brandVoiceVersion": "brand:v1",
        "bodyRef": "redacted-reply:42:v1",
        "bodySha256": "a" * 64,
        "factualClaimRefs": ["fact:opening-hours:v3"],
        "policyWarnings": [],
        "modelOrRuleVersion": "gro01:reply:v1",
        "createdAt": "2026-07-14T10:00:00+09:00",
        **extra,
    }


def test_a_reply_draft_cannot_be_written_for_an_internal_fact_channel(client):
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
    version = requested.json()["item"]["version"]

    internal = client.post(
        f"/v1/customer-cases/{case_id}/drafts",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json=_draft_body(version, channel="internal_fact_request:staff"),
    )
    assert internal.status_code == 422, internal.text
    # Control: the same draft for the customer's own channel is accepted, so the refusal above
    # is about the internal channel and not about the case state or the draft body.
    customer = client.post(
        f"/v1/customer-cases/{case_id}/drafts",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json=_draft_body(version),
    )
    assert customer.status_code == 200, customer.text


def test_a_manual_publish_must_name_the_channel_its_draft_was_written_for(client):
    payload = {**_intake_payload(), "channelRef": "google"}
    opened = client.post("/v1/customer-cases", headers=_auth("owner"), json=payload)
    case_id = opened.json()["item"]["caseId"]
    drafted = client.post(
        f"/v1/customer-cases/{case_id}/drafts",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json=_draft_body(1),
    )
    version = drafted.json()["item"]["version"]

    def attest(channel: str):
        return client.post(
            f"/v1/customer-cases/{case_id}/manual-publish-attestations",
            headers=_auth("owner"),
            params={"storeId": DB_STORE_A},
            json={
                "expectedVersion": version,
                "channel": channel,
                "publishedAt": "2026-07-14T11:00:00+09:00",
                "externalReference": f"{channel}-ui:manual:42",
                "draftVersion": 1,
                "action": "response",
            },
        )

    other = attest("naver")
    assert other.status_code in (409, 422), other.text
    assert attest("google").status_code == 200
