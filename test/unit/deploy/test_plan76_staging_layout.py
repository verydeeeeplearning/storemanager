"""Packaging/root checks; provider semantics are tested separately with Terraform mocks."""

from pathlib import Path

import yaml
from src.infrastructure.runtime.executable_digest import (
    EXECUTABLE_BUNDLE_FILES,
    compute_executable_digest,
)

ROOT = Path(__file__).resolve().parents[3]
STAGING = ROOT / "infra/terraform/envs/staging"


def test_staging_has_its_own_remote_state_and_provider_tests():
    assert (STAGING / "main.tf").is_file()
    assert 'backend "gcs"' in (STAGING / "backend.tf").read_text("utf-8")
    assert 'prefix = "plan76/staging"' in (STAGING / "backend.tf").read_text("utf-8")
    tests = (STAGING / "tests/staging.tftest.hcl").read_text("utf-8")
    assert 'mock_provider "google"' in tests
    assert "command = plan" in tests
    assert "command = apply" not in tests


def test_shared_runtime_image_contains_the_actual_dispatcher_entrypoint():
    dockerfile = (ROOT / "deploy/api/Dockerfile").read_text("utf-8")
    assert (
        "COPY scripts/workers/run_agent_dispatcher.py /app/scripts/workers/run_agent_dispatcher.py"
        in dockerfile
    )


def test_dispatcher_entrypoint_is_bound_to_the_executable_identity():
    assert "scripts/workers/run_agent_dispatcher.py" in EXECUTABLE_BUNDLE_FILES


def test_changing_dispatcher_bytes_changes_the_actual_bundle_contract(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/runtime.py").write_text("synthetic source", encoding="utf-8")
    for name in EXECUTABLE_BUNDLE_FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic bundle member", encoding="utf-8")
    before = compute_executable_digest(tmp_path, optional_files=())
    (tmp_path / "scripts/workers/run_agent_dispatcher.py").write_text(
        "changed synthetic dispatcher", encoding="utf-8"
    )
    assert compute_executable_digest(tmp_path, optional_files=()) != before


def test_staging_omits_legacy_surfaces_and_secret_values():
    source = "\n".join(path.read_text("utf-8") for path in STAGING.glob("*.tf"))
    for kind in (
        "google_compute_instance",
        "google_compute_router_nat",
        "google_cloud_scheduler_job",
        "google_secret_manager_secret_version",
        "google_project_iam_binding",
    ):
        assert f'resource "{kind}"' not in source
    assert 'data "google_project"' not in source


def test_provider_tests_are_wired_to_ci_without_cloud_identity_or_apply():
    workflow = yaml.safe_load((ROOT / ".github/workflows/plan76-staging.yml").read_text("utf-8"))
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["mock-plan"]
    assert "environment" not in job and "permissions" not in job
    commands = [step["run"] for step in job["steps"] if "run" in step]
    assert "terraform test -no-color" in commands
    assert any(
        "init -backend=false" in command and "-lockfile=readonly" in command for command in commands
    )
    assert not any(
        "terraform plan" in command or "terraform apply" in command for command in commands
    )
    assert not any("google-github-actions/auth" in step.get("uses", "") for step in job["steps"])


def test_image_context_excludes_local_terraform_state_and_trial_cache():
    patterns = (ROOT / ".dockerignore").read_text("utf-8").splitlines()
    assert {
        "tmp",
        "**/.terraform",
        "**/*.tfstate",
        "**/*.tfstate.*",
        "**/*.tfplan",
        "**/terraform.tfvars",
    } <= set(patterns)
