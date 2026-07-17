from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import (
    CaseChange,
    CaseFreshness,
    CompletionContract,
    CompletionEvidence,
    ManagerCaseKind,
    NextUserAction,
    transition_manager_case,
)
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseSeverity,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration

_OWNER = "manager-case-owner"
_STAFF = "manager-case-staff"
_OTHER_MANAGER = "manager-case-other"
_ASSIGNEE = "manager-case-assignee"
_CONNECTION_ID = "90000000-0000-4000-8000-000000000001"
_RECEIPT_ID = "90000000-0000-4000-8000-000000000002"
_NOW = datetime(2026, 7, 14, 2, 0, tzinfo=UTC)


@pytest.fixture
def client_and_case(seed_tenants, app_conn_factory, pg_admin):
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _ASSIGNEE, DB_STORE_A, "store_manager"),
        (DB_TENANT_B, _OTHER_MANAGER, DB_STORE_B, "store_manager"),
    )
    for tenant_id, actor_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
    opened = make_case_change(
        DB_TENANT_A,
        DB_STORE_A,
        source_fingerprint="d" * 64,
        effect_capability=EffectCapability.PROPOSAL_ONLY,
    )
    manual_case = CaseChange(
        case=replace(opened.case, run_refs=()),
        event=opened.event,
    )
    repo = PostgresManagerCaseRepository(app_conn_factory)
    created = repo.create(
        manual_case,
        GucTenantScope(DB_TENANT_A),
        store_id=DB_STORE_A,
    )
    pg_admin.execute(
        "INSERT INTO pos_connections(id,tenant_id,store_id,provider,merchant_ref,"
        "credential_ref,consent_version,status,connected_at) "
        "VALUES (%s,%s,%s,'test-pos','merchant-secret','cred://secret/path','consent-v1',"
        "'active',%s)",
        (_CONNECTION_ID, DB_TENANT_A, DB_STORE_A, _NOW),
    )
    pg_admin.execute(
        "INSERT INTO driver_calls(id,tenant_id,outbox_id,idempotency_key,raw_response_ref,"
        "normalized_ref,status,created_at) VALUES (%s,%s,NULL,'manager-receipt-1',"
        "'raw://must-not-leak','receipt://provider/secret-id','accepted',%s)",
        (_RECEIPT_ID, DB_TENANT_A, _NOW),
    )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "other": ProductIdentity(DB_TENANT_B, _OTHER_MANAGER, "store_manager", DB_STORE_B),
    }
    service = PostgresManagerService(app_conn_factory, now=lambda: _NOW)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        manager_service=service,
    )
    return TestClient(app), created


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_manager_case_list_detail_events_and_idempotent_stop(client_and_case):
    client, case = client_and_case

    listed = client.get("/v1/manager/cases", headers=_auth("owner"))
    detail = client.get(f"/v1/manager/cases/{case.case_id}", headers=_auth("owner"))
    events = client.get(f"/v1/manager/cases/{case.case_id}/events", headers=_auth("owner"))

    assert listed.status_code == detail.status_code == events.status_code == 200
    assert [item["case_id"] for item in listed.json()["items"]] == [case.case_id]
    assert detail.json()["case"]["available_actions"] == [
        "acknowledge",
        "assign",
        "stop",
    ]
    assert events.json()["items"][0]["event_type"] == "case.opened"

    mutation = {
        "expected_case_version": 1,
        "idempotency_key": "manager-stop-api-1",
        "actor_intent": "stop this manual case",
        "client_observed_at": _NOW.isoformat(),
    }
    stopped = client.post(
        f"/v1/manager/cases/{case.case_id}/stop",
        headers=_auth("owner"),
        json=mutation,
    )
    replay = client.post(
        f"/v1/manager/cases/{case.case_id}/stop",
        headers=_auth("owner"),
        json=mutation,
    )

    assert stopped.status_code == replay.status_code == 200
    assert stopped.json()["lifecycle"] == "cancelled"
    assert replay.json()["version"] == stopped.json()["version"] == 2
    assert replay.json()["execution_status"] == "cancel_confirmed"


def test_manager_case_is_visible_in_today_briefing_without_duplicate_completion_claim(
    client_and_case,
):
    client, case = client_and_case

    briefing = client.get(
        "/v1/manager/briefings/today",
        headers=_auth("owner"),
    )

    assert briefing.status_code == 200
    body = briefing.json()
    projected = [
        item
        for item in (*body["decision_items"], *body["in_progress_items"])
        if item["case_id"] == case.case_id
    ]
    assert len(projected) == 1
    assert projected[0]["execution_status"] == "not_executed"
    assert projected[0]["status_basis"] == "INTERNAL_STATE"


def test_attention_policy_ranks_caps_deduplicates_and_blocks_stale_a1(
    client_and_case, app_conn_factory
):
    client, _ = client_and_case
    repo = PostgresManagerCaseRepository(app_conn_factory)
    scope = GucTenantScope(DB_TENANT_A)
    created_ids: list[str] = []
    for index in range(5):
        opened = make_case_change(
            DB_TENANT_A,
            DB_STORE_A,
            source_fingerprint=f"{index + 1:064x}",
            source_ref=("root:duplicate" if index < 2 else f"root:{index}"),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            opened_at=_NOW - timedelta(minutes=30),
        )
        created = repo.create(
            CaseChange(
                case=replace(
                    opened.case,
                    run_refs=(),
                    severity=CaseSeverity.ATTENTION,
                    user_attention=UserAttention.DECISION,
                ),
                event=opened.event,
            ),
            scope,
            store_id=DB_STORE_A,
        )
        created_ids.append(created.case_id)
    urgent_opened = make_case_change(
        DB_TENANT_A,
        DB_STORE_A,
        source_fingerprint="a" * 64,
        source_ref="root:urgent",
        effect_capability=EffectCapability.PROPOSAL_ONLY,
        opened_at=_NOW - timedelta(minutes=20),
    )
    urgent = repo.create(
        CaseChange(
            case=replace(
                urgent_opened.case,
                run_refs=(),
                severity=CaseSeverity.URGENT,
                user_attention=UserAttention.IMMEDIATE,
            ),
            event=urgent_opened.event,
        ),
        scope,
        store_id=DB_STORE_A,
    )
    stale_opened = make_case_change(
        DB_TENANT_A,
        DB_STORE_A,
        source_fingerprint="b" * 64,
        source_ref="root:stale-approval",
        effect_capability=EffectCapability.EXTERNAL_EFFECT,
        opened_at=_NOW - timedelta(hours=2),
    )
    stale = repo.create(
        CaseChange(
            case=replace(
                stale_opened.case,
                kind=ManagerCaseKind.APPROVAL,
                run_refs=(),
                approval_refs=("approval:stale",),
                lifecycle=CaseLifecycle.AWAITING_APPROVAL,
                user_attention=UserAttention.DECISION,
                next_user_action=NextUserAction(
                    kind=NextActionKind.APPROVE,
                    label="review stale preview",
                    choices=(),
                    required_role="store_mgr",
                    risk_tier=ActionRiskTier.R3,
                    approval_contract=ApprovalContract.A1,
                    preview_hash="c" * 64,
                    expires_at=_NOW + timedelta(hours=1),
                    inaction_behavior="expires without execution",
                ),
                freshness=CaseFreshness(
                    observed_at=_NOW - timedelta(hours=2),
                    source_watermark="stale:approval:1",
                    stale_after=_NOW - timedelta(hours=1),
                    stale_reason="projection_lag",
                ),
            ),
            event=stale_opened.event,
        ),
        scope,
        store_id=DB_STORE_A,
    )

    briefing = client.get("/v1/manager/briefings/today", headers=_auth("owner"))
    listed = client.get("/v1/manager/cases", headers=_auth("owner"))

    assert briefing.status_code == listed.status_code == 200
    body = briefing.json()
    assert len(body["decision_items"]) == 4
    assert body["decision_items"][0]["case_id"] == urgent.case_id
    assert body["normal_summary"]["suppressed_nonurgent_decision_count"] == 1
    assert body["normal_summary"]["suppressed_redundant_reminder_count"] == 1
    stale_item = next(
        item for item in body["in_progress_items"] if item["case_id"] == stale.case_id
    )
    assert stale_item["next_user_action"] is None
    assert stale_item["user_attention"] == "digest"
    assert stale_item["effect_capability"] == "BLOCKED"
    summaries = {item["case_id"]: item for item in listed.json()["items"]}
    assert listed.json()["items"][0]["case_id"] == urgent.case_id
    assert summaries[stale.case_id]["user_attention"] == "digest"
    assert summaries[stale.case_id]["effect_capability"] == "BLOCKED"
    assert len(set(created_ids) & {item["case_id"] for item in body["decision_items"]}) == 3


def test_manager_case_commands_are_cas_idempotent_and_manual_result_is_not_a_receipt(
    client_and_case, app_conn_factory
):
    client, case = client_and_case
    base = {
        "actor_intent": "review this case",
        "client_observed_at": _NOW.isoformat(),
    }
    acknowledged = client.post(
        f"/v1/manager/cases/{case.case_id}/acknowledge",
        headers=_auth("owner"),
        json={
            **base,
            "expected_case_version": 1,
            "idempotency_key": "manager-ack-api-1",
        },
    )
    assigned = client.post(
        f"/v1/manager/cases/{case.case_id}/assign",
        headers=_auth("owner"),
        json={
            **base,
            "expected_case_version": 2,
            "idempotency_key": "manager-assign-api-1",
            "assignee_ref": _ASSIGNEE,
        },
    )
    manual_body = {
        **base,
        "expected_case_version": 3,
        "idempotency_key": "manager-manual-api-1",
        "result": "performed",
        "human_attestation_ref": "attestation:manager:manual-1",
        "evidence_refs": ["evidence:manual:1"],
    }
    manual = client.post(
        f"/v1/manager/cases/{case.case_id}/manual-result",
        headers=_auth("owner"),
        json=manual_body,
    )
    replay = client.post(
        f"/v1/manager/cases/{case.case_id}/manual-result",
        headers=_auth("owner"),
        json=manual_body,
    )
    rebound = client.post(
        f"/v1/manager/cases/{case.case_id}/manual-result",
        headers=_auth("owner"),
        json={**manual_body, "human_attestation_ref": "attestation:manager:rebound"},
    )

    assert acknowledged.status_code == assigned.status_code == manual.status_code == 200
    assert acknowledged.json()["lifecycle"] == "assessing"
    assert assigned.json()["lifecycle"] == "planned"
    assert manual.json()["lifecycle"] == "monitoring"
    assert manual.json()["execution_status"] == "manual_attested"
    assert manual.json()["status_basis"] == "MANUAL_ATTESTATION"
    assert replay.status_code == 200 and replay.json()["version"] == 4
    assert rebound.status_code == 409

    detail = client.get(
        f"/v1/manager/cases/{case.case_id}", headers=_auth("owner")
    ).json()
    assert detail["execution_receipts"] == []
    assert detail["completion_status"] == "not_satisfied"
    events = client.get(
        f"/v1/manager/cases/{case.case_id}/events", headers=_auth("owner")
    ).json()["items"]
    assert [item["event_type"] for item in events][-3:] == [
        "case.acknowledged",
        "case.assigned",
        "case.manual_result_attested",
    ]

    repo = PostgresManagerCaseRepository(app_conn_factory)
    current = repo.load(case.case_id, GucTenantScope(DB_TENANT_A), store_id=DB_STORE_A)
    resolved = transition_manager_case(
        case=current,
        expected_tenant_id=DB_TENANT_A,
        expected_store_id=DB_STORE_A,
        target=CaseLifecycle.RESOLVED,
        event_id="90000000-0000-4000-8000-000000000003",
        idempotency_key="manager-resolve-api-1",
        actor_type="product_user",
        actor_ref=_OWNER,
        occurred_at=current.updated_at + timedelta(microseconds=1),
        completion_contract=CompletionContract(),
        completion_evidence=CompletionEvidence(),
    )
    repo.compare_and_set(
        resolved,
        current.version,
        GucTenantScope(DB_TENANT_A),
        store_id=DB_STORE_A,
    )
    reopened = client.post(
        f"/v1/manager/cases/{case.case_id}/reopen",
        headers=_auth("owner"),
        json={
            **base,
            "expected_case_version": 5,
            "idempotency_key": "manager-reopen-api-1",
            "reopen_signal": "human_dispute",
            "evidence_ref": "evidence:dispute:1",
        },
    )
    assert reopened.status_code == 200
    assert reopened.json()["lifecycle"] == "assessing"


def test_plan_revision_is_cas_idempotent_and_preserves_execution_evidence(
    client_and_case, app_conn_factory
):
    client, _ = client_and_case
    opened = make_case_change(
        DB_TENANT_A,
        DB_STORE_A,
        source_fingerprint="7" * 64,
        effect_capability=EffectCapability.EXTERNAL_EFFECT,
    )
    linked = CaseChange(
        case=replace(
            opened.case,
            lifecycle=CaseLifecycle.PLANNED,
            canonical_refs=("grant:42", "plan:case:v1"),
            run_refs=("run:10000000-0000-4000-8000-000000000001",),
            approval_refs=("approval:10000000-0000-4000-8000-000000000002",),
            outbox_refs=("outbox:10000000-0000-4000-8000-000000000003",),
            receipt_refs=("receipt:10000000-0000-4000-8000-000000000004",),
            evidence_refs=("evidence:step:executed",),
        ),
        event=opened.event,
    )
    repo = PostgresManagerCaseRepository(app_conn_factory)
    case = repo.create(linked, GucTenantScope(DB_TENANT_A), store_id=DB_STORE_A)
    body = {
        "expected_case_version": 1,
        "idempotency_key": "manager-revise-plan-api-1",
        "actor_intent": "replace only the remaining coordination plan",
        "client_observed_at": _NOW.isoformat(),
        "superseded_plan_ref": "plan:case:v1",
        "replacement_plan_ref": "plan:case:v2",
        "evidence_refs": ["evidence:revision:approved"],
    }

    revised = client.post(
        f"/v1/manager/cases/{case.case_id}/revise-plan",
        headers=_auth("owner"),
        json=body,
    )
    replay = client.post(
        f"/v1/manager/cases/{case.case_id}/revise-plan",
        headers=_auth("owner"),
        json=body,
    )
    rebound = client.post(
        f"/v1/manager/cases/{case.case_id}/revise-plan",
        headers=_auth("owner"),
        json={**body, "replacement_plan_ref": "plan:case:v3"},
    )

    assert revised.status_code == replay.status_code == 200
    assert revised.json()["version"] == replay.json()["version"] == 2
    assert rebound.status_code == 409
    current = repo.load(case.case_id, GucTenantScope(DB_TENANT_A), store_id=DB_STORE_A)
    assert current.canonical_refs == ("grant:42", "plan:case:v2")
    assert "plan:case:v1" in current.evidence_refs
    assert "evidence:step:executed" in current.evidence_refs
    assert current.run_refs == linked.case.run_refs
    assert current.approval_refs == linked.case.approval_refs
    assert current.outbox_refs == linked.case.outbox_refs
    assert current.receipt_refs == linked.case.receipt_refs
    events = repo.list_events(case.case_id, GucTenantScope(DB_TENANT_A), store_id=DB_STORE_A)
    assert [event.event_type for event in events].count("case.plan_revised") == 1


def test_manager_connections_and_receipts_are_scoped_and_redacted(
    client_and_case, app_conn_factory
):
    client, _ = client_and_case
    assert client.get(
        f"/v1/manager/action-receipts/{_RECEIPT_ID}", headers=_auth("owner")
    ).status_code == 404
    receipt_opened = make_case_change(
        DB_TENANT_A,
        DB_STORE_A,
        source_fingerprint="e" * 64,
        effect_capability=EffectCapability.EXTERNAL_EFFECT,
    )
    PostgresManagerCaseRepository(app_conn_factory).create(
        CaseChange(
            case=replace(
                receipt_opened.case,
                run_refs=(),
                receipt_refs=("receipt://provider/secret-id",),
            ),
            event=receipt_opened.event,
        ),
        GucTenantScope(DB_TENANT_A),
        store_id=DB_STORE_A,
    )
    connections = client.get("/v1/manager/connections", headers=_auth("owner"))
    receipt = client.get(
        f"/v1/manager/action-receipts/{_RECEIPT_ID}", headers=_auth("owner")
    )

    assert connections.status_code == 200
    assert connections.json()["items"] == [
        {
            "connection_id": _CONNECTION_ID,
            "connector": "pos",
            "store_id": DB_STORE_A,
            "provider": "test-pos",
            "status": "active",
            "configured_at": _NOW.isoformat().replace("+00:00", "Z"),
            "credential_configured": None,
            "data_evidence": "connection_record_only",
            "delivery_evidence": "none",
            "effect_evidence": "none",
        }
    ]
    assert "credential_ref" not in connections.text
    assert "merchant-secret" not in connections.text
    assert receipt.status_code == 200
    assert receipt.json()["normalized_ref"].startswith("redacted:sha256:")
    assert receipt.json()["raw_response_included"] is False
    assert "raw://" not in receipt.text and "provider/secret-id" not in receipt.text
    assert client.get(
        "/v1/manager/action-receipts/missing", headers=_auth("owner")
    ).status_code == 404
    assert client.get(
        f"/v1/manager/action-receipts/{_RECEIPT_ID}", headers=_auth("other")
    ).status_code == 404


@pytest.mark.security
def test_manager_case_api_hides_cross_tenant_and_denies_staff(client_and_case):
    client, case = client_and_case

    cross_tenant = client.get(f"/v1/manager/cases/{case.case_id}", headers=_auth("other"))
    staff = client.get(f"/v1/manager/cases/{case.case_id}", headers=_auth("staff"))

    assert cross_tenant.status_code == 404
    assert staff.status_code == 403
