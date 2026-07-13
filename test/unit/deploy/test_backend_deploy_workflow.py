import re
import subprocess
from pathlib import Path

WORKFLOW = Path(".github/workflows/backend-deploy.yml")
ROLLBACK = Path("deploy/gcp/restore-production-snapshot.sh")


def _source() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _rollback_source() -> str:
    return ROLLBACK.read_text(encoding="utf-8")


def test_rollback_entrypoint_has_valid_bash_syntax() -> None:
    result = subprocess.run(
        ["bash", "-n", ROLLBACK.as_posix()],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_production_deploy_requires_explicit_manual_dispatch() -> None:
    trigger = _source().split("concurrency:", 1)[0]
    assert "workflow_dispatch:" in trigger
    assert "push:" not in trigger


def test_production_deploy_is_gate_bound_keyless_and_serialized() -> None:
    source = _source()
    assert "uses: ./.github/workflows/backend-tests.yml" in source
    assert "needs: gate" in source
    assert "id-token: write" in source
    assert "google-github-actions/auth@c200f3691d83b41bf9bbd8638997a462592937ed" in source
    assert "service_account: ${{ env.DEPLOY_SERVICE_ACCOUNT }}" in source
    assert "cancel-in-progress: false" in source
    assert "environment: production" in source
    assert "credentials_json" not in source


def test_production_deploy_uses_digest_migration_candidate_smoke_and_rollback() -> None:
    source = _source()
    assert "image_summary.digest" in source
    assert "STOREOS_PRODUCTION_MIGRATIONS=1" in source
    assert "LAB01_TRUSTED_REVIEWER_KEYS_JSON=${LAB_REVIEW_KEYS_SECRET_REF}" in source
    assert "GCP_LAB_REVIEW_KEYS_SECRET_REF" in source
    assert "scripts/setup_storeos_checkpointer.py" in source
    assert 'gcloud run jobs execute "$CHECKPOINTER_SETUP_JOB"' in source
    assert "OPENAI_API_KEY" in source
    assert "KP_DATABASE_URL" not in source
    assert "KP_APP_DATABASE_URL" in source
    assert "KP_EMBEDDING_PROVIDER=openai" in source
    assert "KP_EMBEDDING_MODEL=text-embedding-3-small" in source
    assert "KP_EMBEDDING_DIM=1536" in source
    assert "gcloud run jobs execute" in source
    assert "--no-traffic --tag" in source
    assert "jq -e '.status == \"ready\"'" in source
    assert "update-traffic" in source
    assert "Restore production after failure or cancellation" in source
    assert "bash deploy/gcp/restore-production-snapshot.sh" in source
    assert "trivy-action" in source
    assert "actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5" in source
    assert "OUTBOX_DISPATCH_ENDPOINT" in source
    assert "OUTBOX_DISPATCH_HMAC_KEY" in source
    assert "STOREOS_ADMIN_DSN" not in source
    assert "TICK_OUTBOX_DISPATCHER=http" in source
    assert "SANDBOX_EXECUTION_PROFILES_JSON" in source
    assert "SANDBOX_CONTROL_CREDENTIAL_REF" in source
    assert "SANDBOX_ALLOWED_NETWORK_HOSTS_JSON" in source
    assert "SANDBOX_ALLOWED_SECRET_REFS_JSON" in source
    assert "RUNTIME_LIVE_DEPENDENCY_PROBES_JSON" in source
    assert "expected_projection_sha256" in source
    assert '.allowed_capabilities == ["readiness"]' in source
    assert "RUNTIME_CANARY_RECONCILIATION_ENABLED=true" in source
    assert "RUNTIME_ARTIFACTS_JSON: ${{ vars.RUNTIME_ARTIFACTS_JSON }}" in source
    assert "RUNTIME_BASELINE_ROUTES_JSON: ${{ vars.RUNTIME_BASELINE_ROUTES_JSON }}" in source
    assert "RUNTIME_ARTIFACT_MANIFEST_JSON=${RUNTIME_ARTIFACT_MANIFEST_JSON}" in source
    assert "deployment_id:$deployment_id" in source
    assert "SERVICE_VERSION=${GITHUB_SHA}" in source
    assert " -gt 30720" in source
    assert "scripts/bootstrap_storeos_runtime.py" in source
    assert 'gcloud run jobs execute "$RUNTIME_BOOTSTRAP_JOB"' in source
    assert "MCP_MANIFEST_SECRET_REF=${secret_refs[MCP_MANIFEST_JSON]}" in source
    assert "contains an unreviewed extra binding" in source
    assert "[1-9][0-9]*" in source
    assert "every runtime route must reference a matching artifact" in source
    assert "length == 5" in source
    assert "MCP_ENABLED=true|SANDBOX_ENABLED=true" in source
    assert (
        '--set-secrets "STOREOS_MIGRATION_DSN=${MIGRATION_SECRET_REF},'
        'MCP_MANIFEST_JSON=${MCP_MANIFEST_SECRET_REF}"' in source
    )
    bootstrap = source.split("- name: Provision only missing protected runtime baselines", 1)[
        1
    ].split("- name: Deploy a zero-traffic candidate", 1)[0]
    assert '--set-secrets "$RUNTIME_SECRET_MAP"' not in bootstrap
    assert (
        source.index("scripts/setup_storeos_checkpointer.py")
        < source.index("scripts/bootstrap_storeos_runtime.py")
        < source.index("Deploy a zero-traffic candidate")
    )


def test_rollback_preserves_full_traffic_and_scheduler_state() -> None:
    source = _source()
    snapshot = source.split("- name: Capture immutable production rollback snapshot", 1)[1].split(
        "- name: Persist rollback snapshot", 1
    )[0]
    rollback = _rollback_source()
    promote = source.split("- name: Promote candidate", 1)[1].split(
        "- name: Restore production", 1
    )[0]

    assert "service-before.json" in snapshot
    assert "service-before.yaml" in snapshot
    assert "service-iam-before.json" in snapshot
    assert 'all($routes[]; ((.revisionName // "") != ""))' in snapshot
    assert "([$routes[].percent] | add) == 100" in snapshot
    assert "sort_by(.percent) | last" not in snapshot
    assert 'gcloud run services replace "$service_yaml"' in rollback
    assert 'gcloud run services set-iam-policy "$API_SERVICE"' in rollback
    assert "service-iam-restore.json" in rollback
    assert "refused to overwrite concurrent Cloud Run IAM drift" in rollback
    assert "service-restored.json" in rollback
    assert "service-iam-restored.json" in rollback
    assert "audience/traffic/tag drift" in rollback
    assert "Cloud Run IAM drift" in rollback
    assert "traffic_revisions" in rollback
    assert "traffic_tags" in rollback
    assert '--to-revisions "$traffic_revisions"' in rollback
    assert '--set-tags "$traffic_tags"' in rollback
    assert "--clear-tags" in rollback
    assert "=100" not in rollback

    assert "scheduler-before.json" in snapshot
    assert 'scheduler_state="$(jq -er' in snapshot
    assert "description,schedule,timeZone,httpTarget,retryConfig,attemptDeadline" in rollback
    assert "cloudscheduler.googleapis.com/v1/${scheduler_name}" in rollback
    assert "Scheduler configuration/state drift" in rollback
    assert 'gcloud scheduler jobs pause "$TICK_JOB"' in promote
    assert 'gcloud scheduler jobs resume "$TICK_JOB"' in promote
    assert '--schedule "0 0 31 2 *"' in promote
    assert "https://example.invalid/store-os-rollout-placeholder" in promote
    first_deploy = promote.split("scheduler_placeholder_args", 1)[1]
    create = 'gcloud scheduler jobs create http "$TICK_JOB"'
    first_deploy = first_deploy[first_deploy.index(create) :]
    assert (
        first_deploy.index(create)
        < first_deploy.index('gcloud scheduler jobs pause "$TICK_JOB"')
        < first_deploy.index('gcloud scheduler jobs update http "$TICK_JOB"')
    )


def test_first_deploy_failure_cleanup_and_rollback_failure_are_explicit() -> None:
    source = _source()
    rollback = _rollback_source()

    assert 'gcloud scheduler jobs delete "$TICK_JOB"' in rollback
    assert 'gcloud run services delete "$API_SERVICE"' in rollback
    assert 'gcloud run revisions delete "$CANDIDATE_REVISION"' in rollback
    assert "|| true" not in rollback
    assert "rollback_failed=1" in rollback
    assert "Rollback incomplete" in rollback
    assert "exit 70" in rollback

    finalizer = source.split("- name: Restore production after failure or cancellation", 1)[
        1
    ].split("  notify:", 1)[0]
    assert "always()" in finalizer
    assert "steps.rollout.outcome != 'skipped'" in finalizer
    assert "steps.commit.outputs.committed != 'true'" in finalizer


def test_snapshot_is_durable_before_mutation_and_cancellation_runs_finalizer() -> None:
    source = _source()
    assert "if: ${{ always() && needs.gate.result == 'success' }}" in source
    assert "timeout-minutes: 240" in source
    assert "timeout-minutes: 15" in source
    assert "timeout-minutes: 20" in source
    assert "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02" in source
    assert "SHA256SUMS" in source
    assert source.index("Persist rollback snapshot before production mutation") < source.index(
        "Deploy a zero-traffic candidate"
    )
    assert "steps.snapshot.outputs.captured == 'true'" in source
    assert "steps.commit.outputs.committed != 'true'" in source


def test_audience_and_iam_mutations_have_an_exact_failure_snapshot() -> None:
    source = _source()
    snapshot = source.split("- name: Capture immutable production rollback snapshot", 1)[1].split(
        "- name: Persist rollback snapshot", 1
    )[0]
    rollout = source.split("- name: Deploy a zero-traffic candidate", 1)[1].split(
        "- name: Promote candidate", 1
    )[0]

    assert "run.googleapis.com/custom-audiences" in snapshot
    assert "service-iam-before.json" in snapshot
    assert "custom_audiences=" in snapshot
    assert "--set-custom-audiences" in rollout
    assert "--allow-unauthenticated" in rollout
    assert "--add-custom-audiences" not in source
    assert "add-iam-policy-binding" not in source
    assert "ignore-unfixed" not in source


def test_private_backends_use_direct_vpc_egress() -> None:
    source = _source()
    assert "GCP_VPC_NETWORK: ${{ vars.GCP_VPC_NETWORK }}" in source
    assert "GCP_VPC_SUBNET: ${{ vars.GCP_VPC_SUBNET }}" in source
    required = source.split("for name in ", 1)[1].split("; do", 1)[0]
    assert "GCP_VPC_NETWORK" in required
    assert "GCP_VPC_SUBNET" in required
    deploy_commands = re.findall(
        r"gcloud run (?:jobs deploy|deploy) .*?--quiet", source, flags=re.DOTALL
    )
    assert len(deploy_commands) == 4
    for command in deploy_commands:
        assert '--network "$GCP_VPC_NETWORK"' in command
        assert '--subnet "$GCP_VPC_SUBNET"' in command
        assert "--vpc-egress private-ranges-only" in command


def test_public_product_api_keeps_exact_tick_oidc_and_discord_cannot_mutate() -> None:
    source = _source()
    assert "--allow-unauthenticated" in source
    assert "--no-allow-unauthenticated" not in source
    assert "--oidc-service-account-email" in source
    assert "--oidc-token-audience" in source
    assert "TICK_AUTH_MODE=google_oidc" in source
    assert "TICK_SHARED_SECRET" not in source
    assert "GCP_APP_DSN_SECRET_REF" in source
    assert "STOREOS_APP_DSN=${APP_DSN_SECRET_REF}" in source
    notify = source.split("  notify:", 1)[1]
    assert "gcloud run deploy" not in notify
    assert "approv" not in notify.lower()
    assert "DISCORD_WEBHOOK_URL: ${{ secrets.DISCORD_WEBHOOK_URL }}" in notify
