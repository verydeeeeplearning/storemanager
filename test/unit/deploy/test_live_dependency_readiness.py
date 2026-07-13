from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

import pytest
from src.infrastructure.composition import build_runtime_live_dependency_probes
from src.infrastructure.deploy.live_readiness import RuntimeLiveDependencyProbes


def _profiles() -> str:
    return json.dumps(
        {
            "readiness": {
                "image_ref": "registry.example/runner@sha256:" + "a" * 64,
                "allowed_capabilities": ["readiness"],
                "network_allowlist": [],
                "credential_refs": [],
                "limits": {
                    "cpu_millis": 100,
                    "memory_mb": 128,
                    "max_processes": 1,
                    "timeout_ms": 1_000,
                    "max_output_bytes": 1_024,
                    "max_artifact_bytes": 1_024,
                },
            }
        }
    )


def _contract() -> str:
    return json.dumps(
        {
            "schema_version": 1,
            "tenant_id": "tenant-a",
            "timeout_ms": 2_000,
            "mcp": {
                "server_name": "ops",
                "tool_name": "mcp_search",
                "arguments": {"query": "readiness"},
                "expected_projection_sha256": "sha256:" + "a" * 64,
            },
            "sandbox": {
                "health_path": "/v1/readiness",
                "execution_path": "/v1/readiness/execute",
                "profile": "readiness",
                "health_evidence_ref": "readiness:sandbox-health-v1",
                "execution_evidence_ref": "readiness:sandbox-execute-v1",
            },
            "outbox": {
                "path": "/v1/readiness",
                "evidence_ref": "readiness:outbox-v1",
            },
        }
    )


@dataclass
class _MCP:
    error: Exception | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    async def readiness_probe(self, **values: Any) -> None:
        self.calls.append(values)
        if self.error:
            raise self.error


@dataclass
class _SyncProbe:
    error: Exception | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def readiness_probe(self, **values: Any) -> None:
        self.calls.append(values)
        if self.error:
            raise self.error


def _probes(
    *,
    mcp: Any | None = None,
    sandbox: Any | None = None,
    outbox: Any | None = None,
) -> RuntimeLiveDependencyProbes:
    return RuntimeLiveDependencyProbes.from_json(
        _contract(),
        sandbox_profiles_raw=_profiles(),
        mcp_runtime=mcp or _MCP(),
        sandbox_runtime=sandbox or _SyncProbe(),
        outbox_dispatcher=outbox or _SyncProbe(),
    )


def test_exact_live_contract_runs_all_three_authenticated_probes() -> None:
    mcp, sandbox, outbox = _MCP(), _SyncProbe(), _SyncProbe()
    probes = _probes(mcp=mcp, sandbox=sandbox, outbox=outbox)

    assert probes.mcp_ready() is True
    assert probes.sandbox_ready() is True
    assert probes.outbox_ready() is True
    assert mcp.calls[0]["tool_name"] == "mcp_search"
    assert mcp.calls[0]["arguments"] == {"query": "readiness"}
    assert sandbox.calls[0]["profile"] == "readiness"
    assert outbox.calls[0]["expected_evidence_ref"] == "readiness:outbox-v1"


def test_unreachable_dependencies_fail_closed_without_logging_secrets(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "nvapi-secret-must-not-escape"
    probes = _probes(
        mcp=_MCP(RuntimeError(secret)),
        sandbox=_SyncProbe(RuntimeError(secret)),
        outbox=_SyncProbe(RuntimeError(secret)),
    )

    with caplog.at_level(logging.WARNING):
        assert probes.mcp_ready() is False
        assert probes.sandbox_ready() is False
        assert probes.outbox_ready() is False

    assert secret not in caplog.text
    assert "mcp_runtime" in caplog.text
    assert "sandbox_runtime" in caplog.text
    assert "outbox_dispatcher" in caplog.text


def test_probe_contract_rejects_a_sandbox_profile_with_any_authority() -> None:
    profiles = json.loads(_profiles())
    profiles["readiness"]["network_allowlist"] = ["api.example"]

    with pytest.raises(ValueError, match="isolated and readiness-only"):
        RuntimeLiveDependencyProbes.from_json(
            _contract(),
            sandbox_profiles_raw=json.dumps(profiles),
            mcp_runtime=_MCP(),
            sandbox_runtime=_SyncProbe(),
            outbox_dispatcher=_SyncProbe(),
        )


def test_non_production_does_not_require_or_call_external_probes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.delenv("RUNTIME_LIVE_DEPENDENCY_PROBES_JSON", raising=False)

    assert (
        build_runtime_live_dependency_probes(
            mcp_runtime=None,
            sandbox_runtime=None,
        )
        is None
    )


def test_production_requires_the_exact_live_probe_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("RUNTIME_LIVE_DEPENDENCY_PROBES_JSON", raising=False)

    with pytest.raises(RuntimeError, match="live dependency probe contract"):
        build_runtime_live_dependency_probes(
            mcp_runtime=_MCP(),
            sandbox_runtime=_SyncProbe(),
        )
