"""Initial baseline provisioning is insert-only and drift-intolerant."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from scripts.bootstrap_storeos_runtime import (
    RuntimeBaselineBootstrapError,
    RuntimeBaselineRoute,
    parse_mcp_manifest_json,
    provision_runtime_baselines,
)
from src.infrastructure.mcp import schema_hash
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)

pytestmark = pytest.mark.integration


def _resolver(*, tool_registry_version: str = "tools-v1") -> RuntimeArtifactResolver:
    return RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(
            {
                "schema_version": 2,
                "deployment_id": "bootstrap-sha",
                "artifacts": [
                    {
                        "artifact_ref": "mon03-v1",
                        "capability": "mon03",
                        "graph_version": "graph-v1",
                        "executable_digest": "sha256:" + ("1" * 64),
                        "prompt_version": "prompt-v1",
                        "agent_version": "agent-v1",
                        "model_name": "z-ai/glm-5.2",
                        "tool_registry_version": tool_registry_version,
                        "model_policy_version": "model-policy-v1",
                        "policy_version": "policy-v1",
                        "okf_commit_sha": "okf-v1",
                        "ruleset_version": "rules-v1",
                    }
                ],
            }
        )
    )


def _routes(seed_tenants: dict[str, str]) -> tuple[RuntimeBaselineRoute, ...]:
    return tuple(
        RuntimeBaselineRoute(tenant_id, "mon03", "mon03-v1")
        for tenant_id in (seed_tenants["tenant_a"], seed_tenants["tenant_b"])
    )


def _policies(
    pg_admin,
    seed_tenants: dict[str, str],
    *,
    allowed_tools: list[str] | None = None,
) -> None:
    for tenant_id in (seed_tenants["tenant_a"], seed_tenants["tenant_b"]):
        pg_admin.execute(
            "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,"
            "max_runs_per_day,allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
            (
                tenant_id,
                Jsonb(["z-ai/glm-5.2"]),
                Jsonb(allowed_tools or ["draft_grant_match", "grant_api_fetch"]),
            ),
        )


def _mcp_manifest_json() -> str:
    input_schema = {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
        "additionalProperties": False,
    }
    output_schema = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"type": "string"}}},
        "required": ["items"],
        "additionalProperties": False,
    }
    return json.dumps(
        {
            "version": "mcp-v1",
            "servers": [
                {
                    "name": "reviewed_search",
                    "url": "https://mcp.example.test/v1",
                    "version": "1.0.0",
                    "protocol_version": "2025-03-26",
                    "tools": [
                        {
                            "exposed_name": "mcp_search",
                            "remote_name": "search",
                            "version": "1.0.0",
                            "category": "context",
                            "action_risk_tier": "R1",
                            "allowed_capabilities": ["mon03"],
                            "input_schema": input_schema,
                            "input_schema_hash": schema_hash(input_schema),
                            "output_schema": output_schema,
                            "output_schema_hash": schema_hash(output_schema),
                            "trusted_projection_fields": ["items"],
                        }
                    ],
                }
            ],
        }
    )


def test_missing_initial_baseline_is_inserted_once_without_mutating_existing_traffic(
    pg_admin, seed_tenants
) -> None:
    _policies(pg_admin, seed_tenants)
    resolver = _resolver()
    routes = _routes(seed_tenants)

    assert (
        provision_runtime_baselines(
            pg_admin, resolver=resolver, routes=routes, required_capabilities=("mon03",)
        )
        == 2
    )
    assert (
        provision_runtime_baselines(
            pg_admin, resolver=resolver, routes=routes, required_capabilities=("mon03",)
        )
        == 0
    )

    pg_admin.execute(
        "UPDATE model_versions SET version='operator-selected' WHERE tenant_id=%s",
        (seed_tenants["tenant_b"],),
    )
    with pytest.raises(RuntimeBaselineBootstrapError, match="differs"):
        provision_runtime_baselines(
            pg_admin, resolver=resolver, routes=routes, required_capabilities=("mon03",)
        )
    row = pg_admin.execute(
        "SELECT version,status,traffic_percent FROM model_versions WHERE tenant_id=%s",
        (seed_tenants["tenant_b"],),
    ).fetchone()
    assert row == {"version": "operator-selected", "status": "known_good", "traffic_percent": 100}


def test_bootstrap_refuses_missing_policy_and_never_creates_business_tenants(
    pg_admin, seed_tenants
) -> None:
    with pytest.raises(RuntimeBaselineBootstrapError, match="explicit tenant policy"):
        provision_runtime_baselines(
            pg_admin,
            resolver=_resolver(),
            routes=_routes(seed_tenants),
            required_capabilities=("mon03",),
        )
    assert pg_admin.execute("SELECT count(*) AS count FROM tenants").fetchone()["count"] == 2
    assert pg_admin.execute("SELECT count(*) AS count FROM model_versions").fetchone()["count"] == 0


def test_bootstrap_requires_policy_bound_sensor_tool(pg_admin, seed_tenants) -> None:
    _policies(pg_admin, seed_tenants, allowed_tools=["draft_grant_match"])

    with pytest.raises(RuntimeBaselineBootstrapError, match="sensor tools"):
        provision_runtime_baselines(
            pg_admin,
            resolver=_resolver(),
            routes=_routes(seed_tenants),
            required_capabilities=("mon03",),
        )

    assert pg_admin.execute("SELECT count(*) AS count FROM model_versions").fetchone()[
        "count"
    ] == 0


def test_fresh_database_stops_for_explicit_business_bootstrap(pg_admin) -> None:
    route = RuntimeBaselineRoute(
        "11111111-1111-1111-1111-111111111111", "mon03", "mon03-v1"
    )
    with pytest.raises(RuntimeBaselineBootstrapError, match="no business tenants"):
        provision_runtime_baselines(
            pg_admin,
            resolver=_resolver(),
            routes=(route,),
            required_capabilities=("mon03",),
        )
    assert pg_admin.execute("SELECT count(*) AS count FROM tenants").fetchone()["count"] == 0


def test_bootstrap_refuses_to_promote_an_existing_zero_traffic_candidate(
    pg_admin, seed_tenants
) -> None:
    _policies(pg_admin, seed_tenants)
    bundle = {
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
    pg_admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,model_name,status,"
        "traffic_percent,version_bundle) VALUES (%s,%s,'mon03','mon03-v1','z-ai/glm-5.2',"
        "'candidate',0,%s)",
        (str(uuid4()), seed_tenants["tenant_a"], Jsonb(bundle)),
    )

    with pytest.raises(RuntimeBaselineBootstrapError, match="refusing promotion"):
        provision_runtime_baselines(
            pg_admin,
            resolver=_resolver(),
            routes=_routes(seed_tenants),
            required_capabilities=("mon03",),
        )
    row = pg_admin.execute(
        "SELECT status,traffic_percent FROM model_versions WHERE tenant_id=%s",
        (seed_tenants["tenant_a"],),
    ).fetchone()
    assert row == {"status": "candidate", "traffic_percent": 0}


def test_reviewed_mcp_policy_requires_and_accepts_exact_manifest_version(
    pg_admin, seed_tenants
) -> None:
    _policies(
        pg_admin,
        seed_tenants,
        allowed_tools=["mcp_search", "grant_api_fetch"],
    )
    manifest = parse_mcp_manifest_json(_mcp_manifest_json())
    routes = _routes(seed_tenants)

    with pytest.raises(RuntimeBaselineBootstrapError, match="reviewed manifest"):
        provision_runtime_baselines(
            pg_admin,
            resolver=_resolver(),
            routes=routes,
            required_capabilities=("mon03",),
            mcp_manifest=manifest,
        )
    assert pg_admin.execute("SELECT count(*) AS count FROM model_versions").fetchone()[
        "count"
    ] == 0

    assert (
        provision_runtime_baselines(
            pg_admin,
            resolver=_resolver(tool_registry_version="mcp-v1"),
            routes=routes,
            required_capabilities=("mon03",),
            mcp_manifest=manifest,
        )
        == 2
    )
