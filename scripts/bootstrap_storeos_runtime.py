"""Insert only missing initial runtime baselines from protected deployment config."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from psycopg.rows import dict_row  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402
from src.domain.services.capability_catalog import (  # noqa: E402
    AGENT_RUN_CAPABILITY_IDS,
    DEFAULT_REQUIRED_CAPABILITIES,
)
from src.infrastructure.app_env import is_prod  # noqa: E402
from src.infrastructure.kernel.capability_sensors import (  # noqa: E402
    CONTEXT_SENSOR_TOOL_BY_CAPABILITY,
)
from src.infrastructure.kernel.policy_hook import StaticToolRegistry  # noqa: E402
from src.infrastructure.mcp import (  # noqa: E402
    MCPManifestError,
    MCPRegistryManifest,
    parse_mcp_manifest,
)
from src.infrastructure.runtime.artifacts import (  # noqa: E402
    RuntimeArtifactManifestError,
    RuntimeArtifactResolver,
    load_runtime_artifact_manifest,
)
from src.infrastructure.runtime.executable_digest import (  # noqa: E402
    current_executable_digest,
)

_MAX_CONFIG_BYTES = 30 * 1024
_MAX_ROUTES = 500
_CAPABILITIES = AGENT_RUN_CAPABILITY_IDS
_FIELDS = frozenset({"tenant_id", "capability", "artifact_ref"})
_LOCK_ID = 7_120_260_714


class RuntimeBaselineBootstrapError(RuntimeError):
    """Protected baseline configuration or existing production state is inconsistent."""


@dataclass(frozen=True)
class RuntimeBaselineRoute:
    tenant_id: str
    capability: str
    artifact_ref: str


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise RuntimeBaselineBootstrapError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _text(value: object, field: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > 200
        or any(ord(char) < 32 for char in value)
    ):
        raise RuntimeBaselineBootstrapError(f"{field} must be bounded canonical text")
    return value


def parse_runtime_baseline_routes(raw: str) -> tuple[RuntimeBaselineRoute, ...]:
    """Parse an exact, duplicate-free tenant/capability baseline mapping."""
    if not raw or len(raw.encode("utf-8")) > _MAX_CONFIG_BYTES:
        raise RuntimeBaselineBootstrapError("runtime baseline route JSON is missing or too large")
    try:
        source = json.loads(
            raw,
            object_pairs_hook=_unique_object,
            parse_constant=lambda value: (_ for _ in ()).throw(
                RuntimeBaselineBootstrapError(f"invalid JSON constant: {value}")
            ),
        )
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeBaselineBootstrapError("runtime baseline route JSON is invalid") from exc
    if not isinstance(source, list) or not 1 <= len(source) <= _MAX_ROUTES:
        raise RuntimeBaselineBootstrapError(
            f"runtime baseline routes require 1..{_MAX_ROUTES} rows"
        )

    routes: list[RuntimeBaselineRoute] = []
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(source):
        if not isinstance(item, dict) or set(item) != _FIELDS:
            raise RuntimeBaselineBootstrapError(f"baseline route[{index}] fields are not exact")
        tenant_id = _text(item.get("tenant_id"), f"route[{index}].tenant_id")
        try:
            if str(UUID(tenant_id)) != tenant_id:
                raise ValueError
        except ValueError as exc:
            raise RuntimeBaselineBootstrapError(
                f"route[{index}].tenant_id must be a canonical UUID"
            ) from exc
        capability = _text(item.get("capability"), f"route[{index}].capability")
        if capability not in _CAPABILITIES:
            raise RuntimeBaselineBootstrapError(f"route[{index}] capability is not canonical")
        route = RuntimeBaselineRoute(
            tenant_id=tenant_id,
            capability=capability,
            artifact_ref=_text(item.get("artifact_ref"), f"route[{index}].artifact_ref"),
        )
        key = (route.tenant_id, route.capability)
        if key in seen:
            raise RuntimeBaselineBootstrapError("runtime baseline route is duplicated")
        seen.add(key)
        routes.append(route)
    return tuple(routes)


def parse_required_capabilities(raw: str) -> tuple[str, ...]:
    values = tuple(value.strip() for value in raw.split(",") if value.strip())
    if not values or len(values) != len(set(values)) or any(v not in _CAPABILITIES for v in values):
        raise RuntimeBaselineBootstrapError(
            "RUNTIME_REQUIRED_CAPABILITIES must be non-empty, unique, and canonical"
        )
    return values


def parse_mcp_manifest_json(raw: str) -> MCPRegistryManifest:
    """Parse the reviewed manifest exactly as the active runtime will see it."""
    if not raw or len(raw.encode("utf-8")) > _MAX_CONFIG_BYTES:
        raise RuntimeBaselineBootstrapError("MCP manifest JSON is missing or too large")
    try:
        source = json.loads(
            raw,
            object_pairs_hook=_unique_object,
            parse_constant=lambda value: (_ for _ in ()).throw(
                RuntimeBaselineBootstrapError(f"invalid JSON constant: {value}")
            ),
        )
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeBaselineBootstrapError("MCP manifest JSON is invalid") from exc
    if not isinstance(source, dict):
        raise RuntimeBaselineBootstrapError("MCP manifest must be a JSON object")
    try:
        manifest = parse_mcp_manifest(source)
    except (MCPManifestError, TypeError, ValueError) as exc:
        raise RuntimeBaselineBootstrapError("MCP manifest is not production-safe") from exc
    unsupported = sorted(
        {
            capability
            for server in manifest.servers
            for tool in server.tools
            for capability in tool.allowed_capabilities
            if capability not in _CAPABILITIES
        }
    )
    if unsupported:
        raise RuntimeBaselineBootstrapError(
            "MCP manifest references non-canonical capabilities: " + ",".join(unsupported)
        )
    return manifest


def _json_array(value: object, field: str) -> tuple[str, ...]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise RuntimeBaselineBootstrapError(f"tenant policy {field} is invalid") from exc
    if (
        not isinstance(value, list)
        or any(not isinstance(item, str) or not item.strip() for item in value)
        or len(value) != len(set(value))
    ):
        raise RuntimeBaselineBootstrapError(
            f"tenant policy {field} must be a unique non-empty string array"
        )
    return tuple(value)


def _verify_database_roles(cur: object) -> None:
    cur.execute(
        "SELECT current_user AS role, rolsuper, rolbypassrls FROM pg_roles "
        "WHERE rolname=current_user"
    )
    current = cur.fetchone()
    if (
        current is None
        or current["role"] == "app"
        or not (current["rolsuper"] or current["rolbypassrls"])
    ):
        raise RuntimeBaselineBootstrapError(
            "runtime bootstrap requires the dedicated admin/migration role"
        )
    cur.execute(
        "SELECT rolcanlogin,rolsuper,rolbypassrls,"
        "has_table_privilege('app','tenant_policies','SELECT') AS policy_read,"
        "has_table_privilege('app','model_versions','SELECT') AS route_read,"
        "has_table_privilege('app','model_versions','INSERT') AS route_insert,"
        "has_table_privilege('app','model_versions','UPDATE') AS route_update "
        "FROM pg_roles WHERE rolname='app'"
    )
    app = cur.fetchone()
    if app is None or not app["rolcanlogin"] or app["rolsuper"] or app["rolbypassrls"]:
        raise RuntimeBaselineBootstrapError("runtime app role is missing or privileged")
    if not all(
        app[field] for field in ("policy_read", "route_read", "route_insert", "route_update")
    ):
        raise RuntimeBaselineBootstrapError("runtime app role lacks policy or route privileges")


def provision_runtime_baselines(
    conn: object,
    *,
    resolver: RuntimeArtifactResolver,
    routes: Sequence[RuntimeBaselineRoute],
    required_capabilities: Sequence[str],
    mcp_manifest: MCPRegistryManifest | None = None,
    sandbox_enabled: bool = False,
) -> int:
    """Insert only absent initial known-good routes; never mutate an existing route."""
    required = tuple(required_capabilities)
    if not required or len(required) != len(set(required)):
        raise RuntimeBaselineBootstrapError("required capabilities must be non-empty and unique")
    route_map = {(route.tenant_id, route.capability): route for route in routes}
    from src.infrastructure.runtime.tool_execution import LOCAL_SYNC_TOOL_NAMES

    # The protected baseline must validate against the same executable registry
    # as the active capability runtime.  Context sensors are policy-bound tools,
    # not implicit database reads, so omitting them here rejects every valid
    # production policy before the more specific sensor-policy assertion runs.
    local_tools = sorted(
        {*LOCAL_SYNC_TOOL_NAMES, *CONTEXT_SENSOR_TOOL_BY_CAPABILITY.values()}
    )
    if sandbox_enabled:
        local_tools.append("sandbox_execute")
    registry = StaticToolRegistry().bind_executables(local_tools)
    mcp_tools = {
        tool.exposed_name: tool
        for server in (() if mcp_manifest is None else mcp_manifest.servers)
        for tool in server.tools
    }
    collisions = sorted(
        name for name in mcp_tools if registry.resolve(name, "") is not None
    )
    if collisions:
        raise RuntimeBaselineBootstrapError(
            "MCP tools collide with local executable tools: " + ",".join(collisions)
        )

    with conn.transaction():
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_ID,))
            _verify_database_roles(cur)
            cur.execute("SELECT id::text AS tenant_id FROM tenants ORDER BY id FOR SHARE")
            tenants = tuple(row["tenant_id"] for row in cur.fetchall())
            if not tenants:
                raise RuntimeBaselineBootstrapError(
                    "no business tenants exist; provision tenant/store/membership/policy explicitly"
                )
            expected = {(tenant_id, capability) for tenant_id in tenants for capability in required}
            if set(route_map) != expected:
                raise RuntimeBaselineBootstrapError(
                    "protected baseline mapping must exactly cover every tenant and "
                    "required capability"
                )

            cur.execute(
                "SELECT tenant_id::text,monthly_model_budget_krw,max_runs_per_day,"
                "allowed_models,allowed_tools FROM tenant_policies "
                "WHERE tenant_id=ANY(%s::uuid[]) FOR SHARE",
                (list(tenants),),
            )
            policies = {row["tenant_id"]: dict(row) for row in cur.fetchall()}
            if set(policies) != set(tenants):
                raise RuntimeBaselineBootstrapError(
                    "every business tenant requires an explicit tenant policy before bootstrap"
                )

            artifacts = {}
            for key, route in route_map.items():
                artifact = next(
                    (
                        item
                        for item in resolver.manifest.artifacts
                        if (item.capability, item.artifact_ref)
                        == (route.capability, route.artifact_ref)
                    ),
                    None,
                )
                if artifact is None:
                    raise RuntimeBaselineBootstrapError(
                        "protected baseline mapping references an artifact absent from this "
                        "revision"
                    )
                artifacts[key] = artifact

            for tenant_id, policy in policies.items():
                if (
                    int(policy["monthly_model_budget_krw"]) <= 0
                    or int(policy["max_runs_per_day"]) <= 0
                ):
                    raise RuntimeBaselineBootstrapError(
                        "tenant runtime budget and daily run quota must be enabled"
                    )
                models = _json_array(policy["allowed_models"], "allowed_models")
                tools = _json_array(policy["allowed_tools"], "allowed_tools")
                if any(
                    registry.resolve(tool, "") is None and tool not in mcp_tools
                    for tool in tools
                ):
                    raise RuntimeBaselineBootstrapError(
                        "tenant policy references a tool absent from the server registry"
                    )
                missing_context_tools = sorted(
                    {
                        CONTEXT_SENSOR_TOOL_BY_CAPABILITY[capability]
                        for capability in required
                    }.difference(tools)
                )
                if missing_context_tools:
                    raise RuntimeBaselineBootstrapError(
                        "tenant policy is missing policy-bound sensor tools: "
                        + ",".join(missing_context_tools)
                    )
                for capability in required:
                    artifact = artifacts[(tenant_id, capability)]
                    if artifact.model_name not in models:
                        raise RuntimeBaselineBootstrapError(
                            "tenant policy does not allow the protected baseline model"
                        )
                    applicable_mcp = tuple(
                        mcp_tools[tool]
                        for tool in tools
                        if tool in mcp_tools
                        and capability in mcp_tools[tool].allowed_capabilities
                    )
                    if not any(
                        registry.resolve(tool, capability) is not None for tool in tools
                    ) and not applicable_mcp:
                        raise RuntimeBaselineBootstrapError(
                            "tenant policy has no server tool applicable to a required capability"
                        )
                    if (
                        applicable_mcp
                        and mcp_manifest is not None
                        and artifact.tool_registry_version != mcp_manifest.version
                    ):
                        raise RuntimeBaselineBootstrapError(
                            "MCP policy requires the artifact tool registry version to match "
                            "the reviewed manifest"
                        )

            cur.execute(
                "SELECT tenant_id::text,capability,version,model_name,status,traffic_percent,"
                "version_bundle FROM model_versions "
                "WHERE tenant_id=ANY(%s::uuid[]) AND capability=ANY(%s::text[]) FOR UPDATE",
                (list(tenants), list(required)),
            )
            existing: dict[tuple[str, str], list[dict[str, object]]] = {}
            for row in cur.fetchall():
                existing.setdefault((row["tenant_id"], row["capability"]), []).append(dict(row))

            inserted = 0
            for key, route in route_map.items():
                rows = existing.get(key, [])
                traffic = [
                    row
                    for row in rows
                    if row["status"] in {"known_good", "canary", "active"}
                    and int(row["traffic_percent"]) > 0
                ]
                if traffic:
                    baseline = [
                        row
                        for row in traffic
                        if row["status"] == "known_good" and row["version"] == route.artifact_ref
                    ]
                    if len(baseline) != 1:
                        raise RuntimeBaselineBootstrapError(
                            "existing traffic route differs from the protected baseline mapping"
                        )
                    continue
                if any(row["version"] == route.artifact_ref for row in rows):
                    raise RuntimeBaselineBootstrapError(
                        "protected baseline already exists with a non-routable status; "
                        "refusing promotion"
                    )
                artifact = artifacts[key]
                cur.execute(
                    "INSERT INTO model_versions(id,tenant_id,capability,version,model_name,"
                    "status,traffic_percent,version_bundle) "
                    "VALUES (%s,%s,%s,%s,%s,'known_good',100,%s)",
                    (
                        str(
                            uuid5(
                                NAMESPACE_URL,
                                f"store-os:initial-baseline:{route.tenant_id}:"
                                f"{route.capability}:{route.artifact_ref}",
                            )
                        ),
                        route.tenant_id,
                        route.capability,
                        route.artifact_ref,
                        artifact.model_name,
                        Jsonb(asdict(artifact.bundle)),
                    ),
                )
                inserted += 1

            cur.execute(
                "SELECT tenant_id::text,capability,version,model_name,status,traffic_percent,"
                "version_bundle FROM model_versions WHERE tenant_id=ANY(%s::uuid[]) "
                "AND status IN ('known_good','canary','active') AND traffic_percent>0",
                (list(tenants),),
            )
            active = [dict(row) for row in cur.fetchall()]
            try:
                resolver.validate_active_registry_rows(active, required_routes=tuple(expected))
            except RuntimeArtifactManifestError as exc:
                raise RuntimeBaselineBootstrapError(
                    "active runtime registry is not exact for this deployment"
                ) from exc
            for row in active:
                if row["model_name"] not in _json_array(
                    policies[row["tenant_id"]]["allowed_models"], "allowed_models"
                ):
                    raise RuntimeBaselineBootstrapError(
                        "active runtime route model is not allowed by tenant policy"
                    )
    return inserted


def run_bootstrap(env: Mapping[str, str] = os.environ) -> int:
    if not is_prod(env):
        raise RuntimeBaselineBootstrapError("runtime baseline bootstrap is production-only")
    if env.get("STOREOS_PRODUCTION_BOOTSTRAP") != "1":
        raise RuntimeBaselineBootstrapError("set STOREOS_PRODUCTION_BOOTSTRAP=1 explicitly")
    dsn = env.get("STOREOS_MIGRATION_DSN")
    service_version = env.get("SERVICE_VERSION")
    manifest_raw = env.get("RUNTIME_ARTIFACT_MANIFEST_JSON")
    routes_raw = env.get("RUNTIME_BASELINE_ROUTES_JSON")
    if not dsn or not service_version or not manifest_raw or not routes_raw:
        raise RuntimeBaselineBootstrapError(
            "migration DSN, service version, artifact manifest, and baseline routes are required"
        )
    try:
        executable_digest = current_executable_digest()
    except ValueError as exc:
        raise RuntimeBaselineBootstrapError(
            "runtime executable digest is unavailable"
        ) from exc
    try:
        resolver = RuntimeArtifactResolver(
            load_runtime_artifact_manifest(
                manifest_raw,
                expected_deployment_id=service_version,
                expected_executable_digest=executable_digest,
            )
        )
    except RuntimeArtifactManifestError as exc:
        raise RuntimeBaselineBootstrapError("runtime artifact manifest is invalid") from exc
    required = parse_required_capabilities(
        env.get("RUNTIME_REQUIRED_CAPABILITIES", ",".join(DEFAULT_REQUIRED_CAPABILITIES))
    )
    resolver.validate_readiness(
        expected_deployment_id=service_version, required_capabilities=required
    )
    routes = parse_runtime_baseline_routes(routes_raw)
    mcp_enabled = env.get("MCP_ENABLED", "").lower() in {"1", "true", "on"}
    mcp_raw = env.get("MCP_MANIFEST_JSON")
    if mcp_enabled and not mcp_raw:
        raise RuntimeBaselineBootstrapError("MCP_ENABLED requires MCP_MANIFEST_JSON")
    if not mcp_enabled and mcp_raw:
        raise RuntimeBaselineBootstrapError(
            "MCP_MANIFEST_JSON must not be supplied while MCP is disabled"
        )
    mcp_manifest = parse_mcp_manifest_json(mcp_raw) if mcp_raw else None
    sandbox_enabled = env.get("SANDBOX_ENABLED", "").lower() in {"1", "true", "on"}

    import psycopg

    with psycopg.connect(dsn) as conn:
        return provision_runtime_baselines(
            conn,
            resolver=resolver,
            routes=routes,
            required_capabilities=required,
            mcp_manifest=mcp_manifest,
            sandbox_enabled=sandbox_enabled,
        )


def main() -> None:
    inserted = run_bootstrap()
    print(f"storeos runtime baselines: inserted={inserted}")


if __name__ == "__main__":
    main()
