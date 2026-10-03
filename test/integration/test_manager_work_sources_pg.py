"""Canonical store-scoped sources, not fabricated observations or human writes."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.builders import make_identity
from test.conftest import DB_TENANT_A, DB_TENANT_B
from test.integration.test_margin_peer_baseline_pg import _seed_store

pytestmark = pytest.mark.integration


@pytest.fixture
def work_sources(pg_admin, app_conn_factory):
    store, other, actor = str(uuid4()), str(uuid4()), str(uuid4())
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    for tenant in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant),
        )
    _seed_store(pg_admin, store_id=store, tenant_id=DB_TENANT_A, unit_cost=3000)
    _seed_store(pg_admin, store_id=other, tenant_id=DB_TENANT_B, unit_cost=9000)
    member = str(uuid4())
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (member, DB_TENANT_A, actor, store),
    )
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        store_id=store,
        actor_id=actor,
        caller_actor_id=actor,
        actor_role="owner",
        authority_context={"manager_feature_id": "F05", "manager_business_date": "2026-07-14"},
    )
    reader = PostgresManagerWorkSources(app_conn_factory, expected_grant_sources=("bizinfo",))
    return reader, identity, GucTenantScope(DB_TENANT_A), member, other


def test_margin_uses_the_existing_finance_projection_without_writing_observations(
    work_sources, pg_admin
):
    reader, identity, scope, _, _ = work_sources
    result = reader.read(identity, scope)
    assert result["feature_id"] == "F05" and result["business_capability_ref"] == "mon02"
    assert result["data"]["direct_cost_margin_rate"] == pytest.approx(0.7)
    assert result["data"]["total_sales_krw"] == 100000
    assert pg_admin.execute("SELECT count(*) FROM margin_snapshots").fetchone()["count"] == 0


def test_missing_margin_cost_is_unknown_not_a_zero_margin(work_sources, pg_admin):
    reader, identity, scope, _, _ = work_sources
    pg_admin.execute("DELETE FROM menu_costs WHERE tenant_id=%s", (DB_TENANT_A,))
    result = reader.read(identity, scope)
    assert result["data"]["direct_cost_margin_rate"] is None
    assert result["coverage"] != "complete"


def test_margin_freshness_and_watermarks_are_not_lost_when_totals_stay_equal(
    work_sources, pg_admin
):
    reader, identity, scope, _, _ = work_sources
    stale = reader.observe(identity, scope)
    assert stale.signals["coverage"] == "stale"
    for table, field in (("sales", "ingested_at"), ("menu_costs", "created_at")):
        pg_admin.execute(f"UPDATE {table} SET {field}=now() WHERE tenant_id=%s", (DB_TENANT_A,))
    fresh = reader.observe(identity, scope)
    assert fresh.signals["coverage"] == "complete"
    assert fresh.summary_ref != stale.summary_ref
    data = reader.read(identity, scope)["data"]
    assert data["direct_cost_margin_rate"] == pytest.approx(0.7)
    assert all(item["watermark"] and item["observed_at"] for item in data["source_evidence"])


def test_missing_period_does_not_silently_read_today(work_sources):
    reader, identity, scope, _, _ = work_sources
    result = reader.read(replace(identity, authority_context={"manager_feature_id": "F05"}), scope)
    assert result["coverage"] == "unknown" and result["missing_inputs"] == ["input:date"]


@pytest.mark.security
def test_current_revocation_and_wrong_store_cannot_read_business_data(work_sources, pg_admin):
    reader, identity, scope, member, other = work_sources
    with pytest.raises(PermissionDenied):
        reader.read(replace(identity, store_id=other), scope)
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE id=%s", (member,))
    with pytest.raises(PermissionDenied):
        reader.read(identity, scope)


def test_source_gap_is_not_reported_as_no_grants(work_sources, pg_admin):
    reader, identity, scope, _, _ = work_sources
    identity = replace(identity, authority_context={"manager_feature_id": "F06"})
    absent = reader.read(identity, scope)
    assert (
        absent["coverage"] == "unknown" and absent["data"]["eligibility_status"] == "not_evaluated"
    )
    pg_admin.execute(
        "INSERT INTO watch_source_health(source_id,last_success_at) VALUES ('bizinfo',%s)",
        (datetime.now(UTC) - timedelta(days=3),),
    )
    stale = reader.read(identity, scope)
    assert stale["coverage"] == "stale"
    pg_admin.execute(
        "UPDATE watch_source_health SET last_success_at=now() WHERE source_id='bizinfo'"
    )
    fresh = reader.read(identity, scope)
    assert fresh["coverage"] == "complete"
    assert fresh["data"]["catalog_count"] == 0


def test_staffing_uses_versioned_cycle_metadata_without_employee_identity(work_sources, pg_admin):
    reader, identity, scope, _, _ = work_sources
    cycle = str(uuid4())
    pg_admin.execute(
        "INSERT INTO schedule_cycles(id,tenant_id,store_id,week_start,timezone,"
        "idempotency_key,created_by) "
        "VALUES (%s,%s,%s,%s,'Asia/Seoul','source-cycle',%s)",
        (cycle, DB_TENANT_A, identity.store_id, date(2026, 7, 13), identity.actor_id),
    )
    result = reader.read(
        replace(
            identity,
            authority_context={"manager_feature_id": "F03", "manager_business_date": "2026-07-14"},
        ),
        scope,
    )
    assert result["data"]["cycle_ref"] == f"state:schedule_cycles:{cycle}"
    assert result["data"]["current_draft_version"] == 0
    assert result["coverage"] == "partial"
    assert "staff_id" not in str(result) and "candidate_order" not in str(result)
