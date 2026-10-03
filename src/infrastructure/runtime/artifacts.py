"""Immutable deployment-owned runtime artifact resolution.

The control-plane database may select an artifact, but it cannot make code,
prompts, tools, or policies exist in the running image.  This manifest is the
allowlist shipped with one immutable deployment and is therefore the final
availability authority before a frozen run is executed or promoted.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Protocol

from src.domain.entities.phase2_foundations import VersionBundle
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.capability_catalog import (
    AGENT_RUN_CAPABILITY_IDS,
    CapabilityDefinition,
    require_agent_run_capability,
    require_capability,
)
from src.domain.value_objects.executable_digest import require_executable_digest

MANIFEST_SCHEMA_VERSION = 2
# A private manager proposal may be bound to compiled artifacts before execution
# admission. Readiness and traffic-bearing registry checks still use runnable IDs.
ARTIFACT_CAPABILITY_IDS = AGENT_RUN_CAPABILITY_IDS | frozenset({"mgr01"})


def require_artifact_capability(capability: str) -> CapabilityDefinition:
    return (
        require_capability(capability)
        if capability == "mgr01"
        else require_agent_run_capability(capability)
    )


_MAX_MANIFEST_BYTES = 30 * 1024
_MAX_ARTIFACTS = 32
_MAX_TEXT = 200
MANIFEST_ARTIFACT_FIELDS = frozenset(
    {
        "artifact_ref",
        "capability",
        "graph_version",
        "executable_digest",
        "prompt_version",
        "agent_version",
        "model_name",
        "tool_registry_version",
        "model_policy_version",
        "policy_version",
        "okf_commit_sha",
        "ruleset_version",
    }
)
_BUNDLE_FIELDS = frozenset(
    {
        "graph_version",
        "executable_digest",
        "prompt_version",
        "agent_version",
        "tool_registry_version",
        "model_policy_version",
        "policy_version",
        "okf_commit_sha",
        "ruleset_version",
    }
)
_ROUTABLE_STATUSES = frozenset({"known_good", "canary", "active"})
_COMPILED_IMPLEMENTATION_VERSIONS = {
    "graph_version": frozenset({"g1", "graph-v1"}),
    "prompt_version": frozenset({"p1", "prompt-v1"}),
    "agent_version": frozenset({"a1", "agent-v1"}),
}
_ARTIFACT_KIND_FIELDS = {
    "graph": "graph_version",
    "prompt": "prompt_version",
    "agent": "agent_version",
    "model": "model_name",
    "tool_registry": "tool_registry_version",
    "model_policy": "model_policy_version",
    "policy": "policy_version",
    "okf": "okf_commit_sha",
    "ruleset": "ruleset_version",
}


class RuntimeArtifactManifestError(ValueError):
    """The deployment manifest is malformed or does not describe this image."""


class RuntimePins(Protocol):
    @property
    def graph_version(self) -> str: ...

    @property
    def executable_digest(self) -> str: ...

    @property
    def prompt_version(self) -> str: ...

    @property
    def agent_version(self) -> str: ...

    @property
    def model_name(self) -> str | None: ...

    @property
    def tool_registry_version(self) -> str: ...

    @property
    def model_policy_version(self) -> str: ...

    @property
    def policy_version(self) -> str: ...

    @property
    def okf_commit_sha(self) -> str: ...

    @property
    def ruleset_version(self) -> str: ...


@dataclass(frozen=True)
class RuntimeArtifact:
    artifact_ref: str
    capability: str
    graph_version: str
    executable_digest: str
    prompt_version: str
    agent_version: str
    model_name: str
    tool_registry_version: str
    model_policy_version: str
    policy_version: str
    okf_commit_sha: str
    ruleset_version: str

    def __post_init__(self) -> None:
        require_executable_digest(self.executable_digest)
        definition = require_artifact_capability(self.capability)
        for kind in definition.required_artifact_kinds:
            field = _ARTIFACT_KIND_FIELDS[kind]
            if not getattr(self, field):
                raise ValueError(f"required {kind} artifact is unavailable")

    @property
    def bundle(self) -> VersionBundle:
        return VersionBundle(
            graph_version=self.graph_version,
            executable_digest=self.executable_digest,
            prompt_version=self.prompt_version,
            agent_version=self.agent_version,
            tool_registry_version=self.tool_registry_version,
            model_policy_version=self.model_policy_version,
            policy_version=self.policy_version,
            okf_commit_sha=self.okf_commit_sha,
            ruleset_version=self.ruleset_version,
        )

    @property
    def digest(self) -> str:
        return hashlib.sha256(_canonical(asdict(self))).hexdigest()


@dataclass(frozen=True)
class RuntimeArtifactManifest:
    schema_version: int
    deployment_id: str
    artifacts: tuple[RuntimeArtifact, ...]

    @property
    def digest(self) -> str:
        source = {
            "schema_version": self.schema_version,
            "deployment_id": self.deployment_id,
            "artifacts": [
                asdict(item)
                for item in sorted(
                    self.artifacts, key=lambda item: (item.capability, item.artifact_ref)
                )
            ],
        }
        return hashlib.sha256(_canonical(source)).hexdigest()


class RuntimeArtifactResolver:
    """Resolve only complete artifacts advertised by this deployment."""

    def __init__(self, manifest: RuntimeArtifactManifest) -> None:
        self.manifest = manifest
        self._by_ref = {
            (artifact.capability, artifact.artifact_ref): artifact
            for artifact in manifest.artifacts
        }

    def require(
        self,
        capability: str,
        pins: RuntimePins,
        *,
        artifact_ref: str | None = None,
    ) -> RuntimeArtifact:
        model_name = pins.model_name
        if not isinstance(model_name, str) or not model_name:
            raise VersionUnavailable("runtime model artifact is unavailable")
        return self.require_bundle(
            capability,
            VersionBundle(
                graph_version=pins.graph_version,
                executable_digest=pins.executable_digest,
                prompt_version=pins.prompt_version,
                agent_version=pins.agent_version,
                tool_registry_version=pins.tool_registry_version,
                model_policy_version=pins.model_policy_version,
                policy_version=pins.policy_version,
                okf_commit_sha=pins.okf_commit_sha,
                ruleset_version=pins.ruleset_version,
            ),
            model_name=model_name,
            artifact_ref=artifact_ref,
        )

    def require_bundle(
        self,
        capability: str,
        bundle: VersionBundle,
        *,
        model_name: str,
        artifact_ref: str | None = None,
    ) -> RuntimeArtifact:
        candidates: Sequence[RuntimeArtifact]
        if artifact_ref is not None:
            artifact = self._by_ref.get((capability, artifact_ref))
            candidates = () if artifact is None else (artifact,)
        else:
            candidates = tuple(
                artifact
                for artifact in self.manifest.artifacts
                if artifact.capability == capability
            )
        matches = tuple(
            artifact
            for artifact in candidates
            if artifact.model_name == model_name and artifact.bundle == bundle
        )
        if len(matches) != 1:
            raise VersionUnavailable(
                f"runtime artifact is unavailable in deployment {self.manifest.deployment_id!r}"
            )
        return matches[0]

    def available(
        self,
        capability: str,
        bundle: VersionBundle,
        *,
        model_name: str,
        artifact_ref: str | None = None,
    ) -> bool:
        try:
            self.require_bundle(
                capability,
                bundle,
                model_name=model_name,
                artifact_ref=artifact_ref,
            )
        except VersionUnavailable:
            return False
        return True

    def identity_available(self, capability: str, pins: RuntimePins) -> bool:
        try:
            self.require(capability, pins)
        except VersionUnavailable:
            return False
        return True

    def validate_readiness(
        self,
        *,
        expected_deployment_id: str,
        required_capabilities: Sequence[str],
    ) -> None:
        if self.manifest.deployment_id != expected_deployment_id:
            raise RuntimeArtifactManifestError(
                "runtime artifact manifest deployment_id does not match this revision"
            )
        advertised = {artifact.capability for artifact in self.manifest.artifacts}
        for capability in required_capabilities:
            requirements = require_agent_run_capability(capability).readiness_requirements
            if "runtime_artifact" not in requirements or "active_sensor" not in requirements:
                raise RuntimeArtifactManifestError(
                    "runnable capability lacks runtime artifact/sensor readiness requirements"
                )
        missing = sorted(set(required_capabilities) - advertised)
        if missing:
            raise RuntimeArtifactManifestError(
                f"runtime artifact manifest lacks required capabilities: {', '.join(missing)}"
            )

    def validate_active_registry_rows(
        self,
        rows: Sequence[Mapping[str, Any]],
        *,
        required_routes: Sequence[tuple[str, str]],
    ) -> None:
        """Prove every traffic-bearing DB route exists in this exact deployment."""

        route_rows: dict[tuple[str, str], list[tuple[str, int]]] = {}
        for index, row in enumerate(rows):
            tenant_id = _text(row.get("tenant_id"), f"registry[{index}].tenant_id")
            capability = _text(row.get("capability"), f"registry[{index}].capability")
            if capability not in AGENT_RUN_CAPABILITY_IDS:
                raise RuntimeArtifactManifestError(f"registry[{index}] capability is not canonical")
            status = row.get("status")
            traffic = row.get("traffic_percent")
            if (
                status not in _ROUTABLE_STATUSES
                or type(traffic) is not int
                or not 1 <= traffic <= 100
            ):
                raise RuntimeArtifactManifestError(
                    f"registry[{index}] must be a traffic-bearing routable version"
                )
            artifact_ref = _text(row.get("version"), f"registry[{index}].version")
            model_name = _text(row.get("model_name"), f"registry[{index}].model_name")
            bundle = _registry_bundle(row.get("version_bundle"), index)
            try:
                self.require_bundle(
                    capability,
                    bundle,
                    model_name=model_name,
                    artifact_ref=artifact_ref,
                )
            except VersionUnavailable as exc:
                raise RuntimeArtifactManifestError(
                    f"registry[{index}] advertises an artifact absent from this deployment"
                ) from exc
            route_rows.setdefault((tenant_id, capability), []).append((str(status), traffic))

        required = set(required_routes)
        missing = sorted(required - set(route_rows))
        if missing:
            rendered = ", ".join(f"{tenant}/{capability}" for tenant, capability in missing)
            raise RuntimeArtifactManifestError(
                f"runtime registry lacks required active routes: {rendered}"
            )
        for _route, versions in route_rows.items():
            known_good = sum(status == "known_good" for status, _traffic in versions)
            candidates = sum(status in {"canary", "active"} for status, _traffic in versions)
            total_traffic = sum(traffic for _status, traffic in versions)
            if known_good != 1 or candidates > 1 or total_traffic != 100:
                raise RuntimeArtifactManifestError(
                    "runtime registry route must have one known-good, at most one candidate, "
                    "and exactly 100 percent traffic"
                )


def parse_runtime_artifact_manifest(
    source: Mapping[str, Any],
    *,
    expected_deployment_id: str | None = None,
    expected_executable_digest: str | None = None,
) -> RuntimeArtifactManifest:
    _exact_keys(source, {"schema_version", "deployment_id", "artifacts"}, "manifest")
    schema_version = source.get("schema_version")
    if type(schema_version) is not int or schema_version != MANIFEST_SCHEMA_VERSION:
        raise RuntimeArtifactManifestError("unsupported runtime artifact manifest schema")
    deployment_id = _text(source.get("deployment_id"), "deployment_id")
    if expected_deployment_id is not None and deployment_id != expected_deployment_id:
        raise RuntimeArtifactManifestError(
            "runtime artifact manifest deployment_id does not match this revision"
        )
    if expected_executable_digest is not None:
        try:
            expected_executable_digest = require_executable_digest(
                expected_executable_digest,
                name="expected_executable_digest",
            )
        except ValueError as exc:
            raise RuntimeArtifactManifestError(str(exc)) from exc
    raw_artifacts = source.get("artifacts")
    if not isinstance(raw_artifacts, list) or not 1 <= len(raw_artifacts) <= _MAX_ARTIFACTS:
        raise RuntimeArtifactManifestError(
            f"runtime artifact manifest requires 1..{_MAX_ARTIFACTS} artifacts"
        )
    artifacts: list[RuntimeArtifact] = []
    refs: set[tuple[str, str]] = set()
    fingerprints: set[tuple[str, ...]] = set()
    implementation_bundles: dict[str, VersionBundle] = {}
    manifest_executable_digest: str | None = None
    for index, raw in enumerate(raw_artifacts):
        if not isinstance(raw, dict):
            raise RuntimeArtifactManifestError(f"artifact[{index}] must be an object")
        _exact_keys(raw, MANIFEST_ARTIFACT_FIELDS, f"artifact[{index}]")
        values = {field: _text(raw.get(field), f"artifact[{index}].{field}") for field in raw}
        capability = values["capability"]
        if capability not in ARTIFACT_CAPABILITY_IDS:
            raise RuntimeArtifactManifestError(f"artifact[{index}] capability is not canonical")
        for field, supported in _COMPILED_IMPLEMENTATION_VERSIONS.items():
            if values[field] not in supported:
                raise RuntimeArtifactManifestError(
                    f"artifact[{index}].{field} has no implementation compiled into this image"
                )
        try:
            artifact = RuntimeArtifact(**values)
        except ValueError as exc:
            raise RuntimeArtifactManifestError(
                f"artifact[{index}].executable_digest is not canonical"
            ) from exc
        if (
            expected_executable_digest is not None
            and artifact.executable_digest != expected_executable_digest
        ):
            raise RuntimeArtifactManifestError(
                f"artifact[{index}].executable_digest does not match this image"
            )
        if manifest_executable_digest is None:
            manifest_executable_digest = artifact.executable_digest
        elif artifact.executable_digest != manifest_executable_digest:
            raise RuntimeArtifactManifestError(
                "one image cannot advertise multiple executable digests"
            )
        ref_key = (artifact.capability, artifact.artifact_ref)
        fingerprint = (
            artifact.capability,
            artifact.model_name,
            *asdict(artifact.bundle).values(),
        )
        if ref_key in refs or fingerprint in fingerprints:
            raise RuntimeArtifactManifestError("runtime artifact manifest contains duplicates")
        refs.add(ref_key)
        fingerprints.add(fingerprint)
        deployed_bundle = implementation_bundles.setdefault(capability, artifact.bundle)
        if deployed_bundle != artifact.bundle:
            raise RuntimeArtifactManifestError(
                "one image cannot advertise multiple graph/prompt/agent/tool implementations "
                "for the same capability; deploy implementation changes as a new revision"
            )
        artifacts.append(artifact)
    return RuntimeArtifactManifest(schema_version, deployment_id, tuple(artifacts))


def load_runtime_artifact_manifest(
    raw: str,
    *,
    expected_deployment_id: str | None = None,
    expected_executable_digest: str | None = None,
) -> RuntimeArtifactManifest:
    if not isinstance(raw, str) or not raw or len(raw.encode()) > _MAX_MANIFEST_BYTES:
        raise RuntimeArtifactManifestError("runtime artifact manifest JSON is missing or too large")

    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise RuntimeArtifactManifestError(
                    f"runtime artifact manifest contains duplicate key {key!r}"
                )
            result[key] = value
        return result

    try:
        source = json.loads(raw, object_pairs_hook=unique_object)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeArtifactManifestError("runtime artifact manifest is not valid JSON") from exc
    if not isinstance(source, dict):
        raise RuntimeArtifactManifestError("runtime artifact manifest must be an object")
    return parse_runtime_artifact_manifest(
        source,
        expected_deployment_id=expected_deployment_id,
        expected_executable_digest=expected_executable_digest,
    )


def _text(value: object, name: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > _MAX_TEXT
        or any(ord(char) < 32 for char in value)
    ):
        raise RuntimeArtifactManifestError(f"{name} must be bounded canonical text")
    return value


def _registry_bundle(value: object, index: int) -> VersionBundle:
    if not isinstance(value, Mapping):
        raise RuntimeArtifactManifestError(f"registry[{index}].version_bundle must be an object")
    _exact_keys(value, _BUNDLE_FIELDS, f"registry[{index}].version_bundle")
    return VersionBundle(
        **{
            field: _text(value.get(field), f"registry[{index}].version_bundle.{field}")
            for field in _BUNDLE_FIELDS
        }
    )


def _exact_keys(source: Mapping[str, Any], expected: set[str] | frozenset[str], name: str) -> None:
    if set(source) != set(expected):
        raise RuntimeArtifactManifestError(f"{name} fields do not match the pinned schema")


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
