from __future__ import annotations

import json

import pytest
import scripts.db.bootstrap_storeos_runtime as bootstrap
from scripts.db.bootstrap_storeos_runtime import (
    RuntimeBaselineBootstrapError,
    parse_mcp_manifest_json,
    parse_required_capabilities,
    parse_runtime_baseline_routes,
)
from src.infrastructure.mcp import schema_hash

_DIGEST = "sha256:" + "a" * 64


def _routes() -> str:
    return json.dumps(
        [
            {
                "tenant_id": "11111111-1111-1111-1111-111111111111",
                "capability": "mon03",
                "artifact_ref": "mon03-v1",
            }
        ]
    )


def _manifest(*, digest: str = _DIGEST) -> str:
    return json.dumps(
        {
            "schema_version": 2,
            "deployment_id": "deploy-sha",
            "artifacts": [
                {
                    "artifact_ref": "mon03-v1",
                    "capability": "mon03",
                    "graph_version": "graph-v1",
                    "executable_digest": digest,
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


def _mcp_manifest(*, capabilities: list[str] | None = None) -> dict[str, object]:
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
    return {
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
                        "allowed_capabilities": capabilities or ["mon03"],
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


def test_protected_baseline_mapping_is_exact_canonical_and_unique() -> None:
    assert parse_runtime_baseline_routes(_routes())[0].artifact_ref == "mon03-v1"
    duplicate = json.loads(_routes()) * 2
    with pytest.raises(RuntimeBaselineBootstrapError, match="duplicated"):
        parse_runtime_baseline_routes(json.dumps(duplicate))
    malformed = json.loads(_routes())
    malformed[0]["status"] = "known_good"
    with pytest.raises(RuntimeBaselineBootstrapError, match="fields are not exact"):
        parse_runtime_baseline_routes(json.dumps(malformed))


def test_required_capability_set_rejects_unknowns_and_duplicates() -> None:
    assert parse_required_capabilities("mon03,exe01") == ("mon03", "exe01")
    with pytest.raises(RuntimeBaselineBootstrapError, match="canonical"):
        parse_required_capabilities("mon03,mon03")
    with pytest.raises(RuntimeBaselineBootstrapError, match="canonical"):
        parse_required_capabilities("mon03,unknown")


def test_baseline_mapping_rejects_duplicate_json_keys_and_noncanonical_uuid() -> None:
    duplicate_key = (
        '[{"tenant_id":"11111111-1111-1111-1111-111111111111",'
        '"tenant_id":"22222222-2222-2222-2222-222222222222",'
        '"capability":"mon03","artifact_ref":"mon03-v1"}]'
    )
    with pytest.raises(RuntimeBaselineBootstrapError, match="duplicate JSON key"):
        parse_runtime_baseline_routes(duplicate_key)
    bad_uuid = json.loads(_routes())
    bad_uuid[0]["tenant_id"] = "TENANT-A"
    with pytest.raises(RuntimeBaselineBootstrapError, match="canonical UUID"):
        parse_runtime_baseline_routes(json.dumps(bad_uuid))


def test_mcp_manifest_is_strict_and_capability_scoped() -> None:
    assert parse_mcp_manifest_json(json.dumps(_mcp_manifest())).version == "mcp-v1"
    with pytest.raises(RuntimeBaselineBootstrapError, match="non-canonical capabilities"):
        parse_mcp_manifest_json(
            json.dumps(_mcp_manifest(capabilities=["mon03", "future_capability"]))
        )
    with pytest.raises(RuntimeBaselineBootstrapError, match="duplicate JSON key"):
        parse_mcp_manifest_json('{"version":"mcp-v1","version":"other","servers":[]}')


def test_bootstrap_recomputes_image_digest_before_any_database_write(monkeypatch) -> None:
    monkeypatch.setattr(
        bootstrap,
        "current_executable_digest",
        lambda: "sha256:" + "b" * 64,
    )
    env = {
        "APP_ENV": "prod",
        "STOREOS_PRODUCTION_BOOTSTRAP": "1",
        "STOREOS_MIGRATION_DSN": "postgresql://unused",
        "SERVICE_VERSION": "deploy-sha",
        "RUNTIME_ARTIFACT_MANIFEST_JSON": _manifest(),
        "RUNTIME_BASELINE_ROUTES_JSON": _routes(),
        "RUNTIME_REQUIRED_CAPABILITIES": "mon03",
        "MCP_ENABLED": "false",
        "SANDBOX_ENABLED": "false",
    }

    with pytest.raises(RuntimeBaselineBootstrapError, match="artifact manifest is invalid"):
        bootstrap.run_bootstrap(env)
