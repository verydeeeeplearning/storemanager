"""graph_runs.capability roundtrip — create/load가 capability를 운반한다 (PLAN_38 F-D-2 US-16).

DB-backed(State Plane). KP 불요. DB 미가용 시 graceful skip(STOREOS_REQUIRE_PG=1이면 fail).
"""

import uuid

import pytest
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_identity, make_policy

pytestmark = [pytest.mark.integration]


def test_capability_round_trips_via_create_and_load(seed_tenants, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    store = PostgresRunStateStore(app_conn_factory)
    run_id = str(uuid.uuid4())

    created = store.create(
        make_identity(tenant_id=tenant, run_id=run_id),
        make_policy(tenant_id=tenant),
        scope,
        capability="mon03",
    )
    assert created.capability == "mon03"

    loaded = store.load(run_id, scope)
    assert loaded.capability == "mon03"  # durable 행에서 재적재
    assert loaded.run_id == run_id


def test_capability_defaults_empty_when_absent(seed_tenants, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    store = PostgresRunStateStore(app_conn_factory)
    run_id = str(uuid.uuid4())

    store.create(
        make_identity(tenant_id=tenant, run_id=run_id),
        make_policy(tenant_id=tenant),
        scope,
    )  # capability 미지정 → NULL → ''
    assert store.load(run_id, scope).capability == ""
