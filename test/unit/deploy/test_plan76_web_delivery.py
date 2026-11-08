"""H9: the active web target cannot silently return to Cloud Run or bypass checks."""

import json
from pathlib import Path

import yaml


def test_legacy_cloud_run_workflow_cannot_authenticate_or_deploy() -> None:
    workflow = yaml.safe_load(Path(".github/workflows/web-deploy.yml").read_text("utf-8"))
    assert workflow["jobs"]
    assert all(job.get("if") == "${{ false }}" for job in workflow["jobs"].values())


def test_vercel_build_runs_environment_check_before_next_build() -> None:
    config = json.loads(Path("web/vercel.json").read_text("utf-8"))
    assert config["regions"] == ["icn1"]
    assert config["git"]["deploymentEnabled"] is False
    assert config["buildCommand"] == "node scripts/check-deployment.mjs && pnpm build"
    root = json.loads(Path("package.json").read_text("utf-8"))
    assert "web/scripts/check-deployment.test.mjs" in root["scripts"]["verify:web"]


def test_configuration_ci_is_read_only_and_runs_without_deployment_secrets() -> None:
    source = Path(".github/workflows/plan76-deployment-checks.yml").read_text("utf-8")
    workflow = yaml.safe_load(source)
    assert workflow["permissions"] == {"contents": "read"}
    assert "secrets." not in source and "pull_request_target" not in source
    steps = workflow["jobs"]["configuration"]["steps"]
    commands = [step["run"] for step in steps if "run" in step]
    assert commands == [
        "node web/scripts/check-deployment.mjs --repository",
        "node --test web/scripts/check-deployment.test.mjs",
    ]
    assert steps[-1]["if"] == "${{ !cancelled() }}"
