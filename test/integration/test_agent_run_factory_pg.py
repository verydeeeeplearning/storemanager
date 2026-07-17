from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import jwt
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.api.agent_runs import PostgresAgentRunService
from src.infrastructure.api.main import create_app
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration]

_OWNER_A = "owner-a"
_MANAGER_A = "manager-a"
_HQ_A = "hq-a"
_STAFF_A = "staff-a"
_STALE_A = "stale-a"
_OWNER_B = "owner-b"


def _bundle() -> dict[str, str]:
    return {
        "graph_version": "graph-v1",
        "executable_digest": "sha256:" + ("1" * 64),
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }


def _seed_runtime(pg_admin, *, tenant_id: str, store_id: str) -> None:
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant_id, '["z-ai/glm-5.2"]', '["draft_grant_match"]'),
    )
    pg_admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,'mon03','known-v1',"
        "'known_good',100,%s,'z-ai/glm-5.2')",
        (tenant_id, Jsonb(_bundle())),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (gen_random_uuid(),%s,%s,%s,'owner','active')",
        (tenant_id, _OWNER_A, store_id),
    )


def _artifact_resolver(*, model_name: str = "z-ai/glm-5.2") -> RuntimeArtifactResolver:
    bundle = _bundle()
    return RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(
            {
                "schema_version": 2,
                "deployment_id": "test-run-factory",
                "artifacts": [
                    {
                        "artifact_ref": "known-v1",
                        "capability": "mon03",
                        "model_name": model_name,
                        **bundle,
                    }
                ],
            }
        )
    )


def _factory(
    app_conn_factory, *, artifact_resolver: RuntimeArtifactResolver | None = None
) -> PostgresAgentRunFactory:
    provider = PostgresPolicyProvider(app_conn_factory, registry=StaticToolRegistry())
    return PostgresAgentRunFactory(
        app_conn_factory,
        policy_provider=provider,
        artifact_resolver=artifact_resolver,
    )


def test_new_agent_run_atomically_freezes_tenant_policy_and_runtime_variant(
    seed_tenants, pg_admin, app_conn_factory
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _seed_runtime(pg_admin, tenant_id=tenant_id, store_id=store_id)
    factory = _factory(app_conn_factory)

    first = factory.create(
        tenant_id=tenant_id,
        store_id=store_id,
        actor_id=_OWNER_A,
        actor_role="owner",
        session_id="session-1",
        capability="mon03",
        idempotency_key="agent-request-1",
        salt_version="routing-v1",
    )
    replay = factory.create(
        tenant_id=tenant_id,
        store_id=store_id,
        actor_id=_OWNER_A,
        actor_role="owner",
        session_id="session-1",
        capability="mon03",
        idempotency_key="agent-request-1",
        salt_version="routing-v2",
    )

    assert first.created is True and replay.created is False
    assert first.run_id == replay.run_id
    assert (first.assignment, first.variant_ref, first.model_name) == (
        "baseline",
        "known-v1",
        "z-ai/glm-5.2",
    )
    row = pg_admin.execute(
        "SELECT r.runtime_identity,r.policy_snapshot,a.selected_variant "
        "FROM graph_runs r JOIN runtime_canary_assignments a USING (tenant_id,run_id) "
        "WHERE r.run_id=%s",
        (first.run_id,),
    ).fetchone()
    assert row["runtime_identity"]["model_name"] == "z-ai/glm-5.2"
    assert row["policy_snapshot"]["allowed_tools"] == {"draft_grant_match": "R2"}
    assert row["selected_variant"]["variant_ref"] == "known-v1"

    with pytest.raises(InvalidValue, match="different authority"):
        factory.create(
            tenant_id=tenant_id,
            store_id=store_id,
            actor_id=_OWNER_A,
            actor_role="owner",
            session_id="session-1",
            capability="exe01",
            idempotency_key="agent-request-1",
            salt_version="routing-v3",
        )


def test_new_run_rejects_database_bundle_absent_from_deployment_before_insert(
    seed_tenants, pg_admin, app_conn_factory
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _seed_runtime(pg_admin, tenant_id=tenant_id, store_id=store_id)
    factory = _factory(
        app_conn_factory,
        artifact_resolver=_artifact_resolver(model_name="z-ai/deployment-only-model"),
    )

    with pytest.raises(VersionUnavailable):
        factory.create(
            tenant_id=tenant_id,
            store_id=store_id,
            actor_id=_OWNER_A,
            actor_role="owner",
            session_id="session-stale",
            capability="mon03",
            idempotency_key="agent-request-stale",
            salt_version="routing-v1",
        )

    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM graph_runs WHERE tenant_id=%s",
            (tenant_id,),
        ).fetchone()["n"]
        == 0
    )


def test_same_idempotency_key_is_serialized_to_one_frozen_run(
    seed_tenants, pg_admin, app_conn_factory
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _seed_runtime(pg_admin, tenant_id=tenant_id, store_id=store_id)
    factory = _factory(app_conn_factory)
    workers = 8
    barrier = Barrier(workers)

    def create(index: int):
        barrier.wait(timeout=10)
        return factory.create(
            tenant_id=tenant_id,
            store_id=store_id,
            actor_id=_OWNER_A,
            actor_role="owner",
            session_id="session-concurrent",
            capability="mon03",
            idempotency_key="agent-request-concurrent",
            salt_version=f"routing-v{index}",
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(create, range(workers)))

    assert len({result.run_id for result in results}) == 1
    assert (
        len({(result.assignment, result.variant_ref, result.model_name) for result in results}) == 1
    )
    assert sum(result.created for result in results) == 1
    run_id = results[0].run_id
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        ).fetchone()["n"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM runtime_canary_assignments WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        ).fetchone()["n"]
        == 1
    )


@pytest.fixture
def agent_run_client(seed_tenants, pg_admin, app_conn_factory):
    _seed_runtime(pg_admin, tenant_id=DB_TENANT_A, store_id=DB_STORE_A)
    for user_id, store_id, role, status in (
        (_MANAGER_A, DB_STORE_A, "store_manager", "active"),
        (_HQ_A, None, "hq_admin", "active"),
        (_STAFF_A, DB_STORE_A, "staff", "active"),
        (_STALE_A, DB_STORE_A, "owner", "inactive"),
        (_OWNER_B, DB_STORE_B, "owner", "active"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (gen_random_uuid(),%s,%s,%s,%s,%s)",
            (
                DB_TENANT_B if user_id == _OWNER_B else DB_TENANT_A,
                user_id,
                store_id,
                role,
                status,
            ),
        )
    identities = {
        "owner-a": ProductIdentity(DB_TENANT_A, _OWNER_A, "owner", DB_STORE_A),
        "manager-a": ProductIdentity(DB_TENANT_A, _MANAGER_A, "store_manager", DB_STORE_A),
        "hq-a": ProductIdentity(DB_TENANT_A, _HQ_A, "hq_admin"),
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "stale-a": ProductIdentity(DB_TENANT_A, _STALE_A, "owner", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }

    def resolve(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown test token") from exc

    service = PostgresAgentRunService(
        app_conn_factory,
        run_factory=_factory(app_conn_factory),
        salt_version="routing-v1",
    )
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=resolve,
            agent_run_service=service,
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _run_body(*, idempotency_key: str = "api-run-1") -> dict[str, str]:
    return {
        "capability": "mon03",
        "storeId": DB_STORE_A,
        "sessionId": "session-api",
        "idempotencyKey": idempotency_key,
    }


def test_agent_run_api_auth_rbac_and_cross_tenant_isolation(agent_run_client):
    client = agent_run_client
    assert client.post("/v1/agent-runs", json=_run_body()).status_code == 401
    assert (
        client.post("/v1/agent-runs", headers=_auth("unknown"), json=_run_body()).status_code == 401
    )
    assert (
        client.post("/v1/agent-runs", headers=_auth("staff-a"), json=_run_body()).status_code == 403
    )
    assert (
        client.post("/v1/agent-runs", headers=_auth("stale-a"), json=_run_body()).status_code == 403
    )
    assert (
        client.post("/v1/agent-runs", headers=_auth("owner-b"), json=_run_body()).status_code == 403
    )

    created = client.post("/v1/agent-runs", headers=_auth("manager-a"), json=_run_body())
    assert created.status_code == 200
    run_id = created.json()["run_id"]
    assert client.get(f"/v1/agent-runs/{run_id}", headers=_auth("manager-a")).status_code == 200
    assert client.get(f"/v1/agent-runs/{run_id}", headers=_auth("owner-b")).status_code == 404

    hq_created = client.post(
        "/v1/agent-runs",
        headers=_auth("hq-a"),
        json=_run_body(idempotency_key="api-run-hq"),
    )
    assert hq_created.status_code == 200


def test_agent_run_api_create_get_and_authority_bound_idempotency(agent_run_client):
    client = agent_run_client
    first = client.post("/v1/agent-runs", headers=_auth("owner-a"), json=_run_body())
    replay = client.post("/v1/agent-runs", headers=_auth("owner-a"), json=_run_body())
    assert first.status_code == replay.status_code == 200
    assert first.json()["created"] is True
    assert replay.json()["created"] is False
    assert first.json()["run_id"] == replay.json()["run_id"]
    assert first.json()["model_name"] == "z-ai/glm-5.2"

    read = client.get(f"/v1/agent-runs/{first.json()['run_id']}", headers=_auth("owner-a"))
    assert read.status_code == 200
    expected = {
        "run_id": first.json()["run_id"],
        "store_id": DB_STORE_A,
        "capability": "mon03",
        "status": "created",
        "assignment": "baseline",
        "variant_ref": "known-v1",
        "model_name": "z-ai/glm-5.2",
    }
    assert {key: read.json()[key] for key in expected} == expected
    conflict = client.post(
        "/v1/agent-runs",
        headers=_auth("owner-a"),
        json=_run_body() | {"capability": "exe01"},
    )
    assert conflict.status_code == 409


def test_idempotency_rejects_any_frozen_authority_change(
    seed_tenants, pg_admin, app_conn_factory
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _seed_runtime(pg_admin, tenant_id=tenant_id, store_id=store_id)
    factory = _factory(app_conn_factory)
    request = {
        "tenant_id": tenant_id,
        "store_id": store_id,
        "actor_id": _OWNER_A,
        "actor_role": "owner",
        "session_id": "session-original",
        "capability": "mon03",
        "idempotency_key": "agent-request-authority",
        "salt_version": "routing-v1",
    }
    factory.create(**request)

    for changed_authority in (
        {"store_id": DB_STORE_B},
        {"actor_id": "owner-other"},
        {"actor_role": "hq_admin"},
        {"session_id": "session-other"},
        {"capability": "exe01"},
    ):
        with pytest.raises(InvalidValue, match="different authority"):
            factory.create(**(request | changed_authority))
