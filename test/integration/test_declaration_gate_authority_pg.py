"""HQ02 gate INSERT authority over real app-role PostgreSQL, with positive authors."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.bootstrap_standards import bootstrap_standards
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkGate, WorkPlan
from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

pytestmark = [pytest.mark.integration, pytest.mark.security]
_NOW = datetime(2026, 10, 1, tzinfo=UTC)


def _plan(tenant, store, actor="fixture", *, gates=()):
    return WorkPlan(
        tenant_id=tenant,
        store_id=store,
        template_id=str(uuid4()),
        version=1,
        operation_kind=f"gate-authority-{uuid4().hex[:8]}",
        effective_from=_NOW,
        timezone="Asia/Seoul",
        calendar_rule="daily",
        created_by=actor,
        items=(
            OperationItemDefinition(
                item_id="inspect",
                label="Inspect",
                required_role="staff",
                due_offset_minutes=0,
                severity_on_miss="warning",
                evidence_rule=OperationEvidenceRule((EvidenceKind.CHECK,), 1),
                privacy_class="internal",
                standard_text="Inspect the opening area",
            ),
        ),
        gates=gates,
    )


def _scoped_factory(factory, identity):
    def connect():
        conn = factory()
        GucTenantScope(
            identity.tenant_id, actor_id=identity.actor_id, actor_role=identity.role
        ).apply(conn)
        return conn

    return connect


def _insert_gate(conn, plan, *, tenant=None):
    gate_id = f"gate-{uuid4().hex}"
    conn.execute(
        "INSERT INTO work_plan_gates(tenant_id,template_id,template_version,"
        "gate_id,condition,on_violation) "
        "VALUES(%s,%s,%s,%s,'inspect_ready','warn')",
        (tenant or plan.tenant_id, plan.template_id, plan.version, gate_id),
    )
    return gate_id


@pytest.fixture
def gate_context(seed_tenants, pg_admin, admin_conn_factory):
    a, b = seed_tenants["tenant_a"], seed_tenants["tenant_b"]
    sa, sb = seed_tenants["store_a"], seed_tenants["store_b"]
    other_store = str(uuid4())
    pg_admin.execute("INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'A2')", (other_store, a))
    actors = {
        "owner": ProductIdentity(a, "gate-owner", "owner"),
        "hq": ProductIdentity(a, "gate-hq", "hq_admin"),
        "manager": ProductIdentity(a, "gate-manager", "store_manager", sa),
        "staff": ProductIdentity(a, "gate-staff", "staff", sa),
        "auditor": ProductIdentity(a, "gate-auditor", "auditor", sa),
        "inactive_hq": ProductIdentity(a, "gate-inactive", "hq_admin"),
        "claimed_hq": ProductIdentity(a, "gate-missing", "hq_admin"),
        "other_hq": ProductIdentity(b, "gate-other-hq", "hq_admin"),
    }
    for name, actor in actors.items():
        if name == "claimed_hq":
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
                "revoked" if name == "inactive_hq" else "active",
            ),
        )
    plans = {
        "brand": _plan(a, None),
        "store": _plan(a, sa),
        "other_store": _plan(a, other_store),
        "other_tenant": _plan(b, sb),
    }
    writer = PostgresStandardsWriter(admin_conn_factory)
    for plan in plans.values():
        writer.plant(plan)
    return {"actors": actors, "plans": plans, "tenant": a, "store": sa}


@pytest.mark.parametrize(
    ("actor_name", "scope"),
    [
        ("staff", "brand"),
        ("staff", "store"),
        ("auditor", "brand"),
        ("auditor", "store"),
        ("manager", "brand"),
        ("manager", "other_store"),
        ("inactive_hq", "brand"),
        ("claimed_hq", "store"),
    ],
)
def test_non_authors_cannot_append_gate_even_with_valid_parent_identity(
    gate_context, author_conn_factory, pg_admin, actor_name, scope
):
    actor, plan = gate_context["actors"][actor_name], gate_context["plans"][scope]
    if actor_name == "staff":
        distribution = str(uuid4())
        with pg_admin.transaction():
            pg_admin.execute(
                "INSERT INTO declaration_distributions(tenant_id,distribution_id,template_id,"
                "template_version,"
                "effective_from,in_flight_policy,distributed_by,notification_store_ids) "
                "VALUES(%s,%s,%s,1,%s,'keep','fixture',%s::uuid[])",
                (
                    plan.tenant_id,
                    distribution,
                    plan.template_id,
                    plan.effective_from,
                    [actor.store_id],
                ),
            )
            pg_admin.execute(
                "INSERT INTO declaration_distribution_targets(tenant_id,distribution_id,store_id) "
                "VALUES(%s,%s,%s)",
                (plan.tenant_id, distribution, actor.store_id),
            )
        with _scoped_factory(author_conn_factory, actor)() as conn:
            assert conn.execute(
                "SELECT 1 FROM operation_templates WHERE template_id=%s", (plan.template_id,)
            ).fetchone()
    with pytest.raises(InsufficientPrivilege) as denied:
        with _scoped_factory(author_conn_factory, actor)() as conn:
            _insert_gate(conn, plan)
    assert denied.value.sqlstate == "42501"
    assert pg_admin.execute("SELECT count(*) AS n FROM work_plan_gates").fetchone()["n"] == 0


@pytest.mark.parametrize(
    ("actor_name", "scope"),
    [
        ("owner", "brand"),
        ("owner", "store"),
        ("hq", "brand"),
        ("hq", "store"),
        ("manager", "store"),
    ],
)
def test_active_authors_can_add_gate_only_to_their_admitted_parent_scope(
    gate_context, app_conn_factory, pg_admin, actor_name, scope
):
    actor, plan = gate_context["actors"][actor_name], gate_context["plans"][scope]
    with _scoped_factory(app_conn_factory, actor)() as conn:
        gate_id = _insert_gate(conn, plan)
    assert (
        pg_admin.execute(
            "SELECT condition FROM work_plan_gates WHERE gate_id=%s", (gate_id,)
        ).fetchone()["condition"]
        == "inspect_ready"
    )


@pytest.mark.parametrize("spoof_child_tenant", [False, True])
def test_gate_parent_cannot_be_rebound_across_tenants(
    gate_context, app_conn_factory, pg_admin, spoof_child_tenant
):
    actor = gate_context["actors"]["hq"]
    foreign = gate_context["plans"]["other_tenant"]
    with pytest.raises(InsufficientPrivilege) as denied:
        with _scoped_factory(app_conn_factory, actor)() as conn:
            _insert_gate(conn, foreign, tenant=actor.tenant_id if spoof_child_tenant else None)
    assert denied.value.sqlstate == "42501"
    assert pg_admin.execute("SELECT count(*) AS n FROM work_plan_gates").fetchone()["n"] == 0


def test_membership_revocation_is_seen_by_the_next_insert(gate_context, app_conn_factory, pg_admin):
    actor, plan = gate_context["actors"]["hq"], gate_context["plans"]["brand"]
    with _scoped_factory(app_conn_factory, actor)() as conn:
        first = _insert_gate(conn, plan)
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (actor.tenant_id, actor.actor_id),
    )
    with pytest.raises(InsufficientPrivilege) as denied:
        with _scoped_factory(app_conn_factory, actor)() as conn:
            _insert_gate(conn, plan)
    assert denied.value.sqlstate == "42501"
    rows = pg_admin.execute("SELECT gate_id FROM work_plan_gates").fetchall()
    assert rows == [{"gate_id": first}]


@pytest.mark.parametrize(
    ("actor_name", "store_scoped"), [("owner", False), ("hq", False), ("manager", True)]
)
def test_real_work_plan_writer_retains_authorized_gate_round_trip(
    gate_context, app_conn_factory, actor_name, store_scoped
):
    actor = gate_context["actors"][actor_name]
    plan = _plan(
        actor.tenant_id,
        gate_context["store"] if store_scoped else None,
        actor.actor_id,
        gates=(WorkGate("ready", "inspect_ready", "warn"),),
    )
    factory = _scoped_factory(app_conn_factory, actor)
    assert PostgresStandardsWriter(factory).plant(plan) == ("inspect",)
    saved = PostgresWorkPlanRepository(factory).find_pinned(
        tenant_id=plan.tenant_id, declaration_ref=f"template:{plan.template_id}@1"
    )
    assert saved is not None and saved.content_sha256 == plan.content_sha256
    assert saved.gates == plan.gates


def test_approved_service_bootstrap_remains_available_without_human_membership(
    seed_tenants, pg_admin, admin_conn_factory
):
    writer = PostgresStandardsWriter(admin_conn_factory)
    gate_plan = _plan(
        seed_tenants["tenant_a"],
        seed_tenants["store_a"],
        "industry-defaults",
        gates=(WorkGate("ready", "inspect_ready", "warn"),),
    )
    assert writer.plant(gate_plan) == ("inspect",)
    planted = bootstrap_standards(
        tenant_id=seed_tenants["tenant_a"],
        store_id=seed_tenants["store_a"],
        industry="cafe",
        catalog=JsonIndustryDefaults(),
        writer=writer,
        at=_NOW,
    )
    assert planted
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM work_item_groundings WHERE kind='default'"
        ).fetchone()["n"]
        > 0
    )


@pytest.fixture(params=["app", "authenticated"])
def author_conn_factory(request, app_conn_factory, admin_conn_factory):
    """Exercise effective SQL roles; SET ROLE never changes the actor/membership claims."""
    if request.param == "app":
        return app_conn_factory

    def authenticated():
        conn = admin_conn_factory()
        conn.execute("SET LOCAL ROLE authenticated")
        assert conn.execute("SELECT current_user").fetchone()[0] == "authenticated"
        return conn

    return authenticated


def _insert_parent(conn, plan):
    conn.execute(
        "INSERT INTO operation_templates(tenant_id,store_id,template_id,version,operation_kind,"
        "effective_from,timezone,calendar_rule,content_sha256,created_by) "
        "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            plan.tenant_id,
            plan.store_id,
            plan.template_id,
            plan.version,
            plan.operation_kind,
            plan.effective_from,
            plan.timezone,
            plan.calendar_rule,
            plan.content_sha256,
            plan.created_by,
        ),
    )


def _insert_item(conn, plan, child_store, *, child_tenant=None):
    item_id = f"item-{uuid4().hex}"
    conn.execute(
        "INSERT INTO operation_template_items(tenant_id,store_id,template_id,template_version,"
        "item_id,label,required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
        "minimum_evidence_count,privacy_class) VALUES(%s,%s,%s,%s,%s,'Inspect','staff',0,"
        "'warning',ARRAY['check'],1,'internal')",
        (child_tenant or plan.tenant_id, child_store, plan.template_id, plan.version, item_id),
    )
    return item_id


@pytest.mark.parametrize(
    ("actor_name", "scope"),
    [
        ("manager", "brand"),
        ("manager", "other_store"),
        ("staff", "brand"),
        ("staff", "store"),
        ("auditor", "brand"),
        ("auditor", "store"),
        ("inactive_hq", "brand"),
        ("claimed_hq", "brand"),
    ],
)
def test_template_insert_requires_live_authority_for_its_scope(
    gate_context, author_conn_factory, actor_name, scope
):
    actor = gate_context["actors"][actor_name]
    store = gate_context["plans"][scope].store_id
    plan = _plan(actor.tenant_id, store, actor.actor_id)
    with pytest.raises(InsufficientPrivilege) as denied:
        with _scoped_factory(author_conn_factory, actor)() as conn:
            _insert_parent(conn, plan)
    assert denied.value.sqlstate == "42501"


@pytest.mark.parametrize(
    ("actor_name", "scope"),
    [
        ("owner", "brand"),
        ("owner", "store"),
        ("hq", "brand"),
        ("hq", "store"),
        ("manager", "store"),
    ],
)
def test_parent_scope_authors_can_create_complete_templates_in_both_sql_roles(
    gate_context, author_conn_factory, actor_name, scope
):
    actor = gate_context["actors"][actor_name]
    plan = _plan(
        actor.tenant_id,
        gate_context["plans"][scope].store_id,
        actor.actor_id,
        gates=(WorkGate("ready", "inspect_ready", "warn"),),
    )
    factory = _scoped_factory(author_conn_factory, actor)
    assert PostgresStandardsWriter(factory).plant(plan) == ("inspect",)
    saved = PostgresWorkPlanRepository(factory).find_pinned(
        tenant_id=plan.tenant_id, declaration_ref=f"template:{plan.template_id}@1"
    )
    assert saved is not None and saved.content_sha256 == plan.content_sha256


@pytest.mark.parametrize(
    ("actor_name", "parent_scope", "child_scope"),
    [
        ("manager", "brand", "brand"),
        ("manager", "brand", "store"),
        ("manager", "other_store", "store"),
        ("manager", "store", "brand"),
        ("hq", "brand", "store"),
        ("hq", "store", "brand"),
        ("staff", "store", "store"),
        ("auditor", "store", "store"),
        ("inactive_hq", "brand", "brand"),
        ("claimed_hq", "brand", "brand"),
    ],
)
def test_item_insert_uses_parent_authority_and_cannot_spoof_its_store(
    gate_context, author_conn_factory, pg_admin, actor_name, parent_scope, child_scope
):
    actor = gate_context["actors"][actor_name]
    parent = gate_context["plans"][parent_scope]
    child_store = gate_context["plans"][child_scope].store_id
    before = pg_admin.execute("SELECT count(*) AS n FROM operation_template_items").fetchone()["n"]
    with pytest.raises(InsufficientPrivilege) as denied:
        with _scoped_factory(author_conn_factory, actor)() as conn:
            _insert_item(conn, parent, child_store)
    assert denied.value.sqlstate == "42501"
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_template_items").fetchone()["n"]
        == before
    )


@pytest.mark.parametrize(
    ("actor_name", "scope"),
    [
        ("owner", "brand"),
        ("owner", "store"),
        ("hq", "brand"),
        ("hq", "store"),
        ("manager", "store"),
    ],
)
def test_legitimate_parent_authors_can_insert_matching_scope_items(
    gate_context, author_conn_factory, actor_name, scope
):
    actor = gate_context["actors"][actor_name]
    parent = gate_context["plans"][scope]
    with _scoped_factory(author_conn_factory, actor)() as conn:
        item = _insert_item(conn, parent, parent.store_id)
        assert conn.execute(
            "SELECT 1 FROM operation_template_items WHERE item_id=%s", (item,)
        ).fetchone()


@pytest.mark.parametrize("surface", ["template", "item", "gate"])
def test_child_and_template_writes_reject_other_tenant_in_both_sql_roles(
    gate_context, author_conn_factory, surface
):
    actor = gate_context["actors"]["hq"]
    foreign = gate_context["plans"]["other_tenant"]
    with pytest.raises(InsufficientPrivilege) as denied:
        with _scoped_factory(author_conn_factory, actor)() as conn:
            if surface == "template":
                _insert_parent(conn, _plan(foreign.tenant_id, foreign.store_id, actor.actor_id))
            elif surface == "item":
                _insert_item(conn, foreign, foreign.store_id)
            else:
                _insert_gate(conn, foreign)
    assert denied.value.sqlstate == "42501"


@pytest.mark.parametrize("surface", ["template", "item", "gate"])
def test_a_claimed_hq_role_stops_writing_after_membership_revocation(
    gate_context, author_conn_factory, pg_admin, surface
):
    actor = gate_context["actors"]["hq"]
    parent = gate_context["plans"]["brand"]
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (actor.tenant_id, actor.actor_id),
    )
    with pytest.raises(InsufficientPrivilege) as denied:
        with _scoped_factory(author_conn_factory, actor)() as conn:
            if surface == "template":
                _insert_parent(conn, _plan(actor.tenant_id, None, actor.actor_id))
            elif surface == "item":
                _insert_item(conn, parent, None)
            else:
                _insert_gate(conn, parent)
    assert denied.value.sqlstate == "42501"
