"""Already running pre-position legacy sessions retain their authenticated author order."""

from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
    OperationKind,
    OperationTemplate,
)
from src.infrastructure.api.operation_sessions import PostgresOperationSessionService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_operation_session_close_assessment_pg import close, history, state
from test.integration.test_operation_session_close_assessment_pg import (
    closing_sessions as closing_sessions,
)
from test.integration.test_operation_session_declaration_pg import NOW, auth
from test.integration.test_operation_session_dependencies_pg import (
    dependency_sessions as dependency_sessions,
)
from test.integration.test_operation_session_dependencies_pg import submit

pytestmark = pytest.mark.integration


def legacy_session(conn_factory, *, tamper=None):
    template = OperationTemplate(
        template_id=str(uuid4()),
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        operation_kind=OperationKind.OPEN,
        version=1,
        effective_from=NOW,
        timezone="Asia/Seoul",
        calendar_rule="business-day",
        created_by="hq",
        items=tuple(
            OperationItemDefinition(
                item_id=item,
                label=item,
                required_role="staff",
                due_offset_minutes=0,
                severity_on_miss="warning",
                evidence_rule=OperationEvidenceRule((EvidenceKind.CHECK,), 1),
                privacy_class="internal",
            )
            for item in ["z-start", "a-finish"]
        ),
    )
    original = PostgresOperationSessionService._template_snapshot(template)
    snapshot = deepcopy(original)
    if tamper == "label":
        snapshot[0]["label"] = "다른 지시"
    elif tamper == "missing-item":
        snapshot.pop()
    elif tamper == "duplicate":
        snapshot[1] = deepcopy(snapshot[0])
    elif tamper == "wrong-order":
        snapshot.reverse()
    elif tamper == "missing-field":
        snapshot[0].pop("privacy_class")
    elif tamper == "unknown-field":
        snapshot[0]["new_authority"] = True
    elif tamper == "not-a-record":
        snapshot[0] = "invalid"
    sid = str(uuid4())
    with conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
        conn.execute(
            "INSERT INTO operation_templates(tenant_id,store_id,template_id,version,"
            "operation_kind,effective_from,timezone,calendar_rule,content_sha256,created_by) "
            "VALUES (%s,%s,%s,1,'open',%s,'Asia/Seoul','business-day',%s,'hq')",
            (DB_TENANT_A, DB_STORE_A, template.template_id, NOW, template.content_sha256),
        )
        for item in original:
            # Deliberately omit declaration_position: this is an actual old
            # nullable-position row, not a later mutation of an immutable item.
            conn.execute(
                "INSERT INTO operation_template_items(tenant_id,store_id,template_id,"
                "template_version,item_id,label,required_role,due_offset_minutes,severity_on_miss,"
                "allowed_evidence_kinds,minimum_evidence_count,acknowledgment_required,"
                "privacy_class) "
                "VALUES (%s,%s,%s,1,%s,%s,'staff',0,'warning',ARRAY['check'],1,false,'internal')",
                (DB_TENANT_A, DB_STORE_A, template.template_id, item["item_id"], item["label"]),
            )
        conn.execute(
            "INSERT INTO operation_sessions(tenant_id,store_id,session_id,operation_kind,"
            "business_date,template_id,template_version,template_sha256,template_snapshot,lifecycle,"
            "due_at,created_at,updated_at) "
            "VALUES (%s,%s,%s,'open',%s,%s,1,%s,%s,'scheduled',%s,%s,%s)",
            (
                DB_TENANT_A,
                DB_STORE_A,
                sid,
                NOW.date(),
                template.template_id,
                template.content_sha256,
                Jsonb(snapshot),
                NOW + timedelta(hours=1),
                NOW,
                NOW,
            ),
        )
        for item, actor in zip(original, ["staff-two", "staff-a"], strict=True):
            conn.execute(
                "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,"
                "label,required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
                "minimum_evidence_count,acknowledgment_required,privacy_class,assignee_id,status) "
                "VALUES (%s,%s,%s,%s,%s,'staff',0,'warning',ARRAY['check'],1,false,"
                "'internal',%s,'missing')",
                (DB_TENANT_A, DB_STORE_A, sid, item["item_id"], item["label"], actor),
            )
    return sid, template


def finish(client, sid, actor):
    opened = client.post(
        f"/v1/operations/sessions/{sid}/open", headers=auth(), params={"storeId": DB_STORE_A}
    )
    assert opened.status_code == 200, opened.text
    first = submit(client, sid, "z-start", actor="staff-two")
    assert first.status_code == 200, first.text
    second = submit(client, sid, "a-finish", actor=actor)
    assert second.status_code == 200, second.text
    return second.json()["data"]["version"]


@pytest.mark.parametrize("last_actor", ["manager", "staff-a"])
def test_complete_original_legacy_snapshot_recovers_author_order_for_close(
    closing_sessions, app_conn_factory, pg_admin, last_actor
):
    client, _ = closing_sessions
    sid, template = legacy_session(app_conn_factory)
    version = finish(client, sid, last_actor)
    before = state(pg_admin, sid)
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM operation_template_items "
            "WHERE template_id=%s AND declaration_position IS NULL",
            (template.template_id,),
        ).fetchone()["n"]
        == 2
    )
    histories = history(pg_admin, sid)
    response = close(client, sid)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["version"] == version + (2 if last_actor == "staff-a" else 1)
    after = state(pg_admin, sid)
    assert after["template_sha256"] == before["template_sha256"] == template.content_sha256
    assert after["template_snapshot"] == before["template_snapshot"]
    assert [item["item_id"] for item in after["template_snapshot"]] == ["z-start", "a-finish"]
    assert history(pg_admin, sid) == histories


@pytest.mark.parametrize(
    "tamper",
    [
        "label",
        "missing-item",
        "duplicate",
        "wrong-order",
        "missing-field",
        "unknown-field",
        "not-a-record",
    ],
)
def test_incomplete_or_changed_legacy_snapshot_does_not_override_the_pin(
    closing_sessions, app_conn_factory, pg_admin, tamper
):
    client, _ = closing_sessions
    sid, _ = legacy_session(app_conn_factory, tamper=tamper)
    finish(client, sid, "manager")
    before = state(pg_admin, sid)
    response = close(client, sid)
    assert response.status_code == 409, response.text
    assert state(pg_admin, sid) == before
