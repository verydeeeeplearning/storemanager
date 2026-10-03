"""Normalized event persistence with real current human/service authorization."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_events import (
    ManagerEvent,
    ManagerEventType,
    manager_source_event_id,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import CrossTenantAccess, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.infrastructure.persistence.manager_event_repository import PostgresManagerEventRepository
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.integration


@pytest.fixture
def event_env(seed_tenants, pg_admin, app_conn_factory):
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    actors = {}
    for role in ("owner", "hq_admin", "store_manager", "staff"):
        principal, member = str(uuid4()), str(uuid4())
        pg_admin.execute(
            "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,%s)", (principal, tenant, role)
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status,store_id) "
            "VALUES (%s,%s,%s,%s,'active',%s)",
            (
                member,
                tenant,
                principal,
                role,
                store if role in {"store_manager", "staff"} else None,
            ),
        )
        actors[role] = ManagerRepositoryActor(
            tenant, principal, "human", f"membership:{member}", datetime.now(UTC), 0
        )
    service_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO proactive_service_principals(tenant_id,principal_id,credential_version,"
        "revocation_epoch,change_reason_ref) VALUES (%s,%s,'event-v1',0,'operator:synthetic')",
        (tenant, service_id),
    )
    actors["service"] = ManagerRepositoryActor(
        tenant, service_id, "service", "proactive-credential:event-v1", datetime.now(UTC), 0
    )
    access = PostgresManagerRepositoryAccess(app_conn_factory)
    return dict(
        tenant=tenant,
        store=store,
        scope=ManagerWorkScope(tenant, store),
        actors=actors,
        access=access,
        repo=PostgresManagerEventRepository(
            access, retention_policy_ref="retention:synthetic-events", retention_seconds=3600
        ),
        admin=pg_admin,
        app=app_conn_factory,
        seeds=seed_tenants,
    )


def event(env, **changes):
    now = datetime.now(UTC)
    values = dict(
        event_id=str(uuid4()),
        scope=env["scope"],
        source="finance.menu_costs",
        source_event_id="menu-cost:synthetic:v1",
        event_type=ManagerEventType.SOURCE_FACT_CHANGED,
        schema_version=1,
        aggregate_ref="source:menu-cost:synthetic",
        aggregate_version=1,
        causation_id="command:synthetic-one",
        correlation_ref="work:margin-synthetic",
        actor_kind="provider",
        actor_ref="origin:external-source",
        payload_ref="source:cost-row-v1",
        payload_hash="a" * 64,
        evidence_refs=("evidence:cost-row-v1",),
        occurred_at=now,
        observed_at=now,
    )
    values.update(changes)
    return ManagerEvent(**values)


def test_current_owner_appends_and_fresh_repository_reads_original_source_event(event_env):
    env = event_env
    original = event(env)
    assert env["repo"].append(original, actor=env["actors"]["owner"]) == original
    fresh = PostgresManagerEventRepository(
        PostgresManagerRepositoryAccess(env["app"]),
        retention_policy_ref="retention:synthetic-events",
        retention_seconds=3600,
    )
    assert (
        fresh.find_source(
            original.source,
            original.source_event_id,
            scope=env["scope"],
            actor=env["actors"]["owner"],
        )
        == original
    )
    row = env["admin"].execute("SELECT * FROM agent_manager_events").fetchone()
    assert row["actor_ref"] == original.actor_ref
    assert row["recorded_by"] == env["actors"]["owner"].principal_id


def test_transport_redelivery_keeps_original_identity_and_observed_at(event_env):
    env = event_env
    original = event(env)
    received = replace(
        original, event_id=str(uuid4()), observed_at=original.observed_at + timedelta(seconds=1)
    )
    assert env["repo"].append(original, actor=env["actors"]["owner"]) == original
    assert env["repo"].append(received, actor=env["actors"]["service"]) == original
    assert (
        env["admin"].execute("SELECT count(*) AS n FROM agent_manager_events").fetchone()["n"] == 1
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"payload_hash": "b" * 64},
        {"aggregate_version": 2},
        {"actor_ref": "origin:changed"},
        {"event_type": ManagerEventType.SOURCE_REPLY_RECEIVED},
        {"policy_ref": "policy:changed"},
    ],
)
def test_conflicting_source_redelivery_is_rejected_without_overwrite(event_env, changes):
    env = event_env
    original = event(env)
    env["repo"].append(original, actor=env["actors"]["owner"])
    with pytest.raises(ManagerContractConflict):
        env["repo"].append(replace(original, **changes), actor=env["actors"]["owner"])
    assert (
        env["repo"].find_source(
            original.source,
            original.source_event_id,
            scope=env["scope"],
            actor=env["actors"]["owner"],
        )
        == original
    )


def test_two_source_deliveries_commit_one_original(event_env):
    env = event_env
    original = event(env)
    other = replace(
        original, event_id=str(uuid4()), observed_at=original.observed_at + timedelta(seconds=1)
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda value: env["repo"].append(value, actor=env["actors"]["owner"]),
                (original, other),
            )
        )
    assert results[0] == results[1]
    assert (
        env["admin"].execute("SELECT count(*) AS n FROM agent_manager_events").fetchone()["n"] == 1
    )


def test_revocation_is_rechecked_before_replay_and_read(event_env):
    env = event_env
    original = event(env)
    actor = env["actors"]["owner"]
    env["repo"].append(original, actor=actor)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (actor.principal_id,)
    )
    with pytest.raises(PermissionDenied):
        env["repo"].append(original, actor=actor)
    with pytest.raises(PermissionDenied):
        env["repo"].find_source(
            original.source, original.source_event_id, scope=env["scope"], actor=actor
        )


def test_service_rotation_and_revocation_fence_old_credentials(event_env):
    env = event_env
    original = event(env)
    actor = env["actors"]["service"]
    env["repo"].append(original, actor=actor)
    env["admin"].execute(
        "UPDATE proactive_service_principals SET credential_version='event-v2',"
        "revocation_epoch=1,change_reason_ref='operator:rotate' WHERE tenant_id=%s",
        (env["tenant"],),
    )
    with pytest.raises(PermissionDenied):
        env["repo"].append(original, actor=actor)
    current = replace(actor, authorization_ref="proactive-credential:event-v2", revocation_epoch=1)
    assert env["repo"].append(original, actor=current) == original
    env["admin"].execute(
        "UPDATE proactive_service_principals SET active=false,revocation_epoch=2,"
        "change_reason_ref='operator:revoke' WHERE tenant_id=%s",
        (env["tenant"],),
    )
    with pytest.raises(PermissionDenied):
        env["repo"].append(original, actor=current)


def test_event_origin_does_not_authorize_staff_or_forged_membership(event_env):
    env = event_env
    original = event(env, actor_kind="product_user", actor_ref=env["actors"]["owner"].principal_id)
    with pytest.raises(PermissionDenied):
        env["repo"].append(original, actor=env["actors"]["staff"])
    forged = replace(
        env["actors"]["owner"], authorization_ref=env["actors"]["hq_admin"].authorization_ref
    )
    with pytest.raises(PermissionDenied):
        env["repo"].append(original, actor=forged)


def test_human_cannot_impersonate_the_service_principal(event_env):
    env = event_env
    forged = replace(env["actors"]["service"], principal_id=env["actors"]["owner"].principal_id)
    with pytest.raises(PermissionDenied):
        env["repo"].append(event(env), actor=forged)


def test_store_manager_cannot_append_tenant_wide_or_other_store_event(event_env):
    env = event_env
    actor = env["actors"]["store_manager"]
    env["repo"].append(event(env), actor=actor)
    with pytest.raises(PermissionDenied):
        env["repo"].append(event(env, scope=ManagerWorkScope(env["tenant"])), actor=actor)
    other_store = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'other')", (other_store, env["tenant"])
    )
    with pytest.raises(PermissionDenied):
        env["repo"].append(
            event(env, scope=ManagerWorkScope(env["tenant"], other_store)), actor=actor
        )


def test_actor_scope_and_source_scope_cannot_cross_tenants(event_env):
    env = event_env
    with pytest.raises(CrossTenantAccess):
        env["repo"].append(
            event(env, scope=ManagerWorkScope(env["seeds"]["tenant_b"], env["seeds"]["store_b"])),
            actor=env["actors"]["owner"],
        )


def test_authenticated_resolvers_derive_current_membership_and_service_refs(event_env):
    env = event_env
    owner = env["actors"]["owner"]
    resolved = env["access"].resolve_human(
        ProductIdentity(env["tenant"], owner.principal_id, "owner"), scope=env["scope"]
    )
    assert resolved.principal_id == owner.principal_id
    assert resolved.authorization_ref == owner.authorization_ref
    service = env["access"].resolve_service(env["tenant"])
    assert service.principal_id == env["actors"]["service"].principal_id
    assert service.authorization_ref == "proactive-credential:event-v1"


def test_raw_app_rls_requires_current_bound_manager_actor_context(event_env):
    env = event_env
    original = event(env)
    env["repo"].append(original, actor=env["actors"]["owner"])
    with env["app"]() as conn:
        GucTenantScope(env["tenant"]).apply(conn)
        assert conn.execute("SELECT * FROM agent_manager_events").fetchall() == []
    with env["access"].session(env["scope"], env["actors"]["owner"]) as cur:
        assert len(cur.execute("SELECT * FROM agent_manager_events").fetchall()) == 1
        with pytest.raises(InsufficientPrivilege):
            cur.execute("UPDATE agent_manager_events SET payload_hash=%s", ("b" * 64,))


def test_expired_event_metadata_is_hidden_and_replay_cannot_extend_its_retention(event_env):
    env = event_env
    short = PostgresManagerEventRepository(
        env["access"], retention_policy_ref="retention:short-test", retention_seconds=1
    )
    original = event(env)
    short.append(original, actor=env["actors"]["owner"])
    sleep(1.1)
    assert (
        short.find_source(
            original.source,
            original.source_event_id,
            scope=env["scope"],
            actor=env["actors"]["owner"],
        )
        is None
    )
    with pytest.raises(ManagerContractConflict):
        env["repo"].append(original, actor=env["actors"]["owner"])
    row = env["admin"].execute("SELECT retention_policy_ref FROM agent_manager_events").fetchone()
    assert row["retention_policy_ref"] == "retention:short-test"


def test_known_event_id_cannot_be_rebound_to_another_source_identity(event_env):
    env = event_env
    original = event(env)
    env["repo"].append(original, actor=env["actors"]["owner"])
    with pytest.raises(ManagerContractConflict):
        env["repo"].append(
            replace(original, source_event_id="another-source-key"), actor=env["actors"]["owner"]
        )


def test_membership_scope_change_is_rechecked_before_same_event_replay(event_env):
    env = event_env
    original = event(env)
    actor = env["actors"]["store_manager"]
    env["repo"].append(original, actor=actor)
    other_store = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'other')", (other_store, env["tenant"])
    )
    env["admin"].execute(
        "UPDATE tenant_memberships SET store_id=%s WHERE user_id=%s",
        (other_store, actor.principal_id),
    )
    with pytest.raises(PermissionDenied):
        env["repo"].append(original, actor=actor)


def test_same_natural_source_row_in_two_stores_is_distinct_with_canonical_source_identity(
    event_env,
):
    env = event_env
    other_store = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'other')", (other_store, env["tenant"])
    )
    for store in (env["store"], other_store):
        scope = ManagerWorkScope(env["tenant"], store)
        key = manager_source_event_id(
            scope=scope,
            source="finance.menu_costs",
            business_date=date(2026, 10, 3),
            source_row_ref="menu-cost:natural-row-1",
            source_version=2,
            event_type=ManagerEventType.SOURCE_FACT_CHANGED,
        )
        item = event(env, scope=scope, source_event_id=key)
        assert env["repo"].append(item, actor=env["actors"]["owner"]) == item
    assert (
        env["admin"].execute("SELECT count(*) AS n FROM agent_manager_events").fetchone()["n"] == 2
    )
