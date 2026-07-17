from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.operation_session import OperationKind
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    TemplateCreateBody,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.security

NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)


def test_operation_evidence_rls_subject_scope_and_db_completion_guard(
    seed_tenants, pg_admin, app_conn_factory
):
    tenant_a, store_a = seed_tenants["tenant_a"], seed_tenants["store_a"]
    tenant_b, store_b = seed_tenants["tenant_b"], seed_tenants["store_b"]
    owner, assigned, other = "f02-security-owner", "f02-assigned", "f02-other"
    for tenant_id, store_id, actor, role in (
        (tenant_a, store_a, owner, "owner"),
        (tenant_a, store_a, assigned, "staff"),
        (tenant_a, store_a, other, "staff"),
        (tenant_b, store_b, "f02-owner-b", "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor, store_id, role),
        )
    identity = ProductIdentity(tenant_a, owner, "owner", store_a)
    service = PostgresOperationSessionService(app_conn_factory, clock=lambda: NOW)
    service.create_template(
        identity,
        TemplateCreateBody.model_validate(
            {
                "storeId": store_a,
                "operationKind": "open",
                "effectiveFrom": NOW.isoformat(),
                "timezone": "Asia/Seoul",
                "calendarRule": "business-day",
                "items": [
                    {
                        "itemId": "safe-close",
                        "label": "안전 확인",
                        "requiredRole": "staff",
                        "dueOffsetMinutes": 0,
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
        ),
    )
    scheduled = service.schedule_session(
        identity,
        store_id=store_a,
        operation_kind=OperationKind.OPEN,
        business_date=date(2026, 7, 14),
        template_version=1,
        due_at=NOW + timedelta(hours=1),
        assignments=(("safe-close", assigned),),
    )
    session_id = scheduled.data.session_id
    service.open_session(identity, store_id=store_a, session_id=session_id)

    with app_conn_factory() as conn, conn.transaction():
        assert conn.execute("SELECT count(*) FROM operation_sessions").fetchone()[0] == 0
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_b, actor_id="f02-owner-b", actor_role="owner").apply(conn)
        assert conn.execute("SELECT count(*) FROM operation_sessions").fetchone()[0] == 0
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_a, actor_id=other, actor_role="staff").apply(conn)
        assert conn.execute("SELECT count(*) FROM operation_sessions").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM operation_session_items").fetchone()[0] == 0
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_a, actor_id=assigned, actor_role="staff").apply(conn)
        assert conn.execute("SELECT count(*) FROM operation_sessions").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM operation_session_items").fetchone()[0] == 1

    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_a, actor_id=assigned, actor_role="staff").apply(conn)
            for kind, suffix, digest in (
                ("photo", "photo", "a" * 64),
                ("acknowledgment", "ack", "b" * 64),
            ):
                conn.execute(
                    "INSERT INTO operation_item_evidence(evidence_id,tenant_id,store_id,"
                    "session_id,item_id,assignment_generation,evidence_ref,kind,submitted_by,"
                    "observed_at,received_at,content_sha256,retention_until,privacy_class) "
                    "VALUES (%s,%s,%s,%s,'safe-close',1,%s,%s,%s,%s,%s,%s,%s,'internal')",
                    (
                        str(uuid4()),
                        tenant_a,
                        store_a,
                        session_id,
                        f"evidence:{suffix}",
                        kind,
                        assigned,
                        NOW - timedelta(minutes=1),
                        NOW,
                        digest,
                        NOW + timedelta(days=30),
                    ),
                )
            conn.execute(
                "UPDATE operation_session_items SET status='done',submitted_at=%s "
                "WHERE tenant_id=%s AND store_id=%s AND session_id=%s AND item_id='safe-close'",
                (NOW, tenant_a, store_a, session_id),
            )

    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_a, actor_id=owner, actor_role="owner").apply(conn)
            conn.execute(
                "DELETE FROM operation_sessions WHERE tenant_id=%s AND session_id=%s",
                (tenant_a, session_id),
            )

    columns = {
        row["column_name"]
        for row in pg_admin.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name='operation_item_evidence'"
        ).fetchall()
    }
    assert {"evidence_ref", "content_sha256", "consent_ref", "retention_until"} <= columns
    assert not {"raw_content", "body", "image_bytes", "message_body"} & columns
