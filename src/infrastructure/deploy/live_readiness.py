"""Fail-closed production probes for the active M6 dependency surfaces."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

_log = logging.getLogger(__name__)
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_SHA256 = re.compile(r"^sha256:[0-9a-f]{64}$")
_PATH = re.compile(r"^/[A-Za-z0-9._~!$&()*+,;=:@/-]{1,255}$")
_EVIDENCE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}:[^\x00-\x1f\x7f]{1,255}$")


@dataclass(frozen=True)
class RuntimeLiveDependencyProbes:
    """One immutable, non-secret probe contract shared by `/readyz` checks."""

    tenant_id: str
    timeout_ms: int
    mcp: dict[str, Any]
    sandbox: dict[str, str]
    outbox: dict[str, str]
    mcp_runtime: Any
    sandbox_runtime: Any
    outbox_dispatcher: Any

    @classmethod
    def from_json(
        cls,
        raw: str,
        *,
        sandbox_profiles_raw: str,
        mcp_runtime: Any,
        sandbox_runtime: Any,
        outbox_dispatcher: Any,
    ) -> RuntimeLiveDependencyProbes:
        source = _json_object(raw, "runtime live dependency probes")
        _exact_keys(
            source,
            {"schema_version", "tenant_id", "timeout_ms", "mcp", "sandbox", "outbox"},
            "runtime live dependency probes",
        )
        if source["schema_version"] != 1:
            raise ValueError("runtime live dependency probe schema_version must be 1")
        tenant_id = _name(source["tenant_id"], "probe tenant_id")
        timeout_ms = source["timeout_ms"]
        if type(timeout_ms) is not int or not 100 <= timeout_ms <= 5_000:
            raise ValueError("runtime live dependency timeout_ms must be 100..5000")

        mcp = _object(source["mcp"], "MCP readiness probe")
        _exact_keys(
            mcp,
            {"server_name", "tool_name", "arguments", "expected_projection_sha256"},
            "MCP readiness probe",
        )
        mcp["server_name"] = _name(mcp["server_name"], "MCP probe server_name")
        mcp["tool_name"] = _name(mcp["tool_name"], "MCP probe tool_name")
        mcp["arguments"] = _object(mcp["arguments"], "MCP probe arguments")
        expected_digest = mcp["expected_projection_sha256"]
        if not isinstance(expected_digest, str) or not _SHA256.fullmatch(expected_digest):
            raise ValueError("MCP expected projection must be an exact sha256 digest")

        sandbox = _object(source["sandbox"], "sandbox readiness probe")
        _exact_keys(
            sandbox,
            {
                "health_path",
                "execution_path",
                "profile",
                "health_evidence_ref",
                "execution_evidence_ref",
            },
            "sandbox readiness probe",
        )
        sandbox["health_path"] = _path(sandbox["health_path"], "sandbox health path")
        sandbox["execution_path"] = _path(
            sandbox["execution_path"], "sandbox execution path"
        )
        if sandbox["health_path"] == sandbox["execution_path"]:
            raise ValueError("sandbox health and execution probe paths must differ")
        sandbox["profile"] = _name(sandbox["profile"], "sandbox readiness profile")
        sandbox["health_evidence_ref"] = _evidence(
            sandbox["health_evidence_ref"], "sandbox health evidence"
        )
        sandbox["execution_evidence_ref"] = _evidence(
            sandbox["execution_evidence_ref"], "sandbox execution evidence"
        )
        _validate_sandbox_profile(
            sandbox_profiles_raw,
            sandbox["profile"],
            timeout_ms=timeout_ms,
        )

        outbox = _object(source["outbox"], "outbox readiness probe")
        _exact_keys(outbox, {"path", "evidence_ref"}, "outbox readiness probe")
        outbox["path"] = _path(outbox["path"], "outbox readiness path")
        outbox["evidence_ref"] = _evidence(
            outbox["evidence_ref"], "outbox readiness evidence"
        )
        if mcp_runtime is None or sandbox_runtime is None or outbox_dispatcher is None:
            raise ValueError("production live dependency runtimes must all be configured")
        return cls(
            tenant_id=tenant_id,
            timeout_ms=timeout_ms,
            mcp=mcp,
            sandbox=sandbox,
            outbox=outbox,
            mcp_runtime=mcp_runtime,
            sandbox_runtime=sandbox_runtime,
            outbox_dispatcher=outbox_dispatcher,
        )

    def mcp_ready(self) -> bool:
        async def run() -> None:
            await asyncio.wait_for(
                self.mcp_runtime.readiness_probe(
                    tenant_id=self.tenant_id,
                    server_name=self.mcp["server_name"],
                    tool_name=self.mcp["tool_name"],
                    arguments=self.mcp["arguments"],
                    expected_projection_sha256=self.mcp["expected_projection_sha256"],
                    timeout_ms=self.timeout_ms,
                ),
                timeout=self.timeout_ms / 1_000,
            )

        return self._safe("mcp_runtime", lambda: asyncio.run(run()))

    def sandbox_ready(self) -> bool:
        return self._safe(
            "sandbox_runtime",
            lambda: self.sandbox_runtime.readiness_probe(
                tenant_id=self.tenant_id,
                timeout_ms=self.timeout_ms,
                health_path=self.sandbox["health_path"],
                execution_path=self.sandbox["execution_path"],
                profile=self.sandbox["profile"],
                health_evidence_ref=self.sandbox["health_evidence_ref"],
                execution_evidence_ref=self.sandbox["execution_evidence_ref"],
            ),
        )

    def outbox_ready(self) -> bool:
        return self._safe(
            "outbox_dispatcher",
            lambda: self.outbox_dispatcher.readiness_probe(
                path=self.outbox["path"],
                expected_evidence_ref=self.outbox["evidence_ref"],
                timeout_ms=self.timeout_ms,
            ),
        )

    @staticmethod
    def _safe(name: str, call: Any) -> bool:
        try:
            call()
            return True
        except Exception:  # noqa: BLE001 -- every remote/config failure blocks readiness
            # Never include the exception: HTTP/client errors may embed credentials or URLs.
            _log.warning("production live dependency probe failed: %s", name)
            return False


def _json_object(raw: str, label: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} must be valid JSON") from exc
    return _object(value, label)


def _object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(f"{label} must be a JSON object")
    return dict(value)


def _exact_keys(value: dict[str, Any], expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise ValueError(f"{label} must use the exact production schema")


def _name(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise ValueError(f"{label} is invalid")
    return value


def _path(value: Any, label: str) -> str:
    if (
        not isinstance(value, str)
        or not _PATH.fullmatch(value)
        or "//" in value
        or any(part in {".", ".."} for part in value.split("/"))
    ):
        raise ValueError(f"{label} is invalid")
    return value


def _evidence(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _EVIDENCE.fullmatch(value):
        raise ValueError(f"{label} is invalid")
    return value


def _validate_sandbox_profile(raw: str, name: str, *, timeout_ms: int) -> None:
    profiles = _json_object(raw, "sandbox execution profiles")
    profile = _object(profiles.get(name), "sandbox readiness profile")
    if (
        profile.get("allowed_capabilities") != ["readiness"]
        or profile.get("network_allowlist") != []
        or profile.get("credential_refs") != []
    ):
        raise ValueError(
            "sandbox readiness profile must be isolated and readiness-only"
        )
    limits = _object(profile.get("limits"), "sandbox readiness profile limits")
    profile_timeout = limits.get("timeout_ms")
    if type(profile_timeout) is not int or profile_timeout > timeout_ms:
        raise ValueError("sandbox readiness profile timeout exceeds the probe timeout")
