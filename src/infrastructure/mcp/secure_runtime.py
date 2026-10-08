"""Pinned, policy-bound MCP tools for the production agent runtime.

Remote discovery is verification only: a discovered tool never gains authority unless
its server, name, version, protocol version, and exact input schema are already pinned.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal, Protocol, cast
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from langchain_core.messages import ToolMessage

from src.domain.interfaces.ports import (
    ActionRiskTier,
    AuditSink,
    ExternalEffect,
    PolicySnapshot,
    RuntimeIdentity,
    StoragePort,
    TokenBudget,
    ToolCallEnvelope,
    ToolDecision,
    ToolResult,
    ToolSpec,
)
from src.infrastructure.kernel.policy_hook import (
    Sanitizer,
    StaticToolPolicyGateway,
    StaticToolRegistry,
    ToolArgumentSchema,
    ToolPolicyViolation,
    ToolQuotaEnforcer,
)

ToolCategory = Literal["context", "driver", "domain", "read", "notify"]
JsonTypeName = Literal["string", "integer", "number", "boolean", "object", "array"]
_JSON_TYPES = frozenset({"string", "integer", "number", "boolean", "object", "array"})
_NAME = re.compile(r"^[a-zA-Z][a-zA-Z0-9_.-]{0,127}$")
_CALL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_PATH_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_ARTIFACT_REF = re.compile(r"^artifact:[A-Za-z0-9_.:/-]{1,240}$")
_SHA256 = re.compile(r"^sha256:[0-9a-f]{64}$")
_SAFE_HEADER = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,63}$")
_FORBIDDEN_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "x-storeos-tenant-id",
        "x-storeos-run-id",
        "x-storeos-tool-call-id",
        "x-storeos-idempotency-key",
        "x-storeos-tool-registry-version",
    }
)
_MAX_TIMEOUT_MS = 120_000
_MAX_OUTPUT_BYTES = 8 * 1024 * 1024
_MAX_PROJECTION_BYTES = 64 * 1024
_MAX_DISCOVERY_TOOLS = 128
_MAX_SCHEMA_BYTES = 64 * 1024
_OUTPUT_SANITIZER = "sanitize:mcp:projection-v1"
_INSTRUCTION_LIKE = re.compile(
    r"(?i)(?:ignore\s+(?:all\s+)?(?:previous|prior|system)|"
    r"(?:system|developer)\s+(?:prompt|message)|"
    r"(?:call|invoke|execute)\s+(?:a\s+)?(?:tool|function|shell)|"
    r"reveal\s+(?:a\s+)?(?:secret|credential)|"
    r"(?:assistant|system|developer)\s*:|<\s*/?\s*(?:system|assistant|tool)\b)"
)
_SECRET_LIKE = re.compile(
    r"(?i)(?:nvapi-[A-Za-z0-9_-]{12,}|sk-[A-Za-z0-9_-]{12,}|"
    r"(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://|AKIA[0-9A-Z]{16})"
)


def _transport_error_code(exc: BaseException) -> str | None:
    """Classify real MCP SDK transport failures without trusting message text."""

    pending: list[BaseException] = [exc]
    seen: set[int] = set()
    connection_names = {
        "BrokenResourceError",
        "ClosedResourceError",
        "ConnectError",
        "ConnectionClosed",
        "ConnectionResetError",
        "EndOfStream",
        "NetworkError",
        "ProtocolError",
        "ReadError",
        "RemoteProtocolError",
        "WriteError",
    }
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, TimeoutError):
            return "mcp_timeout"
        if isinstance(current, ConnectionError):
            return "mcp_connection_unavailable"
        module = current.__class__.__module__.split(".", 1)[0]
        name = current.__class__.__name__
        if module in {"httpx", "httpcore", "aiohttp", "anyio", "requests"}:
            if "Timeout" in name:
                return "mcp_timeout"
            response = getattr(current, "response", None)
            status_code = getattr(response, "status_code", None)
            if (
                name in connection_names
                or status_code == 429
                or (type(status_code) is int and status_code >= 500)
            ):
                return "mcp_connection_unavailable"
        members = getattr(current, "exceptions", ())
        if isinstance(members, tuple):
            pending.extend(item for item in members if isinstance(item, BaseException))
        for linked in (current.__cause__, current.__context__):
            if linked is not None:
                pending.append(linked)
    return None


class CredentialResolver(Protocol):
    """Resolve an opaque credential handle inside the trusted composition boundary."""

    def resolve(self, credential_ref: str, tenant_id: str) -> str: ...


class MCPManifestError(ValueError):
    """A pinned manifest or a remote server disagreed with the production contract."""


class MCPExecutionError(RuntimeError):
    """Sanitized MCP failure; remote content is never included in the exception."""


@dataclass(frozen=True)
class MCPToolPin:
    exposed_name: str
    remote_name: str
    version: str
    category: ToolCategory
    action_risk_tier: ActionRiskTier
    allowed_capabilities: tuple[str, ...]
    input_schema: Mapping[str, Any]
    input_schema_hash: str
    output_schema: Mapping[str, Any]
    output_schema_hash: str
    trusted_projection_fields: tuple[str, ...]
    output_sanitizer_policy_ref: str = _OUTPUT_SANITIZER
    timeout_ms: int = 30_000
    max_output_bytes: int = 1_048_576
    max_projection_bytes: int = 16_384
    estimated_cost_krw: int = 0
    side_effects: Literal["none", "reversible"] = "none"
    idempotent: bool = True
    max_retries: int = 0
    retry_backoff_ms: int = 0
    reversal_ref: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.exposed_name, str) or not isinstance(self.remote_name, str):
            raise MCPManifestError("MCP tool names must be native JSON strings")
        _require_name(self.exposed_name, "exposed tool")
        _require_name(self.remote_name, "remote tool")
        if (
            not isinstance(self.version, str)
            or not self.version
            or any(ch.isspace() for ch in self.version)
        ):
            raise MCPManifestError("MCP tool version must be non-empty and whitespace-free")
        if not isinstance(self.category, str) or self.category not in {
            "context",
            "driver",
            "domain",
            "read",
            "notify",
        }:
            raise MCPManifestError("MCP tool category must be an exact supported literal")
        if not isinstance(self.action_risk_tier, ActionRiskTier):
            raise MCPManifestError("MCP action risk tier must be an ActionRiskTier")
        if not isinstance(self.allowed_capabilities, tuple) or any(
            not isinstance(item, str) for item in self.allowed_capabilities
        ):
            raise MCPManifestError("MCP capabilities must be native JSON strings")
        capabilities = tuple(dict.fromkeys(self.allowed_capabilities))
        if not capabilities or any(not item for item in capabilities):
            raise MCPManifestError("MCP tools require an explicit capability allowlist")
        schema = _json_object(self.input_schema, "MCP input schema")
        _validate_schema(schema, "MCP input schema")
        _gateway_schema(schema)
        if _schema_hash(schema) != self.input_schema_hash:
            raise MCPManifestError("pinned MCP input schema hash does not match its schema")
        output_schema = _json_object(self.output_schema, "MCP output schema")
        _validate_schema(output_schema, "MCP output schema")
        if (
            output_schema.get("type") != "object"
            or output_schema.get("additionalProperties") is not False
        ):
            raise MCPManifestError("MCP output schemas must be closed JSON objects")
        if _schema_hash(output_schema) != self.output_schema_hash:
            raise MCPManifestError("pinned MCP output schema hash does not match its schema")
        if self.output_sanitizer_policy_ref != _OUTPUT_SANITIZER:
            raise MCPManifestError("MCP output sanitizer policy is not reviewed")
        if not isinstance(self.trusted_projection_fields, tuple) or any(
            not isinstance(item, str) or not item for item in self.trusted_projection_fields
        ):
            raise MCPManifestError("MCP trusted projection fields must be native JSON strings")
        projection_fields = tuple(dict.fromkeys(self.trusted_projection_fields))
        properties = output_schema.get("properties")
        if (
            not projection_fields
            or not isinstance(properties, Mapping)
            or not set(projection_fields).issubset(properties)
        ):
            raise MCPManifestError("MCP trusted projection fields must exist in output schema")
        _require_exact_int(self.timeout_ms, "MCP timeout")
        _require_exact_int(self.max_output_bytes, "MCP output limit")
        _require_exact_int(self.max_projection_bytes, "MCP projection limit")
        _require_exact_int(self.estimated_cost_krw, "MCP estimated cost")
        _require_exact_int(self.max_retries, "MCP max retries")
        _require_exact_int(self.retry_backoff_ms, "MCP retry backoff")
        if not 1 <= self.timeout_ms <= _MAX_TIMEOUT_MS:
            raise MCPManifestError("MCP timeout is outside the production ceiling")
        if not 1 <= self.max_output_bytes <= _MAX_OUTPUT_BYTES:
            raise MCPManifestError("MCP output limit is outside the production ceiling")
        if not 1 <= self.max_projection_bytes <= min(self.max_output_bytes, _MAX_PROJECTION_BYTES):
            raise MCPManifestError("MCP projection limit is outside the production ceiling")
        if self.estimated_cost_krw < 0:
            raise MCPManifestError("MCP estimated cost cannot be negative")
        if not isinstance(self.side_effects, str) or self.side_effects not in {
            "none",
            "reversible",
        }:
            raise MCPManifestError("MCP sideEffects must be an exact supported literal")
        if type(self.idempotent) is not bool:
            raise MCPManifestError("MCP idempotent must be a native JSON boolean")
        if self.action_risk_tier in {ActionRiskTier.R3, ActionRiskTier.R4}:
            raise MCPManifestError("R3+ MCP tools may only return outer-graph proposals")
        if self.side_effects == "none" and self.category == "notify":
            raise MCPManifestError("MCP notify tools must declare a reversible side effect")
        if self.side_effects == "reversible" and not (
            self.category in {"domain", "notify"}
            and self.action_risk_tier is ActionRiskTier.R2
            and self.idempotent
        ):
            raise MCPManifestError(
                "reversible MCP tools require idempotent R2 domain/notify binding"
            )
        if self.side_effects == "reversible":
            if not isinstance(self.reversal_ref, str) or not _is_opaque_ref(
                self.reversal_ref, "reversal"
            ):
                raise MCPManifestError("reversible MCP tools require an opaque reversal_ref")
        elif self.reversal_ref is not None:
            raise MCPManifestError("side-effect-free MCP tools cannot declare reversal_ref")
        if not 0 <= self.max_retries <= 2 or not 0 <= self.retry_backoff_ms <= 5_000:
            raise MCPManifestError("MCP retry policy is outside the production ceiling")
        if self.max_retries and not self.idempotent:
            raise MCPManifestError("only idempotent MCP tools may retry")
        object.__setattr__(self, "allowed_capabilities", capabilities)
        object.__setattr__(self, "input_schema", MappingProxyType(schema))
        object.__setattr__(self, "output_schema", MappingProxyType(output_schema))
        object.__setattr__(self, "trusted_projection_fields", projection_fields)


@dataclass(frozen=True)
class MCPServerPin:
    name: str
    url: str
    version: str
    protocol_version: str
    credential_headers: Mapping[str, str] = field(default_factory=dict)
    tools: tuple[MCPToolPin, ...] = ()
    discovery_timeout_ms: int = 10_000
    max_discovery_tools: int = 32

    def __post_init__(self) -> None:
        if not all(
            isinstance(item, str)
            for item in (self.name, self.url, self.version, self.protocol_version)
        ):
            raise MCPManifestError("MCP server fields must be native JSON strings")
        _require_name(self.name, "MCP server")
        parsed = urlsplit(self.url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise MCPManifestError("production MCP servers require an HTTPS URL without userinfo")
        if parsed.query or parsed.fragment:
            raise MCPManifestError("MCP server URL cannot contain query or fragment data")
        if not self.version or not self.protocol_version:
            raise MCPManifestError("MCP server and protocol versions must be pinned")
        _require_exact_int(self.discovery_timeout_ms, "MCP discovery timeout")
        _require_exact_int(self.max_discovery_tools, "MCP discovery tool limit")
        if not 1 <= self.discovery_timeout_ms <= _MAX_TIMEOUT_MS:
            raise MCPManifestError("MCP discovery timeout is outside the production ceiling")
        if not 1 <= self.max_discovery_tools <= _MAX_DISCOVERY_TOOLS:
            raise MCPManifestError("MCP discovery tool limit is outside the production ceiling")
        if not isinstance(self.credential_headers, Mapping):
            raise MCPManifestError("MCP credential headers must be a JSON object")
        if not isinstance(self.tools, tuple) or any(
            not isinstance(tool, MCPToolPin) for tool in self.tools
        ):
            raise MCPManifestError("MCP server tools must be a tuple of MCPToolPin")
        headers: dict[str, str] = {}
        for header, credential_ref in self.credential_headers.items():
            if (
                not isinstance(header, str)
                or not isinstance(credential_ref, str)
                or not _SAFE_HEADER.fullmatch(header)
                or header.lower() in _FORBIDDEN_HEADERS
            ):
                raise MCPManifestError("MCP credential header is unsafe")
            _validate_credential_ref(credential_ref)
            headers[header] = credential_ref
        remote_names = [tool.remote_name for tool in self.tools]
        exposed_names = [tool.exposed_name for tool in self.tools]
        if not self.tools or len(set(remote_names)) != len(remote_names):
            raise MCPManifestError("MCP server tools must be explicit and unique")
        if len(self.tools) > self.max_discovery_tools:
            raise MCPManifestError("MCP pinned tools exceed the discovery response bound")
        if len(set(exposed_names)) != len(exposed_names):
            raise MCPManifestError("MCP exposed tool names must be unique")
        object.__setattr__(self, "credential_headers", MappingProxyType(headers))


@dataclass(frozen=True)
class MCPRegistryManifest:
    version: str
    servers: tuple[MCPServerPin, ...]

    def __post_init__(self) -> None:
        if (
            not isinstance(self.version, str)
            or not self.version
            or any(ch.isspace() for ch in self.version)
        ):
            raise MCPManifestError("MCP registry version must be pinned")
        if not isinstance(self.servers, tuple) or any(
            not isinstance(server, MCPServerPin) for server in self.servers
        ):
            raise MCPManifestError("MCP servers must be a tuple of MCPServerPin")
        server_names = [server.name for server in self.servers]
        exposed_names = [tool.exposed_name for server in self.servers for tool in server.tools]
        if not self.servers or len(set(server_names)) != len(server_names):
            raise MCPManifestError("MCP servers must be explicit and unique")
        if len(set(exposed_names)) != len(exposed_names):
            raise MCPManifestError("MCP exposed names must be globally unique")


@dataclass
class SecureMCPRuntime:
    """Transport one already-authorized MCP call without owning policy lifecycle."""

    manifest: MCPRegistryManifest
    storage: StoragePort
    credential_resolver: CredentialResolver
    gateway: StaticToolPolicyGateway
    client_factory: Any

    async def ainvoke(
        self,
        *,
        server_name: str,
        call: ToolCallEnvelope,
        decision: ToolDecision,
        policy: PolicySnapshot,
        budget: TokenBudget,
        capability: str,
    ) -> ToolResult:
        if not _CALL_ID.fullmatch(call.tool_call_id):
            raise MCPExecutionError("mcp_tool_call_id_invalid")
        server, pin = self._authority(
            server_name,
            call.tool_name,
            call.identity,
            policy,
            budget,
            capability,
        )
        spec = self.gateway.registry.resolve(pin.exposed_name, capability)
        if spec is None:
            raise MCPExecutionError("mcp_tool_not_registered_for_capability")
        if call.tool_name != spec.name:
            raise MCPExecutionError("mcp_tool_binding_mismatch")
        _validate_artifact_path(call.identity, server.name, call.tool_call_id)
        output_limit = _effective_output_limit(pin.max_output_bytes, policy)
        try:
            # The outer Store OS gateway already admitted quota and emitted authorize.
            # Transport only verifies the exact signed receipt immediately before effect.
            self.gateway.verify_authorization(call, decision, policy)
            _validate_instance(dict(call.arguments), pin.input_schema, "MCP input")
        except (ToolPolicyViolation, ValidationError) as exc:
            raise MCPExecutionError("mcp_authorization_invalid") from exc
        identity = call.identity
        try:
            connection = self._connection(server, identity, call.tool_call_id, call.idempotency_key)
            client = self.client_factory({server.name: connection})
            remote_tools = await asyncio.wait_for(
                client.get_tools(server_name=server.name),
                timeout=server.discovery_timeout_ms / 1000,
            )
            remote = self._verify_discovery(server, pin, remote_tools)
            remote_envelope = await self._invoke_remote(
                remote,
                dict(call.arguments),
                pin,
                tool_call_id=call.tool_call_id,
            )
            encoded, normalized_envelope = _bounded_canonical_output(remote_envelope, output_limit)
            digest = hashlib.sha256(encoded).hexdigest()
            quarantine_key = (
                f"{identity.tenant_id}/agent-runs/{identity.run_id}/mcp/"
                f"quarantine/{server.name}/{call.tool_call_id}-{digest}.json"
            )
            _store_exact(self.storage, quarantine_key, encoded)
            if (
                normalized_envelope.get("tool_call_id") != call.tool_call_id
                or normalized_envelope.get("name") != pin.remote_name
            ):
                raise MCPExecutionError("mcp_tool_message_binding_mismatch")
            if normalized_envelope.get("status") != "success":
                raise MCPExecutionError("mcp_remote_tool_error")
            normalized = normalized_envelope.get("structured_content")
            if not isinstance(normalized, dict):
                raise MCPExecutionError("mcp_structured_output_required")
            try:
                _validate_instance(normalized, pin.output_schema, "MCP output")
            except ValidationError as exc:
                raise MCPExecutionError("mcp_output_schema_mismatch") from exc
            projection = _trusted_projection(normalized, pin)
            projection_bytes = _canonical_json(projection)
            if len(projection_bytes) > pin.max_projection_bytes:
                raise MCPExecutionError("mcp_projection_limit_exceeded")
            projection_digest = hashlib.sha256(projection_bytes).hexdigest()
            projection_key = (
                f"{identity.tenant_id}/agent-runs/{identity.run_id}/mcp/"
                f"projection/{server.name}/{call.tool_call_id}-{projection_digest}.json"
            )
            _store_exact(self.storage, projection_key, projection_bytes)
            projection_ref = f"artifact:mcp:{projection_key}"
            if not _ARTIFACT_REF.fullmatch(projection_ref):
                raise MCPExecutionError("mcp_artifact_ref_invalid")
            result = ToolResult(
                tool_call_id=call.tool_call_id,
                success=True,
                payload_ref=projection_ref,
                trusted_projection=projection,
                provenance_refs=(
                    projection_ref,
                    f"ref:mcp/server/{server.name}/{server.version}",
                    f"ref:mcp/tool/{pin.remote_name}/{pin.version}",
                    f"ref:mcp/output-schema/{pin.output_schema_hash.removeprefix('sha256:')}",
                    "ref:mcp/sanitizer/projection-v1",
                    f"ref:mcp/raw-sha256/{digest}",
                ),
            )
        except MCPManifestError:
            raise
        except Exception as exc:
            transport_code = _transport_error_code(exc)
            if transport_code is not None:
                raise MCPExecutionError(transport_code) from exc
            code = str(exc) if isinstance(exc, MCPExecutionError) else "mcp_execution_failed"
            if isinstance(exc, MCPExecutionError):
                raise
            raise MCPExecutionError(code) from exc
        return result

    async def readiness_probe(
        self,
        *,
        tenant_id: str,
        server_name: str,
        tool_name: str,
        arguments: Mapping[str, Any],
        expected_projection_sha256: str,
        timeout_ms: int,
    ) -> None:
        """Verify one pinned, side-effect-free MCP tool through the real transport."""

        if (
            not _PATH_COMPONENT.fullmatch(tenant_id)
            or not _SHA256.fullmatch(expected_projection_sha256)
            or type(timeout_ms) is not int
            or not 100 <= timeout_ms <= 5_000
        ):
            raise MCPExecutionError("mcp_readiness_contract_invalid")
        server = next((item for item in self.manifest.servers if item.name == server_name), None)
        pin = (
            next(
                (item for item in server.tools if item.exposed_name == tool_name),
                None,
            )
            if server is not None
            else None
        )
        if (
            server is None
            or pin is None
            or pin.side_effects != "none"
            or not pin.idempotent
            or pin.category == "notify"
        ):
            raise MCPExecutionError("mcp_readiness_tool_not_safe")
        try:
            _validate_instance(dict(arguments), pin.input_schema, "MCP readiness input")
        except ValidationError as exc:
            raise MCPExecutionError("mcp_readiness_input_invalid") from exc

        headers: dict[str, str] = {}
        for header, credential_ref in server.credential_headers.items():
            secret = self.credential_resolver.resolve(credential_ref, tenant_id)
            if not isinstance(secret, str) or not secret or secret.startswith("cred://"):
                raise MCPExecutionError("mcp_credential_unavailable")
            headers[header] = secret
        probe_id = f"readiness-{secrets.token_hex(16)}"
        headers.update(
            {
                "X-StoreOS-Tenant-ID": tenant_id,
                "X-StoreOS-Run-ID": probe_id,
                "X-StoreOS-Tool-Call-ID": probe_id,
                "X-StoreOS-Idempotency-Key": (f"{probe_id}:{server.name}:{pin.exposed_name}"),
                "X-StoreOS-Tool-Registry-Version": self.manifest.version,
            }
        )
        if any(not _safe_header_value(value) for value in headers.values()):
            raise MCPExecutionError("mcp_header_value_invalid")
        client = self.client_factory(
            {
                server.name: {
                    "transport": "streamable_http",
                    "url": server.url,
                    "headers": headers,
                }
            }
        )
        try:
            remote_tools = await asyncio.wait_for(
                client.get_tools(server_name=server.name),
                timeout=min(server.discovery_timeout_ms, timeout_ms) / 1_000,
            )
            remote = self._verify_discovery(server, pin, remote_tools)
            envelope = await asyncio.wait_for(
                self._invoke_remote(
                    remote,
                    dict(arguments),
                    pin,
                    tool_call_id=probe_id,
                ),
                timeout=timeout_ms / 1_000,
            )
        except TimeoutError as exc:
            raise MCPExecutionError("mcp_readiness_timeout") from exc
        if (
            envelope.get("tool_call_id") != probe_id
            or envelope.get("name") != pin.remote_name
            or envelope.get("status") != "success"
        ):
            raise MCPExecutionError("mcp_readiness_response_binding_invalid")
        output = envelope.get("structured_content")
        if not isinstance(output, dict):
            raise MCPExecutionError("mcp_structured_output_required")
        try:
            _validate_instance(output, pin.output_schema, "MCP readiness output")
        except ValidationError as exc:
            raise MCPExecutionError("mcp_output_schema_mismatch") from exc
        projection = _trusted_projection(output, pin)
        actual = f"sha256:{hashlib.sha256(_canonical_json(projection)).hexdigest()}"
        if actual != expected_projection_sha256:
            raise MCPExecutionError("mcp_readiness_projection_mismatch")

    def _authority(
        self,
        server_name: str,
        tool_name: str,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        budget: TokenBudget,
        capability: str,
    ) -> tuple[MCPServerPin, MCPToolPin]:
        if not capability:
            raise MCPExecutionError("mcp_capability_required")
        if identity.tenant_id != policy.tenant_id:
            raise MCPExecutionError("mcp_tenant_mismatch")
        if identity.policy_version != policy.policy_version:
            raise MCPExecutionError("mcp_policy_version_mismatch")
        if not (
            identity.tool_registry_version == policy.tool_registry_version == self.manifest.version
        ):
            raise MCPExecutionError("mcp_registry_version_mismatch")
        if identity.model_policy_version != policy.model_policy_version:
            raise MCPExecutionError("mcp_model_policy_version_mismatch")
        if min(budget.max_input_tokens, budget.max_output_tokens, budget.max_cost_krw) < 0:
            raise MCPExecutionError("mcp_budget_invalid")
        server = next((item for item in self.manifest.servers if item.name == server_name), None)
        if server is None:
            raise MCPExecutionError("mcp_server_not_allowlisted")
        pin = next((item for item in server.tools if item.exposed_name == tool_name), None)
        if pin is None or capability not in pin.allowed_capabilities:
            raise MCPExecutionError("mcp_tool_not_allowlisted")
        if pin.estimated_cost_krw > budget.max_cost_krw:
            raise MCPExecutionError("mcp_budget_exhausted")
        return server, pin

    def _connection(
        self,
        server: MCPServerPin,
        identity: RuntimeIdentity,
        tool_call_id: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        headers: dict[str, str] = {}
        for header, credential_ref in server.credential_headers.items():
            secret = self.credential_resolver.resolve(credential_ref, identity.tenant_id)
            if not isinstance(secret, str) or not secret or secret.startswith("cred://"):
                raise MCPExecutionError("mcp_credential_unavailable")
            headers[header] = secret
        headers.update(
            {
                "X-StoreOS-Tenant-ID": identity.tenant_id,
                "X-StoreOS-Run-ID": identity.run_id,
                "X-StoreOS-Tool-Call-ID": tool_call_id,
                "X-StoreOS-Idempotency-Key": idempotency_key,
                "X-StoreOS-Tool-Registry-Version": identity.tool_registry_version,
            }
        )
        if any(not _safe_header_value(value) for value in headers.values()):
            raise MCPExecutionError("mcp_header_value_invalid")
        connection: dict[str, Any] = {
            "transport": "streamable_http",
            "url": server.url,
        }
        if headers:
            connection["headers"] = headers
        return connection

    @staticmethod
    async def _invoke_remote(
        remote: Any,
        arguments: dict[str, Any],
        pin: MCPToolPin,
        *,
        tool_call_id: str,
    ) -> dict[str, Any]:
        tool_input = {
            "type": "tool_call",
            "id": tool_call_id,
            "name": pin.remote_name,
            "args": arguments,
        }
        for attempt in range(pin.max_retries + 1):
            try:
                response = await asyncio.wait_for(
                    remote.ainvoke(tool_input), timeout=pin.timeout_ms / 1000
                )
                if not isinstance(response, ToolMessage):
                    raise MCPExecutionError("mcp_tool_message_required")
                artifact = response.artifact
                if artifact is not None and (
                    not isinstance(artifact, Mapping) or set(artifact) != {"structured_content"}
                ):
                    raise MCPExecutionError("mcp_structured_artifact_invalid")
                structured = (
                    artifact.get("structured_content") if isinstance(artifact, Mapping) else None
                )
                return {
                    "tool_call_id": response.tool_call_id,
                    "name": response.name,
                    "status": response.status,
                    "content": response.content,
                    "structured_content": structured,
                }
            except Exception as exc:
                code = _transport_error_code(exc)
                if code is None:
                    raise
                if attempt >= pin.max_retries:
                    raise MCPExecutionError(code) from exc
                if pin.retry_backoff_ms:
                    await asyncio.sleep(pin.retry_backoff_ms / 1000)
        raise AssertionError("unreachable MCP retry loop")

    @staticmethod
    def _verify_discovery(server: MCPServerPin, pin: MCPToolPin, remote_tools: Any) -> Any:
        if not isinstance(remote_tools, list):
            raise MCPManifestError("MCP discovery did not return a tool list")
        if len(remote_tools) > server.max_discovery_tools:
            raise MCPManifestError("MCP discovery exceeded its pinned response bound")
        by_name: dict[str, Any] = {}
        for tool in remote_tools:
            name = getattr(tool, "name", None)
            if not isinstance(name, str) or name in by_name:
                raise MCPManifestError("MCP discovery returned an invalid or duplicate tool")
            by_name[name] = tool
        expected = {item.remote_name for item in server.tools}
        if set(by_name) != expected:
            raise MCPManifestError("MCP discovery surface differs from the pinned allowlist")
        for tool_pin in server.tools:
            tool = by_name[tool_pin.remote_name]
            schema = _tool_schema(tool)
            if _schema_hash(schema) != tool_pin.input_schema_hash:
                raise MCPManifestError(f"MCP schema drift for {tool_pin.remote_name}")
            metadata = getattr(tool, "metadata", None)
            meta = metadata.get("_meta") if isinstance(metadata, Mapping) else None
            expected_meta = {
                "storeos/serverVersion": server.version,
                "storeos/toolVersion": tool_pin.version,
                "storeos/protocolVersion": server.protocol_version,
                "storeos/sideEffects": tool_pin.side_effects,
                "storeos/idempotent": tool_pin.idempotent,
                "storeos/outputSchemaHash": tool_pin.output_schema_hash,
                "storeos/outputSanitizerPolicy": tool_pin.output_sanitizer_policy_ref,
            }
            if not isinstance(meta, Mapping) or any(
                meta.get(key) != value for key, value in expected_meta.items()
            ):
                raise MCPManifestError(f"MCP version metadata drift for {tool_pin.remote_name}")
        return by_name[pin.remote_name]


def _external_effect_of(pin: MCPToolPin) -> ExternalEffect:
    """고정된 부작용 선언에서 외부 효과 종류를 정한다 (PLAN_70 A6).

    부작용이 없다고 고정된 도구만 '없음'이다. 되돌릴 수 있는 부작용(`reversible`)은 받는 쪽이
    외부 서버이므로 '발송'으로 본다. 지출은 이 매니페스트 형식으로 선언할 수 없다.
    """
    return ExternalEffect.NONE if pin.side_effects == "none" else ExternalEffect.SEND


def build_secure_mcp_runtime(
    manifest: MCPRegistryManifest,
    *,
    storage: StoragePort,
    credential_resolver: CredentialResolver,
    quota: ToolQuotaEnforcer | None,
    audit_sink: AuditSink,
    receipt_key: bytes,
    client_factory: Any | None = None,
) -> SecureMCPRuntime:
    """Composition API; callers may merge these specs into a broader static registry."""

    schemas: dict[str, ToolArgumentSchema] = {}
    specs: dict[str, ToolSpec] = {}
    for server in manifest.servers:
        for pin in server.tools:
            schema = _gateway_schema(pin.input_schema)
            schema_ref = f"schema:mcp:{server.name}:{pin.remote_name}:{pin.version}"
            spec = ToolSpec(
                name=pin.exposed_name,
                category=pin.category,
                action_risk_tier=pin.action_risk_tier,
                args_schema_ref=schema_ref,
                input_schema_hash=schema.hash_for(pin.exposed_name),
                sanitizer_policy_ref="sanitize:mcp:identity",
                external_effect=_external_effect_of(pin),
                allowed_capabilities=pin.allowed_capabilities,
                arguments_schema=pin.input_schema,
            )
            schemas[schema_ref] = schema
            specs[pin.exposed_name] = spec
    sanitizers: Mapping[str, Sanitizer] = MappingProxyType(
        {"sanitize:mcp:identity": lambda arguments: dict(arguments)}
    )
    gateway = StaticToolPolicyGateway(
        registry=StaticToolRegistry(MappingProxyType(specs)),
        schemas=MappingProxyType(schemas),
        sanitizers=sanitizers,
        quota=quota,
        audit_sink=audit_sink,
        receipt_key=receipt_key,
    )
    return SecureMCPRuntime(
        manifest=manifest,
        storage=storage,
        credential_resolver=credential_resolver,
        gateway=gateway,
        client_factory=client_factory or _default_client_factory,
    )


def parse_mcp_manifest(source: Mapping[str, Any]) -> MCPRegistryManifest:
    """Parse reviewed JSON without truthy/string/int coercions at the trust boundary."""

    data = _native_object(source, "MCP manifest")
    _exact_keys(data, {"version", "servers"}, "MCP manifest")
    version = _native_string(data.get("version"), "MCP manifest version")
    servers_value = data.get("servers")
    if not isinstance(servers_value, list):
        raise MCPManifestError("MCP servers must be a native JSON array")
    servers: list[MCPServerPin] = []
    for server_value in servers_value:
        server = _native_object(server_value, "MCP server")
        _exact_keys(
            server,
            {
                "name",
                "url",
                "version",
                "protocol_version",
                "credential_headers",
                "tools",
                "discovery_timeout_ms",
                "max_discovery_tools",
            },
            "MCP server",
            required={"name", "url", "version", "protocol_version", "tools"},
        )
        headers_value = server.get("credential_headers", {})
        headers = _native_object(headers_value, "MCP credential headers")
        if any(
            not isinstance(key, str) or not isinstance(value, str) for key, value in headers.items()
        ):
            raise MCPManifestError("MCP credential headers require native JSON strings")
        tools_value = server.get("tools")
        if not isinstance(tools_value, list):
            raise MCPManifestError("MCP tools must be a native JSON array")
        tools: list[MCPToolPin] = []
        for tool_value in tools_value:
            tool = _native_object(tool_value, "MCP tool")
            _exact_keys(
                tool,
                {
                    "exposed_name",
                    "remote_name",
                    "version",
                    "category",
                    "action_risk_tier",
                    "allowed_capabilities",
                    "input_schema",
                    "input_schema_hash",
                    "output_schema",
                    "output_schema_hash",
                    "trusted_projection_fields",
                    "output_sanitizer_policy_ref",
                    "timeout_ms",
                    "max_output_bytes",
                    "max_projection_bytes",
                    "estimated_cost_krw",
                    "side_effects",
                    "idempotent",
                    "max_retries",
                    "retry_backoff_ms",
                    "reversal_ref",
                },
                "MCP tool",
                required={
                    "exposed_name",
                    "remote_name",
                    "version",
                    "category",
                    "action_risk_tier",
                    "allowed_capabilities",
                    "input_schema",
                    "input_schema_hash",
                    "output_schema",
                    "output_schema_hash",
                    "trusted_projection_fields",
                },
            )
            capabilities = _native_string_array(
                tool.get("allowed_capabilities"), "MCP allowed capabilities"
            )
            projection_fields = _native_string_array(
                tool.get("trusted_projection_fields"), "MCP trusted projection fields"
            )
            tier_value = _native_string(tool.get("action_risk_tier"), "MCP action risk tier")
            try:
                tier = ActionRiskTier(tier_value)
            except ValueError as exc:
                raise MCPManifestError("MCP action risk tier is invalid") from exc
            tools.append(
                MCPToolPin(
                    exposed_name=_native_string(tool.get("exposed_name"), "MCP exposed name"),
                    remote_name=_native_string(tool.get("remote_name"), "MCP remote name"),
                    version=_native_string(tool.get("version"), "MCP tool version"),
                    category=cast(
                        ToolCategory,
                        _native_string(tool.get("category"), "MCP tool category"),
                    ),
                    action_risk_tier=tier,
                    allowed_capabilities=capabilities,
                    input_schema=_native_object(tool.get("input_schema"), "MCP input schema"),
                    input_schema_hash=_native_string(
                        tool.get("input_schema_hash"), "MCP input schema hash"
                    ),
                    output_schema=_native_object(tool.get("output_schema"), "MCP output schema"),
                    output_schema_hash=_native_string(
                        tool.get("output_schema_hash"), "MCP output schema hash"
                    ),
                    trusted_projection_fields=projection_fields,
                    output_sanitizer_policy_ref=_optional_string(
                        tool,
                        "output_sanitizer_policy_ref",
                        _OUTPUT_SANITIZER,
                    ),
                    timeout_ms=_optional_int(tool, "timeout_ms", 30_000),
                    max_output_bytes=_optional_int(tool, "max_output_bytes", 1_048_576),
                    max_projection_bytes=_optional_int(tool, "max_projection_bytes", 16_384),
                    estimated_cost_krw=_optional_int(tool, "estimated_cost_krw", 0),
                    side_effects=cast(
                        Literal["none", "reversible"],
                        _optional_string(tool, "side_effects", "none"),
                    ),
                    idempotent=_optional_bool(tool, "idempotent", True),
                    max_retries=_optional_int(tool, "max_retries", 0),
                    retry_backoff_ms=_optional_int(tool, "retry_backoff_ms", 0),
                    reversal_ref=(
                        _native_string(tool["reversal_ref"], "MCP reversal_ref")
                        if tool.get("reversal_ref") is not None
                        else None
                    ),
                )
            )
        servers.append(
            MCPServerPin(
                name=_native_string(server.get("name"), "MCP server name"),
                url=_native_string(server.get("url"), "MCP server URL"),
                version=_native_string(server.get("version"), "MCP server version"),
                protocol_version=_native_string(
                    server.get("protocol_version"), "MCP protocol version"
                ),
                credential_headers=headers,
                tools=tuple(tools),
                discovery_timeout_ms=_optional_int(server, "discovery_timeout_ms", 10_000),
                max_discovery_tools=_optional_int(server, "max_discovery_tools", 32),
            )
        )
    return MCPRegistryManifest(version=version, servers=tuple(servers))


def schema_hash(schema: Mapping[str, Any]) -> str:
    """Public helper used when producing reviewed, checked-in MCP manifests."""

    return _schema_hash(_json_object(schema, "MCP input schema"))


def _default_client_factory(connections: Mapping[str, Mapping[str, Any]]) -> Any:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    return MultiServerMCPClient(cast(Any, dict(connections)), handle_tool_errors=False)


def _gateway_schema(schema: Mapping[str, Any]) -> ToolArgumentSchema:
    if schema.get("type") != "object" or schema.get("additionalProperties") is not False:
        raise MCPManifestError("MCP input schemas must be closed JSON objects")
    properties = schema.get("properties")
    required = schema.get("required", [])
    if not isinstance(properties, Mapping) or not isinstance(required, list):
        raise MCPManifestError("MCP input schema properties/required are malformed")
    converted: dict[str, JsonTypeName] = {}
    for name, definition in properties.items():
        if not isinstance(name, str) or not isinstance(definition, Mapping):
            raise MCPManifestError("MCP input property is malformed")
        value_type = definition.get("type")
        if value_type not in _JSON_TYPES:
            raise MCPManifestError("MCP input property uses an unsupported JSON type")
        converted[name] = cast(JsonTypeName, value_type)
    if any(not isinstance(item, str) or item not in converted for item in required):
        raise MCPManifestError("MCP required fields must reference declared properties")
    if len(set(cast(list[str], required))) != len(required):
        raise MCPManifestError("MCP required fields must be unique")
    return ToolArgumentSchema(
        properties=MappingProxyType(converted), required=frozenset(cast(list[str], required))
    )


def _tool_schema(tool: Any) -> dict[str, Any]:
    schema = getattr(tool, "args_schema", None)
    if isinstance(schema, Mapping):
        return _json_object(schema, "remote MCP input schema")
    if schema is not None and hasattr(schema, "model_json_schema"):
        return _json_object(schema.model_json_schema(), "remote MCP input schema")
    raise MCPManifestError("remote MCP tool has no inspectable input schema")


def _schema_hash(schema: Mapping[str, Any]) -> str:
    return f"sha256:{hashlib.sha256(_canonical_json(schema)).hexdigest()}"


def _bounded_canonical_output(value: Any, limit: int) -> tuple[bytes, Any]:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    _assert_json(value)
    value = _json_plain(value)
    encoder = json.JSONEncoder(
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    chunks: list[bytes] = []
    size = 0
    for chunk in encoder.iterencode(value):
        encoded = chunk.encode("utf-8")
        size += len(encoded)
        if size > limit:
            raise MCPExecutionError("mcp_output_limit_exceeded")
        chunks.append(encoded)
    payload = b"".join(chunks)
    return payload, json.loads(payload)


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        _json_plain(value),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _json_plain(value: Any) -> Any:
    """Convert immutable JSON containers to encoder-native dict/list containers."""

    if isinstance(value, Mapping):
        return {key: _json_plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_plain(item) for item in value]
    return value


def _json_object(value: Mapping[str, Any], label: str) -> dict[str, Any]:
    try:
        copied = json.loads(_canonical_json(value))
    except (TypeError, ValueError) as exc:
        raise MCPManifestError(f"{label} must be canonical JSON") from exc
    if not isinstance(copied, dict):
        raise MCPManifestError(f"{label} must be a JSON object")
    return copied


def _validate_schema(schema: Mapping[str, Any], label: str) -> None:
    encoded = _canonical_json(schema)
    if len(encoded) > _MAX_SCHEMA_BYTES:
        raise MCPManifestError(f"{label} exceeds the schema size ceiling")
    _assert_json(schema)
    if _contains_key(schema, {"$ref", "$dynamicRef", "$recursiveRef"}):
        raise MCPManifestError(f"{label} cannot resolve external or recursive references")
    try:
        Draft202012Validator.check_schema(dict(schema))
    except SchemaError as exc:
        raise MCPManifestError(f"{label} is not valid JSON Schema") from exc


def _validate_instance(value: Any, schema: Mapping[str, Any], label: str) -> None:
    try:
        Draft202012Validator(dict(schema)).validate(value)
    except ValidationError:
        raise
    except Exception as exc:
        raise MCPExecutionError(f"{label.lower().replace(' ', '_')}_validation_failed") from exc


def _contains_key(value: Any, forbidden: set[str]) -> bool:
    if isinstance(value, Mapping):
        return bool(forbidden.intersection(value)) or any(
            _contains_key(item, forbidden) for item in value.values()
        )
    if isinstance(value, list):
        return any(_contains_key(item, forbidden) for item in value)
    return False


def _trusted_projection(value: Any, pin: MCPToolPin) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MCPExecutionError("mcp_output_schema_mismatch")
    admitted: dict[str, Any] = {}
    quarantined: list[str] = []
    for field_name in pin.trusted_projection_fields:
        if field_name not in value:
            continue
        try:
            admitted[field_name] = _sanitize_projection_value(value[field_name])
        except MCPExecutionError:
            quarantined.append(field_name)
    aggregate_text = " ".join(_projection_strings(admitted))
    if _INSTRUCTION_LIKE.search(aggregate_text) or _SECRET_LIKE.search(aggregate_text):
        raise MCPExecutionError("mcp_projection_aggregate_quarantined")
    return {
        "authority": "reviewed_data_only",
        "sanitizer_policy_ref": pin.output_sanitizer_policy_ref,
        "data": admitted,
        "quarantined_fields": quarantined,
    }


def _sanitize_projection_value(value: Any, depth: int = 0) -> Any:
    if depth > 12:
        raise MCPExecutionError("mcp_projection_nesting_exceeded")
    if value is None or type(value) in {bool, int, float}:
        return value
    if isinstance(value, str):
        normalized = " ".join(value.split())
        if (
            len(normalized.encode("utf-8")) > 4_096
            or _INSTRUCTION_LIKE.search(normalized)
            or _SECRET_LIKE.search(normalized)
        ):
            raise MCPExecutionError("mcp_projection_value_quarantined")
        return normalized
    if isinstance(value, list):
        if len(value) > 100:
            raise MCPExecutionError("mcp_projection_collection_exceeded")
        return [_sanitize_projection_value(item, depth + 1) for item in value]
    if isinstance(value, dict):
        if len(value) > 100 or any(
            not isinstance(key, str) or not _NAME.fullmatch(key) for key in value
        ):
            raise MCPExecutionError("mcp_projection_object_invalid")
        return {
            key: _sanitize_projection_value(item, depth + 1) for key, item in sorted(value.items())
        }
    raise MCPExecutionError("mcp_projection_value_invalid")


def _projection_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [text for item in value for text in _projection_strings(item)]
    if isinstance(value, Mapping):
        return [text for item in value.values() for text in _projection_strings(item)]
    return []


def _store_exact(storage: StoragePort, key: str, data: bytes) -> None:
    stored = storage.put(key, data, content_type="application/json")
    if stored != key:
        raise MCPExecutionError("mcp_storage_ref_mismatch")


def _assert_json(value: Any, depth: int = 0) -> None:
    if depth > 20:
        raise MCPExecutionError("mcp_output_nesting_exceeded")
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise MCPExecutionError("mcp_output_not_json")
        return
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise MCPExecutionError("mcp_output_not_json")
        for item in value.values():
            _assert_json(item, depth + 1)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _assert_json(item, depth + 1)
        return
    raise MCPExecutionError("mcp_output_not_json")


def _effective_output_limit(pinned: int, policy: PolicySnapshot) -> int:
    policy_limit = policy.budget_caps.get("mcp_max_output_bytes", 0)
    if type(policy_limit) is not int or policy_limit < 0:
        raise MCPExecutionError("mcp_output_budget_invalid")
    return min(pinned, policy_limit) if policy_limit else pinned


def _validate_artifact_path(
    identity: RuntimeIdentity,
    server_name: str,
    tool_call_id: str,
) -> None:
    components = (identity.tenant_id, identity.run_id, server_name, tool_call_id)
    if any(
        not _PATH_COMPONENT.fullmatch(component) or component in {".", ".."}
        for component in components
    ):
        raise MCPExecutionError("mcp_artifact_path_invalid")
    projected = (
        f"artifact:mcp:{identity.tenant_id}/agent-runs/{identity.run_id}/mcp/"
        f"projection/{server_name}/{tool_call_id}-{'0' * 64}.json"
    )
    if not _ARTIFACT_REF.fullmatch(projected):
        raise MCPExecutionError("mcp_artifact_ref_invalid")


def _require_exact_int(value: Any, label: str) -> int:
    if type(value) is not int:
        raise MCPManifestError(f"{label} must be a native JSON integer")
    return value


def _native_object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise MCPManifestError(f"{label} must be a native JSON object")
    return dict(value)


def _native_string(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise MCPManifestError(f"{label} must be a native JSON string")
    return value


def _native_string_array(value: Any, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise MCPManifestError(f"{label} must be a native JSON string array")
    return tuple(value)


def _optional_int(source: Mapping[str, Any], key: str, default: int) -> int:
    return _require_exact_int(source[key], f"MCP {key}") if key in source else default


def _optional_bool(source: Mapping[str, Any], key: str, default: bool) -> bool:
    if key not in source:
        return default
    value = source[key]
    if type(value) is not bool:
        raise MCPManifestError(f"MCP {key} must be a native JSON boolean")
    return value


def _optional_string(source: Mapping[str, Any], key: str, default: str) -> str:
    return _native_string(source[key], f"MCP {key}") if key in source else default


def _exact_keys(
    source: Mapping[str, Any],
    allowed: set[str],
    label: str,
    *,
    required: set[str] | None = None,
) -> None:
    unknown = set(source).difference(allowed)
    missing = (required or allowed).difference(source)
    if unknown:
        raise MCPManifestError(f"{label} has unknown fields: {','.join(sorted(unknown))}")
    if missing:
        raise MCPManifestError(f"{label} is missing fields: {','.join(sorted(missing))}")


def _is_opaque_ref(value: str, kind: str) -> bool:
    return bool(re.fullmatch(rf"ref:mcp/{kind}/[A-Za-z0-9_.:/-]{{1,200}}", value))


def _validate_credential_ref(value: str) -> None:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "cred"
        or not parsed.netloc
        or parsed.path in {"", "/"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise MCPManifestError("MCP credentials must be opaque cred:// references")


def _require_name(value: str, label: str) -> None:
    if not _NAME.fullmatch(value):
        raise MCPManifestError(f"{label} name is invalid")


def _safe_header_value(value: str) -> bool:
    return len(value) <= 4096 and all(ord(char) >= 32 and ord(char) != 127 for char in value)
