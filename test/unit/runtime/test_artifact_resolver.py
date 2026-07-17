from __future__ import annotations

import json
from dataclasses import replace

import pytest
from src.domain.entities.phase2_foundations import VersionBundle
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactManifestError,
    RuntimeArtifactResolver,
    load_runtime_artifact_manifest,
    parse_runtime_artifact_manifest,
)

_DIGEST = "sha256:" + ("1" * 64)
_OTHER_DIGEST = "sha256:" + ("2" * 64)


def _artifact(
    *,
    ref: str = "mon03-v1",
    capability: str = "mon03",
    graph: str = "graph-v1",
) -> dict[str, object]:
    return {
        "artifact_ref": ref,
        "capability": capability,
        "graph_version": graph,
        "executable_digest": _DIGEST,
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "model_name": "z-ai/glm-5.2",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }


def _source(*artifacts: dict[str, object]) -> dict[str, object]:
    return {
        "schema_version": 2,
        "deployment_id": "sha-123",
        "artifacts": list(artifacts or (_artifact(),)),
    }


def _resolver() -> RuntimeArtifactResolver:
    return RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(_source(), expected_deployment_id="sha-123")
    )


def _bundle() -> VersionBundle:
    return VersionBundle(
        graph_version="graph-v1",
        executable_digest=_DIGEST,
        prompt_version="prompt-v1",
        agent_version="agent-v1",
        tool_registry_version="tools-v1",
        model_policy_version="model-policy-v1",
        policy_version="policy-v1",
        okf_commit_sha="okf-v1",
        ruleset_version="rules-v1",
    )


def test_resolver_accepts_only_the_complete_deployed_bundle() -> None:
    resolver = _resolver()

    resolved = resolver.require_bundle(
        "mon03",
        _bundle(),
        model_name="z-ai/glm-5.2",
        artifact_ref="mon03-v1",
    )

    assert resolved.artifact_ref == "mon03-v1"
    assert len(resolved.digest) == len(resolver.manifest.digest) == 64
    for kwargs in (
        {"capability": "exe01"},
        {"model_name": "other/model"},
        {"artifact_ref": "unknown"},
    ):
        call = {
            "capability": "mon03",
            "bundle": _bundle(),
            "model_name": "z-ai/glm-5.2",
            "artifact_ref": "mon03-v1",
            **kwargs,
        }
        with pytest.raises(VersionUnavailable):
            resolver.require_bundle(**call)
    with pytest.raises(VersionUnavailable):
        resolver.require_bundle(
            "mon03",
            replace(_bundle(), graph_version="stale-graph"),
            model_name="z-ai/glm-5.2",
        )
    with pytest.raises(VersionUnavailable):
        resolver.require_bundle(
            "mon03",
            replace(_bundle(), executable_digest=_OTHER_DIGEST),
            model_name="z-ai/glm-5.2",
        )


def test_manifest_parser_is_native_exact_and_deployment_bound() -> None:
    valid = _source()
    assert (
        parse_runtime_artifact_manifest(
            valid, expected_executable_digest=_DIGEST
        ).deployment_id
        == "sha-123"
    )

    malformed = (
        {**valid, "schema_version": True},
        {**valid, "deployment_id": "sha-other"},
        {**valid, "extra": "not-pinned"},
        {**valid, "artifacts": [{**_artifact(), "extra": "not-pinned"}]},
        {**valid, "artifacts": [{**_artifact(), "graph_version": " graph-v1"}]},
        {**valid, "artifacts": [{**_artifact(), "prompt_version": "prompt-v99"}]},
        {**valid, "artifacts": [{**_artifact(), "executable_digest": "sha256:ABC"}]},
    )
    for index, source in enumerate(malformed):
        expected = "sha-123" if index == 1 else None
        with pytest.raises(RuntimeArtifactManifestError):
            parse_runtime_artifact_manifest(source, expected_deployment_id=expected)

    with pytest.raises(RuntimeArtifactManifestError, match="does not match this image"):
        parse_runtime_artifact_manifest(
            valid,
            expected_deployment_id="sha-123",
            expected_executable_digest=_OTHER_DIGEST,
        )


def test_manifest_rejects_duplicate_refs_pins_and_json_keys() -> None:
    duplicate_ref = _artifact()
    duplicate_pins = {**_artifact(), "artifact_ref": "mon03-alias"}
    for duplicate in (duplicate_ref, duplicate_pins):
        with pytest.raises(RuntimeArtifactManifestError, match="duplicates"):
            parse_runtime_artifact_manifest(_source(_artifact(), duplicate))

    raw = json.dumps(_source())
    raw = raw.replace('"schema_version": 2', '"schema_version": 2, "schema_version": 2')
    with pytest.raises(RuntimeArtifactManifestError, match="duplicate key"):
        load_runtime_artifact_manifest(raw)

    with pytest.raises(RuntimeArtifactManifestError, match="too large"):
        load_runtime_artifact_manifest(raw + (" " * (30 * 1024)))

    alternate_model = {
        **_artifact(ref="mon03-v2"),
        "model_name": "nvidia/alternate-model",
    }
    parsed = parse_runtime_artifact_manifest(_source(_artifact(), alternate_model))
    assert len(parsed.artifacts) == 2
    with pytest.raises(RuntimeArtifactManifestError, match="no implementation"):
        parse_runtime_artifact_manifest(
            _source(_artifact(), _artifact(ref="mon03-v3", graph="graph-v2"))
        )
    with pytest.raises(RuntimeArtifactManifestError, match="one image"):
        parse_runtime_artifact_manifest(
            _source(_artifact(), _artifact(ref="mon03-v3", graph="g1"))
        )
    with pytest.raises(RuntimeArtifactManifestError, match="1..32"):
        parse_runtime_artifact_manifest(
            _source(
                *(
                    _artifact(ref=f"mon03-v{index}", graph=f"graph-v{index}")
                    for index in range(33)
                )
            )
        )


def test_readiness_requires_this_revision_and_every_runtime_capability() -> None:
    resolver = _resolver()
    resolver.validate_readiness(
        expected_deployment_id="sha-123", required_capabilities=("mon03",)
    )
    with pytest.raises(RuntimeArtifactManifestError, match="revision"):
        resolver.validate_readiness(
            expected_deployment_id="sha-old", required_capabilities=("mon03",)
        )
    with pytest.raises(RuntimeArtifactManifestError, match="exe01"):
        resolver.validate_readiness(
            expected_deployment_id="sha-123", required_capabilities=("mon03", "exe01")
        )


def test_readiness_requires_active_registry_routes_to_match_deployed_artifacts() -> None:
    resolver = _resolver()
    row = {
        "tenant_id": "tenant-1",
        "capability": "mon03",
        "version": "mon03-v1",
        "model_name": "z-ai/glm-5.2",
        "status": "known_good",
        "traffic_percent": 100,
        "version_bundle": _bundle().__dict__,
    }

    resolver.validate_active_registry_rows(
        (row,), required_routes=(("tenant-1", "mon03"),)
    )

    with pytest.raises(RuntimeArtifactManifestError, match="absent"):
        resolver.validate_active_registry_rows(
            ({**row, "version": "db-only-version"},),
            required_routes=(("tenant-1", "mon03"),),
        )
    with pytest.raises(RuntimeArtifactManifestError, match="100 percent"):
        resolver.validate_active_registry_rows(
            ({**row, "traffic_percent": 99},),
            required_routes=(("tenant-1", "mon03"),),
        )
