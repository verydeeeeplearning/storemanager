from pathlib import Path

WORKFLOW = Path(".github/workflows/backend-deploy.yml")


def _source() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_production_deploy_is_gate_bound_keyless_and_serialized() -> None:
    source = _source()
    assert "uses: ./.github/workflows/backend-tests.yml" in source
    assert "needs: gate" in source
    assert "id-token: write" in source
    assert (
        "google-github-actions/auth@c200f3691d83b41bf9bbd8638997a462592937ed"
        in source
    )
    assert "service_account: ${{ env.DEPLOY_SERVICE_ACCOUNT }}" in source
    assert "cancel-in-progress: false" in source
    assert "environment: production" in source
    assert "credentials_json" not in source


def test_production_deploy_uses_digest_migration_candidate_smoke_and_rollback() -> None:
    source = _source()
    assert "image_summary.digest" in source
    assert "STOREOS_PRODUCTION_MIGRATIONS=1" in source
    assert "scripts/setup_storeos_checkpointer.py" in source
    assert 'gcloud run jobs execute "$CHECKPOINTER_SETUP_JOB"' in source
    assert "OPENAI_API_KEY" in source
    assert "KP_DATABASE_URL" in source
    assert "KP_APP_DATABASE_URL" in source
    assert "KP_EMBEDDING_PROVIDER=openai" in source
    assert "KP_EMBEDDING_MODEL=text-embedding-3-small" in source
    assert "KP_EMBEDDING_DIM=1536" in source
    assert "gcloud run jobs execute" in source
    assert "--no-traffic --tag" in source
    assert "jq -e '.status == \"ready\"'" in source
    assert "update-traffic" in source
    assert "trap rollback ERR" in source
    assert "trivy-action" in source
    assert "actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5" in source
    assert "OUTBOX_DISPATCH_ENDPOINT" in source
    assert "OUTBOX_DISPATCH_HMAC_KEY" in source
    assert "TICK_OUTBOX_DISPATCHER=http" in source
    assert "SANDBOX_EXECUTION_PROFILES_JSON" in source
    assert "SANDBOX_CONTROL_CREDENTIAL_REF" in source
    assert "SANDBOX_ALLOWED_NETWORK_HOSTS_JSON" in source
    assert "SANDBOX_ALLOWED_SECRET_REFS_JSON" in source
    assert "RUNTIME_CANARY_RECONCILIATION_ENABLED=true" in source
    assert "RUNTIME_ARTIFACTS_JSON: ${{ vars.RUNTIME_ARTIFACTS_JSON }}" in source
    assert "RUNTIME_BASELINE_ROUTES_JSON: ${{ vars.RUNTIME_BASELINE_ROUTES_JSON }}" in source
    assert "RUNTIME_ARTIFACT_MANIFEST_JSON=${RUNTIME_ARTIFACT_MANIFEST_JSON}" in source
    assert "deployment_id:$deployment_id" in source
    assert 'SERVICE_VERSION=${GITHUB_SHA}' in source
    assert " -gt 30720" in source
    assert "scripts/bootstrap_storeos_runtime.py" in source
    assert 'gcloud run jobs execute "$RUNTIME_BOOTSTRAP_JOB"' in source
    assert "MCP_MANIFEST_SECRET_REF=${secret_refs[MCP_MANIFEST_JSON]}" in source
    assert "MCP_ENABLED=true|SANDBOX_ENABLED=true" in source
    assert (
        '--set-secrets "STOREOS_MIGRATION_DSN=${MIGRATION_SECRET_REF},'
        'MCP_MANIFEST_JSON=${MCP_MANIFEST_SECRET_REF}"'
        in source
    )
    bootstrap = source.split("- name: Provision only missing protected runtime baselines", 1)[
        1
    ].split("- name: Deploy a zero-traffic candidate", 1)[0]
    assert '--set-secrets "$RUNTIME_SECRET_MAP"' not in bootstrap
    assert source.index("scripts/setup_storeos_checkpointer.py") < source.index(
        "scripts/bootstrap_storeos_runtime.py"
    ) < source.index("Deploy a zero-traffic candidate")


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
