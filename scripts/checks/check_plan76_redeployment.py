"""Offline promotion preflight; never creates resources or asserts live acceptance."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.checks.check_plan76_cloud_plan import DEFAULT, assess  # noqa: E402
from scripts.db.migrate_storeos import production_workspace_password  # noqa: E402
from src.domain.services.capability_catalog import DEFAULT_REQUIRED_CAPABILITIES  # noqa: E402
from src.infrastructure.deployment_scope import TRIAL_SCOPE, deployment_scope  # noqa: E402
from src.infrastructure.persistence.lab01_rules import (  # noqa: E402
    LAB01_REVIEW_PATHS,
    lab01_trusted_reviewer_keys,
    load_reviewed_lab01_bundle,
    review_target_sha256,
)
from src.infrastructure.runtime.artifacts import (  # noqa: E402
    RuntimeArtifactResolver,
    load_runtime_artifact_manifest,
)
from src.infrastructure.runtime.executable_digest import current_executable_digest  # noqa: E402
from src.infrastructure.workspace_env import (  # noqa: E402
    WORKSPACE_PROVISIONING_DSN_ENV,
    WorkspaceProvisioningConnFactory,
)


def preflight(plan: dict[str, Any], env: Mapping[str, str], *, root: Path = ROOT) -> dict[str, Any]:
    configuration = assess(plan)
    scope = deployment_scope(env)
    digest = current_executable_digest()
    blockers = list(configuration["provisioning_blockers"])
    try:
        load_reviewed_lab01_bundle(root, trusted_reviewer_keys=lab01_trusted_reviewer_keys(env))
        labor_review = True
    except (RuntimeError, OSError, ValueError, TypeError, KeyError):
        labor_review = False
        if scope != TRIAL_SCOPE:
            blockers.append("independent_lab01_signed_review")
    try:
        WorkspaceProvisioningConnFactory(env.get(WORKSPACE_PROVISIONING_DSN_ENV, ""))
        production_workspace_password(env)
        signup_credential = True
    except RuntimeError:
        signup_credential = False
        blockers.append(WORKSPACE_PROVISIONING_DSN_ENV)
    manifest, version = env.get("RUNTIME_ARTIFACT_MANIFEST_JSON"), env.get("SERVICE_VERSION")
    manifest_valid = False
    if manifest and version:
        try:
            parsed = load_runtime_artifact_manifest(
                manifest, expected_deployment_id=version, expected_executable_digest=digest
            )
            RuntimeArtifactResolver(parsed).validate_readiness(
                expected_deployment_id=version,
                required_capabilities=DEFAULT_REQUIRED_CAPABILITIES,
            )
            manifest_valid = True
        except (ValueError, TypeError, KeyError):
            pass
    if not manifest_valid and scope != TRIAL_SCOPE:
        blockers.append("current_image_runtime_artifact_manifest")
    project = plan["gcp"].get("project_id")
    if not project or env.get("IDENTITY_PLATFORM_PROJECT_ID") != project:
        blockers.append("new_trial_auth_project_binding")
    paths = [root / name for name in LAB01_REVIEW_PATHS]
    complete = all(path.is_file() for path in paths)
    if not complete:
        blockers.append("lab01_review_target_files")
    return {
        "configuration_ready_for_api_candidate": not blockers,
        "deployment_scope": scope,
        "labor_review_required_for_this_scope": scope != TRIAL_SCOPE,
        "full_application_qualified": False,
        "blockers": sorted(set(blockers)),
        "network_calls": 0,
        "resource_creations": 0,
        "live_cloud_acceptance_qualified": False,
        "executable_digest": digest,
        "independent_labor_review_verified": labor_review,
        "signup_dsn_identity_valid": signup_credential,
        "runtime_manifest_matches_current_source": manifest_valid,
        "review_target_sha256": review_target_sha256(paths, root=root) if complete else None,
        "review_target_files": list(LAB01_REVIEW_PATHS),
        "boundary": "Configuration and signed-review preflight only; no DB, auth or Agent run.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT)
    parser.add_argument("--require-ready", action="store_true")
    args = parser.parse_args()
    result = preflight(json.loads(args.plan.read_text("utf-8")), os.environ)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if args.require_ready and not result["configuration_ready_for_api_candidate"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
