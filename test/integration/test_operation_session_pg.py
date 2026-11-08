from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.operation_session import OperationKind
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    create_operation_session_router,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)
OWNER = "f02-owner"
STAFF = "f02-staff"
STAFF_2 = "f02-staff-2"
AUDITOR = "f02-auditor"
MANAGER_B = "f02-manager-b"
TASK_ID = "77777777-7777-4777-8777-777777777777"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _template_payload(
    *, operation_kind: str = "open", label: str = "냉장고 온도 확인"
) -> dict[str, object]:
    return {
        "storeId": DB_STORE_A,
        "operationKind": operation_kind,
        "effectiveFrom": NOW.isoformat(),
        "timezone": "Asia/Seoul",
        "calendarRule": "business-day",
        "items": [
            {
                "itemId": "fridge-temperature",
                "label": label,
                "requiredRole": "staff",
                "dueOffsetMinutes": 30,
                "severityOnMiss": "critical",
                "evidenceRule": {
                    "allowedKinds": ["photo", "acknowledgment"],
                    "minimumCount": 2,
                    "acknowledgmentRequired": True,
                },
                "privacyClass": "internal",
            }
        ],
    }


@pytest.fixture
def f02_stack(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1'),(%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor, store_id, role in (
        (DB_TENANT_A, OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, STAFF_2, DB_STORE_A, "staff"),
        (DB_TENANT_A, AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_B, MANAGER_B, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor, store_id, role),
        )
    pg_admin.execute(
        "INSERT INTO staff_tasks(id,tenant_id,store_id,assignee_id,title,status,due_at) "
        "VALUES (%s,%s,%s,%s,'냉장고 확인','todo',%s)",
        (TASK_ID, DB_TENANT_A, DB_STORE_A, STAFF, NOW + timedelta(hours=1)),
    )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, STAFF, "staff", DB_STORE_A),
        "staff-2": ProductIdentity(DB_TENANT_A, STAFF_2, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, MANAGER_B, "store_manager", DB_STORE_B),
    }
    service = PostgresOperationSessionService(app_conn_factory, clock=lambda: NOW)
    app = FastAPI()
    app.include_router(
        create_operation_session_router(
            identity_resolver=lambda token: identities[token], service=service
        )
    )
    return TestClient(app), service, identities


def _stored_manual_check(pg_admin, *, submitted_by: str = STAFF) -> str:
    """서버가 보관한 점검 사진 한 장(업로드 드라이버가 남기는 행과 같은 모양)."""
    check_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO manual_checks(id,tenant_id,store_id,manual_id,submitted_by,"
        "photo_object_path,captured_at,content_sha256,status) "
        "VALUES (%s,%s,%s,'fridge-manual',%s,%s,%s,%s,'received')",
        (
            check_id,
            DB_TENANT_A,
            DB_STORE_A,
            submitted_by,
            f"{DB_TENANT_A}/{check_id}.jpg",
            NOW - timedelta(minutes=2),
            "a" * 64,
        ),
    )
    return check_id


def test_f02_template_evidence_preview_and_normal_close_loop(f02_stack, pg_admin):
    client, service, identities = f02_stack
    created = client.post(
        "/v1/operations/templates",
        headers=_auth("owner"),
        json=_template_payload(),
    )
    assert created.status_code == 201
    template = created.json()["data"]
    assert template["version"] == 1
    assert template["externalEffectCount"] == 0

    scheduled = service.schedule_session(
        identities["owner"],
        store_id=DB_STORE_A,
        operation_kind=OperationKind.OPEN,
        business_date=date(2026, 7, 14),
        template_version=1,
        due_at=NOW + timedelta(hours=1),
        assignments=(("fridge-temperature", STAFF),),
    )
    session_id = scheduled.data.session_id
    replay = service.schedule_session(
        identities["owner"],
        store_id=DB_STORE_A,
        operation_kind=OperationKind.OPEN,
        business_date=date(2026, 7, 14),
        template_version=1,
        due_at=NOW + timedelta(hours=1),
        assignments=(("fridge-temperature", STAFF),),
    )
    assert replay.data.session_id == session_id
    opened = service.open_session(identities["owner"], store_id=DB_STORE_A, session_id=session_id)
    assert opened.data.version == 2

    changed = client.post(
        "/v1/operations/templates",
        headers=_auth("owner"),
        json=_template_payload(label="변경된 다음 영업일 기준"),
    )
    assert changed.status_code == 201
    assert changed.json()["data"]["version"] == 2
    detail = client.get(
        f"/v1/operations/sessions/{session_id}",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["templateVersion"] == 1
    assert detail.json()["data"]["templateSha256"] == template["contentSha256"]
    assert detail.json()["data"]["items"][0]["label"] == "냉장고 온도 확인"

    photo_check = _stored_manual_check(pg_admin)
    photo = client.post(
        f"/v1/operations/sessions/{session_id}/items/fridge-temperature/evidence",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 2,
            "evidenceRef": f"manual-check:{photo_check}",
            "kind": "photo",
            "targetStatus": "uncertain",
            "deterministicCheckRefs": ["check:file-integrity:ok"],
            "retentionUntil": (NOW + timedelta(days=30)).isoformat(),
        },
    )
    assert photo.status_code == 200
    assert photo.json()["data"]["lifecycle"] == "exception"
    assert photo.json()["data"]["attentionRequired"] is True
    manager_case = pg_admin.execute(
        "SELECT feature_id,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"operation-session:{session_id}"),
    ).fetchone()
    assert manager_case is not None
    assert manager_case["feature_id"] == "F02"
    assert manager_case["lifecycle"] == "detected"
    assert manager_case["approval_refs"] == []
    assert manager_case["outbox_refs"] == []
    assert manager_case["receipt_refs"] == []

    before_effects = pg_admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"]
    preview = client.post(
        f"/v1/operations/sessions/{session_id}/notification-previews",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 3,
            "itemId": "fridge-temperature",
            "internalTaskId": TASK_ID,
            "recipientRef": STAFF,
            "channel": "kakao",
            "messageRef": "message:operation-reminder-v1",
            "deadline": (NOW + timedelta(minutes=30)).isoformat(),
            "idempotencyKey": "f02-preview-0001",
        },
    )
    assert preview.status_code == 201
    assert preview.json()["effect_capability"] == "PROPOSAL_ONLY"
    assert preview.json()["data"]["riskTier"] == "R3"
    assert preview.json()["data"]["approvalContract"] == "A1"
    assert preview.json()["data"]["externalEffectPerformed"] is False
    assert (
        pg_admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"]
        == before_effects
    )

    unavailable = client.post(
        f"/v1/operations/sessions/{session_id}/items/fridge-temperature/evidence",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 3,
            "evidenceRef": "evidence:operation-ack-1",
            "kind": "acknowledgment",
            "observedAt": (NOW - timedelta(minutes=1)).isoformat(),
            "contentSha256": "b" * 64,
            "targetStatus": "done",
            "retentionUntil": (NOW + timedelta(days=30)).isoformat(),
        },
    )
    assert unavailable.status_code == 422

    acknowledged = client.post(
        f"/v1/operations/sessions/{session_id}/items/fridge-temperature/evidence",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 3,
            "evidenceRef": "evidence:operation-ack-1",
            "kind": "acknowledgment",
            "observedAt": (NOW - timedelta(minutes=1)).isoformat(),
            "contentSha256": "b" * 64,
            "targetStatus": "uncertain",
            "retentionUntil": (NOW + timedelta(days=30)).isoformat(),
        },
    )
    assert acknowledged.status_code == 200
    # 🔒 사진 항목은 직원이 완료로 보낼 수 없다. 점주의 판정만 항목을 완료한다.
    completed = client.post(
        f"/v1/operations/sessions/{session_id}/items/fridge-temperature/evidence-decisions",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 4,
            "evidenceRef": f"manual-check:{photo_check}",
            "decision": "pass",
            "note": "냉장고 온도계가 읽힙니다.",
            "idempotencyKey": "f02-decision-0001",
        },
    )
    assert completed.status_code == 200
    assert completed.json()["data"]["items"][0]["status"] == "done"
    assert completed.json()["data"]["briefingProjection"] == "suppressed_in_progress"

    closed = service.close_session(identities["owner"], store_id=DB_STORE_A, session_id=session_id)
    assert closed.data.lifecycle == "closed"
    assert closed.data.attention_required is False
    assert closed.data.briefing_projection == "normal_summary"
    assert closed.data.external_effect_count == 0
    assert len(closed.data.items[0].evidence) == 2
    assert (
        pg_admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"operation-session:{session_id}"),
        ).fetchone()["lifecycle"]
        == "resolved"
    )
    assert (
        client.get(
            f"/v1/operations/sessions/{session_id}",
            headers=_auth("tenant-b"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )


def test_f02_reassign_and_waive_are_append_only_and_subject_scoped(f02_stack):
    client, service, identities = f02_stack
    assert (
        client.post(
            "/v1/operations/templates",
            headers=_auth("owner"),
            json=_template_payload(operation_kind="close"),
        ).status_code
        == 201
    )
    scheduled = service.schedule_session(
        identities["owner"],
        store_id=DB_STORE_A,
        operation_kind=OperationKind.CLOSE,
        business_date=date(2026, 7, 14),
        template_version=1,
        due_at=NOW + timedelta(hours=1),
        assignments=(("fridge-temperature", STAFF),),
    )
    session_id = scheduled.data.session_id
    service.open_session(identities["owner"], store_id=DB_STORE_A, session_id=session_id)

    forbidden = client.post(
        f"/v1/operations/sessions/{session_id}/items/fridge-temperature/waive",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
        json={"expectedVersion": 2, "reasonRef": "audit:not-authorized"},
    )
    assert forbidden.status_code == 403

    reassigned = client.post(
        f"/v1/operations/sessions/{session_id}/reassign",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 2,
            "itemId": "fridge-temperature",
            "assigneeId": STAFF_2,
            "reasonRef": "audit:confirmed-absence",
        },
    )
    assert reassigned.status_code == 200
    assert reassigned.json()["data"]["items"][0]["assignmentGeneration"] == 2
    assert reassigned.json()["data"]["auditTimeline"][0]["eventType"] == "manager_reassigned"
    assert (
        client.get(
            f"/v1/operations/sessions/{session_id}",
            headers=_auth("staff"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/v1/operations/sessions/{session_id}",
            headers=_auth("staff-2"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 200
    )

    waived = client.post(
        f"/v1/operations/sessions/{session_id}/items/fridge-temperature/waive",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={"expectedVersion": 3, "reasonRef": "audit:manager-reviewed-waiver"},
    )
    assert waived.status_code == 200
    assert waived.json()["data"]["items"][0]["status"] == "waived"
    assert waived.json()["data"]["items"][0]["evidence"] == []
    assert [event["eventType"] for event in waived.json()["data"]["auditTimeline"]] == [
        "manager_reassigned",
        "manager_waived",
    ]
    closed = service.close_session(identities["owner"], store_id=DB_STORE_A, session_id=session_id)
    assert closed.data.briefing_projection == "normal_summary"
