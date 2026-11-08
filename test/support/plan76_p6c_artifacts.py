"""Real executable binding for synthetic live qualification; no hand-pinned digest."""

from src.infrastructure.runtime.artifact_manifest import compose_runtime_artifact_manifest
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    load_runtime_artifact_manifest,
)
from src.infrastructure.runtime.executable_digest import current_executable_digest

MODEL = "deepseek-flash"


def bundle():
    return {
        "graph_version": "graph-v1",
        "executable_digest": current_executable_digest(),
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }


def resolver():
    pins = bundle()
    digest = pins.pop("executable_digest")
    encoded = compose_runtime_artifact_manifest(
        [{**pins, "artifact_ref": "known-v1", "capability": "mon03", "model_name": MODEL}],
        deployment_id="plan76-p6c-local-qualification",
        executable_digest=digest,
    )
    manifest = load_runtime_artifact_manifest(
        encoded,
        expected_deployment_id="plan76-p6c-local-qualification",
        expected_executable_digest=digest,
    )
    return RuntimeArtifactResolver(manifest)
