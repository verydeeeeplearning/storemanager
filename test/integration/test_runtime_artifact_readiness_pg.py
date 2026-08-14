"""Production readiness binds active DB traffic to the deployed artifact manifest."""

from __future__ import annotations

from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.infrastructure.composition import _list_tenant_ids, _runtime_registry_ready
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)

from test.conftest import _APP_DSN

pytestmark = pytest.mark.integration


def _resolver() -> RuntimeArtifactResolver:
    return RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(
            {
                "schema_version": 2,
                "deployment_id": "readiness-sha",
                "artifacts": [
                    {
                        "artifact_ref": "mon03-v1",
                        "capability": "mon03",
                        "graph_version": "graph-v1",
                        "executable_digest": "sha256:" + ("1" * 64),
                        "prompt_version": "prompt-v1",
                        "agent_version": "agent-v1",
                        "model_name": "deepseek-chat",
                        "tool_registry_version": "tools-v1",
                        "model_policy_version": "model-policy-v1",
                        "policy_version": "policy-v1",
                        "okf_commit_sha": "okf-v1",
                        "ruleset_version": "rules-v1",
                    }
                ],
            }
        )
    )


def test_readiness_rejects_a_db_route_absent_from_the_deployment(
    seed_tenants, pg_admin, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    for tenant_id in (seed_tenants["tenant_a"], seed_tenants["tenant_b"]):
        pg_admin.execute(
            "INSERT INTO model_versions("
            "id,tenant_id,capability,version,model_name,status,traffic_percent,"
            "version_bundle) VALUES (%s,%s,'mon03','mon03-v1','deepseek-chat',"
            "'known_good',100,%s)",
            (str(uuid4()), tenant_id, Jsonb(bundle)),
        )
    monkeypatch.setenv("STOREOS_APP_DSN", _APP_DSN)
    monkeypatch.setenv("RUNTIME_REQUIRED_CAPABILITIES", "mon03")
    monkeypatch.setenv("DEEPSEEK_ALLOWED_MODELS", "deepseek-chat")
    resolver = _resolver()

    assert _runtime_registry_ready(resolver) is True

    pg_admin.execute(
        "UPDATE model_versions SET version='db-only-version' WHERE tenant_id=%s",
        (seed_tenants["tenant_b"],),
    )
    assert _runtime_registry_ready(resolver) is False


def test_tick_catalog_lists_tenants_without_an_admin_connection(
    seed_tenants, app_conn_factory
) -> None:
    assert _list_tenant_ids(app_conn_factory) == sorted(
        (seed_tenants["tenant_a"], seed_tenants["tenant_b"])
    )
