"""Gate contents follow their exact parent declaration's live read authority."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg import sql
from psycopg.rows import dict_row
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkGate, WorkPlan
from src.infrastructure.persistence.declaration_distributions import (
    PostgresDeclarationDistributions,
)
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

from test.conftest import DB_STORE_A, DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration, pytest.mark.security]
STORE_A2 = "aaaaaaaa-2222-4444-8888-aaaaaaaaaaaa"


def _plan(tenant, store, name):
    return WorkPlan(
        tenant_id=tenant,
        store_id=store,
        template_id=str(uuid4()),
        version=1,
        operation_kind=name,
        effective_from=datetime(2026, 10, 1, tzinfo=UTC),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        created_by="gate-visibility-bootstrap",
        items=(
            OperationItemDefinition(
                item_id="inspect",
                label="Inspect the declared scope",
                required_role="staff",
                due_offset_minutes=0,
                severity_on_miss="warning",
                evidence_rule=OperationEvidenceRule((EvidenceKind.CHECK,), 1),
                privacy_class="internal",
            ),
        ),
        gates=(WorkGate("gate", f"condition for {name}", "warn"),),
    )


@pytest.fixture
def visibility(seed_tenants, pg_admin, admin_conn_factory):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'A2')", (STORE_A2, DB_TENANT_A)
    )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, "visibility-owner", "owner"),
        "hq": ProductIdentity(DB_TENANT_A, "visibility-hq", "hq_admin"),
        "manager": ProductIdentity(DB_TENANT_A, "visibility-manager", "store_manager", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, "visibility-auditor", "auditor", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, "visibility-staff", "staff", DB_STORE_A),
        "staff2": ProductIdentity(DB_TENANT_A, "visibility-staff2", "staff", STORE_A2),
        "revoked": ProductIdentity(DB_TENANT_A, "visibility-revoked", "staff", DB_STORE_A),
        "absent": ProductIdentity(DB_TENANT_A, "visibility-absent", "hq_admin"),
        "wrong_role": ProductIdentity(DB_TENANT_A, "visibility-staff", "hq_admin"),
        "foreign_hq": ProductIdentity(DB_TENANT_B, "visibility-foreign-hq", "hq_admin"),
    }
    for name, actor in identities.items():
        if name in {"absent", "wrong_role"}:
            continue
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES(%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                actor.tenant_id,
                actor.actor_id,
                actor.store_id,
                actor.role,
                "revoked" if name == "revoked" else "active",
            ),
        )
    plans = {
        "brand_notice": _plan(DB_TENANT_A, None, "brand-notice"),
        "brand_quiet": _plan(DB_TENANT_A, None, "brand-quiet"),
        "own_notice": _plan(DB_TENANT_A, DB_STORE_A, "own-notice"),
        "own_quiet": _plan(DB_TENANT_A, DB_STORE_A, "own-quiet"),
        "other_notice": _plan(DB_TENANT_A, STORE_A2, "other-notice"),
        "cross_notice": _plan(DB_TENANT_A, STORE_A2, "cross-notice"),
        "foreign": _plan(DB_TENANT_B, None, "foreign-brand"),
    }
    plans["brand_v2"] = replace(
        plans["brand_notice"],
        version=2,
        effective_from=plans["brand_notice"].effective_from + timedelta(days=1),
        gates=(WorkGate("gate-v2", "v2 is not yet notified", "warn"),),
    )
    writer = PostgresStandardsWriter(admin_conn_factory)
    distributions = PostgresDeclarationDistributions(admin_conn_factory)
    for plan in plans.values():
        writer.plant(plan)
    for name, store in (
        ("brand_notice", DB_STORE_A),
        ("own_notice", DB_STORE_A),
        ("other_notice", STORE_A2),
        ("cross_notice", DB_STORE_A),
    ):
        plan = plans[name]
        distributions.record(
            tenant_id=plan.tenant_id,
            distribution_id=str(uuid4()),
            template_id=plan.template_id,
            template_version=plan.version,
            effective_from=plan.effective_from,
            in_flight_policy="keep",
            distributed_by="bootstrap",
            target_store_ids=(store,),
        )
    return identities, plans


@pytest.fixture(params=["app", "authenticated"])
def reader_factory(request, admin_conn_factory):
    def connect(actor=None, tenant=None):
        conn = admin_conn_factory()
        conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(request.param)))
        if actor is not None:
            GucTenantScope(actor.tenant_id, actor_id=actor.actor_id, actor_role=actor.role).apply(
                conn
            )
        elif tenant is not None:
            GucTenantScope(tenant).apply(conn)
        return conn

    return connect


@pytest.mark.parametrize(
    "name",
    [
        "owner",
        "hq",
        "manager",
        "auditor",
        "staff",
        "staff2",
        "revoked",
        "absent",
        "wrong_role",
        "foreign_hq",
    ],
)
def test_gate_visibility_equals_exact_parent_visibility_and_preserves_body_hash(
    visibility, reader_factory, name
):
    identities, plans = visibility
    expected_names = {
        "owner": set(plans) - {"foreign"},
        "hq": set(plans) - {"foreign"},
        "manager": {"brand_notice", "brand_quiet", "brand_v2", "own_notice", "own_quiet"},
        "auditor": {"brand_notice", "brand_quiet", "brand_v2", "own_notice", "own_quiet"},
        "staff": {"brand_notice", "own_notice"},
        "staff2": {"other_notice"},
        "revoked": set(),
        "absent": set(),
        "wrong_role": set(),
        "foreign_hq": {"foreign"},
    }[name]
    expected = {(plans[key].template_id, plans[key].version) for key in expected_names}
    with reader_factory(identities[name]) as conn:
        parents = set(
            conn.execute("SELECT template_id::text,version FROM operation_templates").fetchall()
        )
        assert parents == expected, "parent visibility positive/negative premise changed"
        gates = set(
            conn.execute(
                "SELECT template_id::text,template_version FROM work_plan_gates"
            ).fetchall()
        )
        assert gates == expected, "a gate exposed a parent/version the actor cannot read"
        with conn.cursor(row_factory=dict_row) as cur:
            for key in expected_names:
                plan = plans[key]
                loaded = PostgresWorkPlanRepository.find_pinned_in_transaction(
                    cur,
                    tenant_id=plan.tenant_id,
                    declaration_ref=f"template:{plan.template_id}@{plan.version}",
                )
                assert loaded == plan
                assert loaded.content_sha256 == plan.content_sha256


@pytest.mark.parametrize("tenant", [None, DB_TENANT_A])
def test_absent_actor_authority_cannot_read_gates(visibility, reader_factory, tenant):
    with reader_factory(tenant=tenant) as conn:
        assert conn.execute("SELECT template_id FROM operation_templates").fetchall() == []
        assert conn.execute("SELECT gate_id FROM work_plan_gates").fetchall() == []


def test_explicit_non_superuser_service_bootstrap_keeps_write_and_readback(
    visibility, pg_admin, admin_conn_factory
):
    role = "gate_read_service_" + uuid4().hex
    pg_admin.execute(
        sql.SQL("CREATE ROLE {} NOLOGIN NOSUPERUSER BYPASSRLS").format(sql.Identifier(role))
    )
    try:
        pg_admin.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public,app TO {}").format(sql.Identifier(role))
        )
        pg_admin.execute(
            sql.SQL(
                "GRANT SELECT,INSERT ON operation_templates,"
                "operation_template_items,work_plan_gates TO {}"
            ).format(sql.Identifier(role))
        )

        pg_admin.execute(
            sql.SQL("GRANT SELECT ON declaration_distributions TO {}").format(sql.Identifier(role))
        )

        def connect():
            conn = admin_conn_factory()
            conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
            return conn

        plan = _plan(DB_TENANT_B, None, "explicit-service-bootstrap")
        assert PostgresStandardsWriter(connect).plant(plan) == ("inspect",)
        loaded = PostgresWorkPlanRepository(connect).find_pinned(
            tenant_id=plan.tenant_id, declaration_ref=f"template:{plan.template_id}@1"
        )
        assert loaded == plan
        with connect() as conn:
            assert len(conn.execute("SELECT gate_id FROM work_plan_gates").fetchall()) == 9
    finally:
        pg_admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
        pg_admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
