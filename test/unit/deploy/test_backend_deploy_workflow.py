import json
import re
import subprocess
from pathlib import Path

import pytest

WORKFLOW = Path(".github/workflows/backend-deploy.yml")
ROLLBACK = Path("deploy/gcp/restore-production-snapshot.sh")
INGEST_SMOKE_WORKFLOW = Path(".github/workflows/ingest-worker-smoke.yml")


def _bash() -> str:
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    return str(git_bash) if git_bash.is_file() else "bash"


def _source() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _rollback_source() -> str:
    return ROLLBACK.read_text(encoding="utf-8")


def test_rollback_entrypoint_has_valid_bash_syntax() -> None:
    result = subprocess.run(
        [_bash(), "-n", ROLLBACK.as_posix()],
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
    backend_tests = Path(".github/workflows/backend-tests.yml").read_text(encoding="utf-8")
    assert "uses: ./.github/workflows/backend-tests.yml" in source
    assert "--defer-external-approvals-to-production" in backend_tests
    assert "needs: gate" in source
    assert "id-token: write" in source
    assert "google-github-actions/auth@c200f3691d83b41bf9bbd8638997a462592937ed" in source
    assert "service_account: ${{ env.DEPLOY_SERVICE_ACCOUNT }}" in source
    assert "cancel-in-progress: false" in source
    assert "environment: production" in source
    assert "credentials_json" not in source


def test_backend_tests_enforces_non_mock_bff_fastapi_pg_gate() -> None:
    source = Path(".github/workflows/backend-tests.yml").read_text(encoding="utf-8")

    assert 'STOREOS_REQUIRE_BFF_PG: "1"' in source
    assert "pnpm/action-setup@fc06bc1257f339d1d5d8b3a19a8cae5388b55320" in source
    assert "actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020" in source
    assert "pnpm install --frozen-lockfile" in source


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
    # 🔒 manifest 조립은 jq 가 아니라 **스키마 정본과 같은 층**에서 한다
    #    (PLAN_54 C3 Phase 5). 옮긴 것이지 없앤 것이 아니므로, 여기 단언도 따라 옮겼다 —
    #    불변식(digest 재계산·크기 상한·스키마)의 검증은 아래
    #    `test_deploy_artifact_input_cannot_override_the_image_digest` 와
    #    `test/unit/runtime/test_artifact_manifest_composition.py` 가 갖는다.
    assert "python -m src.infrastructure.runtime.artifact_manifest" in source
    assert 'SERVICE_VERSION="$GITHUB_SHA"' in source
    assert "SERVICE_VERSION=${GITHUB_SHA}" in source
    assert " -gt 30720" in source
    assert "scripts/bootstrap_storeos_runtime.py" in source
    assert 'gcloud run jobs execute "$RUNTIME_BOOTSTRAP_JOB"' in source
    assert "MCP_MANIFEST_SECRET_REF=${secret_refs[MCP_MANIFEST_JSON]}" in source
    assert "DEEPSEEK_API_KEY_SECRET_REF=${secret_refs[DEEPSEEK_API_KEY]}" in source
    assert "OPENAI_API_KEY_SECRET_REF=${secret_refs[OPENAI_API_KEY]}" in source
    assert "SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS=300" in source
    assert "HITL_APPROVAL_SWEEP_BATCH_SIZE=100" in source
    assert "DEEPSEEK_TIMEOUT_S=60|DEEPSEEK_MAX_RETRIES=1" in source
    assert "OUTER_RUN_LEASE_SECONDS=600" in source
    assert "OUTER_RUN_LEASE_HEARTBEAT_SECONDS=60" in source
    assert "TICK_LIVE_RUNS_PER_REQUEST=1" in source
    assert "TICK_REQUEST_TIMEOUT_SECONDS=900" in source
    assert "--timeout 900" in source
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
    provider_smoke = source.split(
        "- name: Verify live model providers with the candidate image", 1
    )[1].split("- name: Apply expand migrations", 1)[0]
    assert "scripts/smoke_model_providers.py" in provider_smoke
    assert "DEEPSEEK_API_KEY=${DEEPSEEK_API_KEY_SECRET_REF}" in provider_smoke
    assert "OPENAI_API_KEY=${OPENAI_API_KEY_SECRET_REF}" in provider_smoke
    assert "trap cleanup EXIT" in provider_smoke
    assert 'gcloud run jobs delete "$smoke_job"' in provider_smoke


def test_deploy_artifact_input_cannot_override_the_image_digest() -> None:
    """🔒 digest 는 **배포가 이 이미지에서 계산한 값**이지 설정값이 아니다.

    예전에는 이 불변식을 jq 조각의 모양으로 확인했다("입력 검증 구간에 `executable_digest`
    라는 문자열이 없다"). 조립이 Python 으로 옮겨졌으니 검사도 옮긴다 — 그리고 **문자열
    모양이 아니라 동작으로** 확인한다. 손으로 박은 digest 를 넣어 보고, 거부하는지 본다.

    ⚠️ 이 레포가 겪은 *"리팩터가 센서를 실명시킨다"* 의 자리다. 옮기면서 단언을 지우면
       실패 0건으로 검증이 사라지고, 유일한 흔적은 테스트 수뿐이다.
    """

    from src.infrastructure.runtime.artifact_manifest import (
        compose_runtime_artifact_manifest,
        render_manifest_from_env,
    )
    from src.infrastructure.runtime.artifacts import RuntimeArtifactManifestError

    source = _source()
    # 🔒 **조립 단계만** 본다. 계약 전환 단계는 *예전 리비전의* manifest 를 읽으며
    #    `executable_digest` 를 정당하게 언급하므로, 전체 파일을 대상으로 하면 이 단언은
    #    영원히 빨갛다(실제로 그렇게 한 번 틀렸다 — 열거 범위가 곧 결론이 된다).
    validation_step = source.split("- name: Validate immutable production configuration", 1)[
        1
    ].split("\n      - name:", 1)[0]
    assert "python -m src.infrastructure.runtime.artifact_manifest" in validation_step
    assert "executable_digest" not in validation_step, (
        "배포가 digest 를 문자열로 다루기 시작했다 — 설정이 이미지를 이길 수 있게 된다."
    )

    artifact = {
        "artifact_ref": "mon03-v1",
        "capability": "mon03",
        "graph_version": "graph-v1",
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "model_name": "deepseek-v4-flash",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }
    digest = "sha256:" + "a" * 64
    with pytest.raises(RuntimeArtifactManifestError, match="executable_digest"):
        compose_runtime_artifact_manifest(
            [{**artifact, "executable_digest": "sha256:" + "b" * 64}],
            deployment_id="deploy-sha",
            executable_digest=digest,
        )

    # 양성 대조 — 같은 입력에서 digest 만 빼면 통과한다(위 실패가 다른 이유가 아니다).
    assert digest in compose_runtime_artifact_manifest(
        [artifact], deployment_id="deploy-sha", executable_digest=digest
    )

    # CLI 경로도 digest 를 입력으로 받지 않는다 — env 에 그런 이름이 없다.
    rendered = render_manifest_from_env(
        {
            "RUNTIME_ARTIFACTS_JSON": json.dumps([artifact]),
            "SERVICE_VERSION": "deploy-sha",
            "RUNTIME_EXECUTABLE_DIGEST": "sha256:" + "c" * 64,
        },
        executable_digest=digest,
    )
    assert ("c" * 64) not in rendered and digest in rendered

    env_example = Path(".env.example").read_text(encoding="utf-8")
    assert "schema v2" in env_example
    assert "deployment recomputes executable_digest" in env_example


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
    assert '--uri "${{ steps.rollout.outputs.service_url }}/tick"' in promote
    assert "example.invalid" not in promote
    first_deploy = promote.split("scheduler_staging_args", 1)[1]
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
    assert "steps.contract.outcome != 'success'" in finalizer
    assert "steps.drain.outputs.irreversible != 'true'" in finalizer
    assert "Database changes are forward-only" in finalizer
    assert "automatic schema-v1 rollback is disabled" in finalizer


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
    assert "steps.contract.outcome != 'success'" in source
    assert "steps.drain.outputs.irreversible != 'true'" in source


def test_digest_contract_runs_only_after_cutover_smoke_and_legacy_revision_drain() -> None:
    source = _source()
    expand = source.index("Apply expand migrations with the dedicated job identity")
    candidate = source.index("Deploy a zero-traffic candidate and verify it")
    promote = source.index("Promote candidate, configure Scheduler, and smoke the active route")
    drain = source.index("Retire digest-less revisions after the 100% cutover")
    contract = source.index("Activate the atomic post-drain executable-digest contract")

    assert expand < candidate < promote < drain < contract
    assert "--clear-tags" in source[promote:drain]
    assert "and $active[0].percent == 100" in source[drain:contract]
    assert "RUNTIME_ARTIFACT_MANIFEST_JSON" in source[drain:contract]
    assert "schema_version != 2" in source[drain:contract]
    assert "gcloud run revisions delete" in source[drain:contract]
    assert "scripts/contract_runtime_executable_digest.py" in source[contract:]
    assert "STOREOS_PRODUCTION_RUNTIME_DIGEST_CONTRACT=1" in source[contract:]
    assert source[contract:].count("STOREOS_MIGRATION_DSN=${MIGRATION_SECRET_REF}") >= 1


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
    # Provider smoke, expand/contract migration, checkpointer setup, runtime bootstrap,
    # API candidate, **공고 인입**(PLAN_54 C9 Phase 7), **MON-03 조사 워커**(PLAN_60 P1.3).
    #
    # 🔒 이 수를 세는 이유는 개수 자체가 아니라 **VPC egress 를 빠뜨린 배포가 없는지**다.
    #    Job 을 하나 더하면서 이 줄을 고치지 않으면 여기가 빨개지고, 그때 새 명령이
    #    `--vpc-egress` 를 달았는지 보게 된다.
    assert len(deploy_commands) == 8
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


# ---------------------------------------------------------------------------
# OKF 워커 배포 공백 (PLAN_34 A.12) — 2026-08-19 등재
#
# 🔒 이것은 "아직 안 만든 것" 을 **테스트로 적어 둔 것**이다. 문서에만 적으면 상태가
#    바뀔 때 갱신이 강제되지 않는다 — 실제로 이 공백은 Dockerfile 주석(:106-109)과
#    `AUDIT_remaining_plan_20260817 §11 item 11` 에 이미 적혀 있었는데, 둘 다 읽는
#    사람에게만 보이고 아무것도 막지 않았다.
#
#    인입 파이프라인은 2026-08-19 에 실 워커·실 kp-db 로 관통 검증됐다(PLAN_52).
#    그런데 **운영에서 그것을 돌릴 잡이 없다.** 즉 지금 배포하면 업로드는 큐에
#    쌓이고 아무도 소비하지 않는다 — 실패가 아니라 침묵이다.
# ---------------------------------------------------------------------------

_PRODUCTION_RUN_TARGETS = (
    "API_SERVICE",
    "MIGRATION_JOB",
    "CHECKPOINTER_SETUP_JOB",
    "RUNTIME_BOOTSTRAP_JOB",
    "TICK_JOB",
    # PLAN_54 C9 Phase 7 — 공고 인입 잡. 없어서 `grants_catalog` 가 영원히 비었다.
    "GRANTS_INGEST_JOB",
)
"""`backend-deploy.yml` 이 실제로 만드는 Cloud Run 대상 전부."""

_UNDEPLOYED_WORKERS = (
    "scripts/run_okf_ingest_worker.py",
    "scripts/run_okf_purge_worker.py",
)
"""이미지에는 있고 운영 잡은 없는 워커. 이미지=`deploy/local/ingest-worker/Dockerfile`."""


def test_known_production_run_targets_are_all_declared() -> None:
    """양성 대조 — 아래 공백 단언이 공허하지 않은지 먼저 본다.

    워크플로 구조가 바뀌어 env 이름이 사라지면 "워커가 없다" 와 "아무것도 못 읽었다" 가
    같은 초록이 된다. 알려진 5개가 잡히는지 확인하고 나서 부재를 말한다.
    """
    source = _source()
    missing = [name for name in _PRODUCTION_RUN_TARGETS if f"{name}: " not in source]
    assert not missing, (
        f"알려진 배포 대상을 읽지 못했다: {missing}. 워크플로 구조가 바뀌었다면 "
        "`_PRODUCTION_RUN_TARGETS` 를 먼저 맞춰라 — 그 전에는 아래 부재 단언이 무의미하다"
    )


def test_okf_workers_have_no_production_job_yet() -> None:
    """인입·파기 워커에 운영 Cloud Run Job 이 **아직 없다**는 사실을 고정한다.

    만드는 순간 이 테스트가 빨개진다. 그때 할 일:
      1. 여기서 해당 워커를 `_UNDEPLOYED_WORKERS` 에서 뺀다
      2. `PLAN_34 §A.12` 의 `ingest-job` 스케치를 실제 파라미터로 갱신한다
      3. `PLAN_00 §1.1` PLAN_32 행의 "운영 GCE 배포(A.12)" 잔여를 닫는다
    """
    source = _source()
    deployed = [worker for worker in _UNDEPLOYED_WORKERS if worker in source]
    assert not deployed, (
        f"워커에 운영 배포가 생겼다: {deployed}. 좋은 일이다 — 위 docstring 의 "
        "3단계를 따라 이 목록과 PLAN_34 A.12·PLAN_00 레지스터를 함께 갱신하라"
    )


def test_worker_image_is_never_pushed_to_a_registry_yet() -> None:
    """워커 이미지가 **레지스트리에 올라가지 않는다**는 사실을 고정한다.

    잡이 없다는 것과 이미지가 없다는 것은 다른 공백이고, 배포하려면 둘 다 필요하다.
    `ingest-worker-smoke.yml` 은 build 후 그 자리에서 `docker run` 만 한다 —
    `docker push` 도 `configure-docker` 도 없다(2026-08-19 실측).
    """
    smoke = INGEST_SMOKE_WORKFLOW.read_text(encoding="utf-8")
    assert "docker build" in smoke, (
        "스모크 워크플로가 이미지를 빌드하지 않는다 — 이 테스트의 대상이 사라졌다"
    )
    pushes = [token for token in ("docker push", "pkg.dev", "configure-docker") if token in smoke]
    assert not pushes, (
        f"워커 이미지가 레지스트리로 나가기 시작했다: {pushes}. "
        "그렇다면 `test_okf_workers_have_no_production_job_yet` 도 함께 검토하라 — "
        "이미지만 올리고 잡이 없으면 업로드가 조용히 큐에 쌓인다"
    )
