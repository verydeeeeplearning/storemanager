from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.incidents import intake_manual_incident
from src.domain.entities.incident import IncidentType
from src.infrastructure.persistence.incident_repository import PostgresIncidentRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.security


def _incident(tenant_id: str, store_id: str):
    now = datetime(2026, 7, 14, tzinfo=UTC)
    return intake_manual_incident(
        incident_id=str(uuid4()),
        tenant_id=tenant_id,
        store_id=store_id,
        incident_type=IncidentType.FACILITY_ISSUE_REPORTED,
        current_danger=None,
        major_operational_impact=False,
        declared_by="staff:1",
        source_ref=f"report:{uuid4()}",
        redacted_summary_ref=f"redacted:{uuid4()}",
        started_at=now,
        next_check_at=now + timedelta(minutes=15),
        facts=(),
        reported_event_ref=f"event:{uuid4()}",
        runbook=None,
    )


def test_incident_rls_fails_closed_and_history_cannot_be_rewritten(seed_tenants, app_conn_factory):
    tenant_a, store_a = seed_tenants["tenant_a"], seed_tenants["store_a"]
    tenant_b, store_b = seed_tenants["tenant_b"], seed_tenants["store_b"]
    repo = PostgresIncidentRepository(app_conn_factory)
    stored = repo.create(_incident(tenant_a, store_a), GucTenantScope(tenant_a), store_id=store_a)

    # 🔒 양성 대조 — 주인은 **읽을 수 있다**. 이것이 없으면 `load` 가 언제나 KeyError 인
    #    구현도, 행을 아무에게도 안 보여 주는 RLS 도 아래 격리 단언을 통과한다. 그러면
    #    `count(*) == 0` 이 *"RLS 가 가렸다"* 인지 *"애초에 안 써졌다"* 인지 구별되지 않는다.
    owned = repo.load(stored.incident_id, GucTenantScope(tenant_a), store_id=store_a)
    assert owned.incident_id == stored.incident_id

    with pytest.raises(KeyError):
        repo.load(stored.incident_id, GucTenantScope(tenant_b), store_id=store_b)
    with app_conn_factory() as conn, conn.transaction():
        assert conn.execute("SELECT count(*) FROM incidents").fetchone()[0] == 0
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_a).apply(conn)
            conn.execute(
                "DELETE FROM incident_events WHERE tenant_id=%s AND incident_id=%s",
                (tenant_a, stored.incident_id),
            )
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_a).apply(conn)
            conn.execute(
                "INSERT INTO incident_runbook_versions(tenant_id,runbook_id,version,"
                "incident_type,severity_min,severity_max,step_codes,forbidden_actions,"
                "review_signature_ref,reviewed_by,effective_from,expires_at) "
                "VALUES (%s,%s,1,'facility_issue_reported',0,3,ARRAY['check'],"
                "ARRAY['external_contact'],'review:fake','agent',now(),now()+interval '1 day')",
                (tenant_a, str(uuid4())),
            )
