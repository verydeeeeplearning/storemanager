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
    # main의 Dependabot v6.0.10 업그레이드와 공식 action.yml의 package.json 기본값을 확인했다.
    assert "pnpm/action-setup@0977fd99725f1db4007ccb2928dbb4e90d06cc86" in source
    assert "actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020" in source
    assert "pnpm install --frozen-lockfile" in source


def test_production_deploy_uses_digest_migration_candidate_smoke_and_rollback() -> None:
    source = _source()
    assert "image_summary.digest" in source
    assert "STOREOS_PRODUCTION_MIGRATIONS=1" in source
    assert "LAB01_TRUSTED_REVIEWER_KEYS_JSON=${LAB_REVIEW_KEYS_SECRET_REF}" in source
    assert "GCP_LAB_REVIEW_KEYS_SECRET_REF" in source
    assert "scripts/db/setup_storeos_checkpointer.py" in source
    assert 'gcloud run jobs execute "$CHECKPOINTER_SETUP_JOB"' in source
    assert "OPENAI_API_KEY" in source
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
    assert "scripts/db/bootstrap_storeos_runtime.py" in source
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
        source.index("scripts/db/setup_storeos_checkpointer.py")
        < source.index("scripts/db/bootstrap_storeos_runtime.py")
        < source.index("Deploy a zero-traffic candidate")
    )
    provider_smoke = source.split(
        "- name: Verify live model providers with the candidate image", 1
    )[1].split("- name: Apply expand migrations", 1)[0]
    assert "scripts/checks/smoke_model_providers.py" in provider_smoke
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
    assert "worker-before.json" in snapshot
    assert "worker-before.yaml" in snapshot
    assert "worker-iam-before.json" in snapshot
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
    assert 'gcloud run services replace "$worker_yaml"' in rollback
    assert 'gcloud run services update-traffic "$WORKER_SERVICE"' in rollback
    assert 'gcloud run services set-iam-policy "$WORKER_SERVICE"' in rollback
    assert 'gcloud run revisions delete "$WORKER_CANDIDATE_REVISION"' in rollback

    assert "scheduler-before.json" in snapshot
    assert 'scheduler_state="$(jq -er' in snapshot
    assert "description,schedule,timeZone,httpTarget,retryConfig,attemptDeadline" in rollback
    assert "cloudscheduler.googleapis.com/v1/${scheduler_name}" in rollback
    assert "Scheduler configuration/state drift" in rollback
    assert 'gcloud scheduler jobs pause "$TICK_JOB"' in promote
    assert 'gcloud scheduler jobs resume "$TICK_JOB"' in promote
    assert '--schedule "0 0 31 2 *"' in promote
    assert '--uri "${{ steps.rollout.outputs.worker_service_url }}/tick"' in promote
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
    assert "scripts/db/contract_runtime_executable_digest.py" in source[contract:]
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
    # API candidate, **공고 인입**(PLAN_54 C9 Phase 7), **MON-03 조사 워커**(PLAN_60 P1.3),
    # **관측 투영**(PLAN_60 P2.6 · 진단 A7).
    #
    # 🔒 이 수를 세는 이유는 개수 자체가 아니라 **VPC egress 를 빠뜨린 배포가 없는지**다.
    #    Job 을 하나 더하면서 이 줄을 고치지 않으면 여기가 빨개지고, 그때 새 명령이
    #    `--vpc-egress` 를 달았는지 보게 된다.
    # ✅ 2026-08-29 에 실제로 그렇게 동작했다 — 관측 투영 Job(A7)·자동화 스케줄러 Job(A4)
    #    ·**OKF 인입/파기 Job 둘**(A10)을 더할 때마다 여기가 빨개졌고, 그 덕에 새
    #    명령의 VPC 3종을 확인하고 넘어갔다.
    # ✅ 2026-09-06 에 또 그렇게 동작했다 — 샌드박스 러너 Job 과 제어 서비스를 더하며
    #    12→14 로 빨개졌고, 두 명령의 VPC 3종을 확인했다(PLAN_65 Phase 4).
    assert len(deploy_commands) == 17
    for command in deploy_commands:
        assert '--network "$GCP_VPC_NETWORK"' in command
        assert '--subnet "$GCP_VPC_SUBNET"' in command
        assert "--vpc-egress private-ranges-only" in command


def test_public_product_api_keeps_exact_tick_oidc_and_discord_cannot_mutate() -> None:
    """🔴 **공개 여부는 파일 전체가 아니라 구간마다 다르다** (2026-09-06 정정).

    예전에는 `--no-allow-unauthenticated` 가 파일 어디에도 없어야 한다고 적었다. 그 규칙은
    배포되는 서비스가 **제품 API 하나뿐일 때** 옳았다. 샌드박스 제어 서비스가 생기면서
    그 전제가 깨졌고, 금지를 그대로 두면 반드시 비공개여야 하는 서비스가 **비공개라고
    선언하지 못한 채** 배포된다 - 규칙의 목적과 정반대다.

    🔒 그래서 판정을 구간으로 나눈다. 제품 API 후보 배포 구간은 공개여야 하고, 샌드박스
       제어 구간은 비공개여야 한다. 양쪽을 함께 재야 한쪽만 뒤집히는 것을 잡는다.
    """
    source = _source()
    rollout = source.split("- name: Deploy a zero-traffic candidate", 1)[1].split(
        "- name: Promote candidate", 1
    )[0]
    api_rollout = rollout.split('gcloud run deploy "$API_SERVICE"', 1)[1].split(
        'gcloud run deploy "$WORKER_SERVICE"', 1
    )[0]
    worker_rollout = rollout.split('gcloud run deploy "$WORKER_SERVICE"', 1)[1]
    assert "--allow-unauthenticated" in api_rollout
    assert "--no-allow-unauthenticated" not in api_rollout
    assert "--no-allow-unauthenticated" in worker_rollout
    assert "--allow-unauthenticated" not in worker_rollout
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
    "WORKER_SERVICE",
    "MIGRATION_JOB",
    "CHECKPOINTER_SETUP_JOB",
    "RUNTIME_BOOTSTRAP_JOB",
    "TICK_JOB",
    # PLAN_54 C9 Phase 7 — 공고 인입 잡. 없어서 `grants_catalog` 가 영원히 비었다.
    "GRANTS_INGEST_JOB",
    "OKF_INGEST_JOB",
    "OKF_PURGE_JOB",
)
"""`backend-deploy.yml` 이 실제로 만드는 Cloud Run 대상 전부."""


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


def test_the_okf_workers_have_production_jobs_and_a_schedule() -> None:
    """✅ **공백이 닫혔다** (2026-08-29, 진단 A10 · 배포 인계 차단 ②).

    종전에 이 자리는 *`test_okf_workers_have_no_production_job_yet`* — 운영 잡이
    **없다**는 사실을 고정하고, 생기는 순간 빨개져 3단계를 지시하는 센서였다.
    🥇 그대로 작동했다: A10 배선이 그것을 터뜨렸고, 그래서 이 파일과
    `PLAN_34 §A.12`·`PLAN_00 §1.1` 을 함께 고치게 됐다([[register-gaps-as-sensors]]).

    🔴 **셋이 함께 있어야 인입이 실제로 돈다** — 진입점 · 잡 · Scheduler. 하나만
    빠져도 증상이 다르고 전부 조용하다(업로드가 `pending` 으로 쌓일 뿐이다).
    """
    source = _source()
    for entrypoint in (
        "scripts/workers/run_okf_ingest_worker.py",
        "scripts/workers/run_okf_purge_worker.py",
    ):
        assert entrypoint in source, f"{entrypoint} 에 운영 Job 이 없다"
    assert "OKF_INGEST_SCHEDULE" in source and "OKF_PURGE_SCHEDULE" in source, (
        "Job 만 있고 Scheduler 가 없으면 아무도 그것을 치지 않는다 — "
        "배포는 성공하고 인입은 영원히 안 돈다"
    )


def test_the_purge_loop_is_never_rarer_than_the_ingest_loop() -> None:
    """🔒 파기가 인입보다 **드물면 안 된다**.

    🔴 파기는 법적 의무이고 비용이 0이다(모델을 안 부른다). 인입은 비싸고 느리다.
    그래서 인입 주기를 늘릴 때 파기까지 같이 늘리는 실수가 자연스럽고, 그 실수는
    **오류가 아니라 지연**으로만 나타난다 — 아무도 말하지 않는다.
    """
    source = _source()

    def _period(name: str) -> int:
        line = next(ln for ln in source.splitlines() if ln.strip().startswith(f"{name}:"))
        cron = line.split("|| ", 1)[1].split("}}", 1)[0].strip().strip("'")
        minute = cron.split()[0]
        return int(minute.split("/")[1]) if minute.startswith("*/") else 60

    ingest = _period("OKF_INGEST_SCHEDULE")
    purge = _period("OKF_PURGE_SCHEDULE")
    assert purge <= ingest, (
        f"파기 주기({purge}분)가 인입({ingest}분)보다 드물다. 파기는 비용 0이고 "
        "GDPR 의무라 인입 뒤에 줄 세우지 않는다."
    )


def test_the_worker_image_is_built_from_its_own_dockerfile_and_pushed() -> None:
    """✅ 이미지 공백도 닫혔다 — 잡과 **다른 공백**이라 따로 본다.

    ⚠️ 잡이 있고 이미지가 없으면 배포가 실패하고, 이미지가 있고 잡이 없으면
    업로드가 조용히 큐에 쌓인다. 증상이 정반대라 한 단언으로 묶지 않는다.

    🔴 **API 이미지로 대신할 수 없다.** 워커 이미지는 MinerU 파서 모델을 빌드
    시점에 굽고 LightRAG 스택을 핀한다 — 그것이 없으면 문서 한 건마다 수백 초의
    다운로드가 붙거나(Cloud Run Job 은 인스턴스가 매번 새로 뜬다) 아예 실패한다.
    """
    source = _source()
    assert "deploy/local/ingest-worker/Dockerfile" in source, (
        "워커 이미지를 전용 Dockerfile 로 빌드하지 않는다 — API 이미지에는 파서가 없다"
    )
    assert "store-os-okf-worker" in source
    assert "steps.worker_image.outputs.ref" in source, (
        "잡이 워커 이미지의 **다이제스트**를 쓰지 않는다 — 태그로 배포하면 같은 이름이 "
        "다른 바이트가 될 수 있다"
    )


def test_the_kp_write_dsn_reaches_only_the_okf_jobs() -> None:
    """🥇 **쓰기 DSN 이 상시 표면으로 넓어지지 않는가.**

    종전 이 자리에는 근거 없는 한 줄(파일 전체에 그 문자열이 없다는 단언)이
    있었다. 그 단언의 **의도**는 *'API 서비스에 KP 쓰기 권한을 주지 않는다'* 이지
    *'이 문자열이 파일에 없다'* 가 아니다 — 그래서 워커 잡을 더하는 정당한 변경이
    그것을 터뜨렸다. 의도 쪽으로 좁힌다.

    🔒 API 는 `KP_APP_DATABASE_URL`(**읽기**)만 받는다. 쓰기 DSN 은 인입·파기 잡
    둘에만 붙는다.
    """
    source = _source()
    api_deploy = source.split('gcloud run deploy "$API_SERVICE"', 1)[1].split("--quiet", 1)[0]
    assert "KP_DATABASE_URL" not in api_deploy, (
        "API 서비스가 KP **쓰기** DSN 을 받는다. 읽기는 `KP_APP_DATABASE_URL` 이고, "
        "쓰기 권한은 인입 워커에만 있어야 한다."
    )
    assert "KP_DATABASE_URL=${KP_INGEST_SECRET_REF}" in source, (
        "워커 잡에 KP 쓰기 DSN 이 없다 — 인입이 조립 단계에서 멈춘다"
    )


def test_the_okf_worker_image_is_not_vulnerability_gated_and_we_said_so() -> None:
    """⚠️ **등재된 결정** — 워커 이미지에는 Trivy 차단을 걸지 않았다.

    API 이미지는 HIGH/CRITICAL 에서 배포를 막는다. 워커 이미지는 torch·MinerU 등
    수 GB 의 ML 스택이라 같은 게이트를 걸면 **우리가 고칠 수 없는 CVE 로 배포가
    상시 막힌다.** 그것은 보안 판단이지 배선 판단이 아니므로 사람이 정해야 한다.

    🔒 그래서 '안 걸었다'를 **문서 대신 테스트로** 적는다. 누가 게이트를 붙이면
    이 단언이 빨개져 결정이 이뤄졌음을 알리고, 안 붙이는 동안에는 그 부재가
    잊히지 않는다([[register-gaps-as-sensors]]).
    """
    source = _source()
    scanned = source.split("trivy-action", 1)[1].split("image-ref:", 1)[1].splitlines()[0]
    assert "steps.image.outputs.tag" in scanned, (
        f"취약점 게이트가 API 이미지를 보지 않는다: {scanned.strip()}"
    )
    assert source.count("trivy-action") == 1, (
        "워커 이미지에도 취약점 게이트가 생겼다. 좋은 일일 수 있지만 **결정**이다 — "
        "ML 스택의 CVE 로 배포가 상시 막힐 수 있으므로, 붙였다면 예외 정책도 함께 "
        "정하고 이 단언을 그 정책으로 바꿔라."
    )


def test_the_smoke_and_the_deploy_build_the_same_worker_image() -> None:
    """🔒 CI 스모크와 운영 배포가 **같은 Dockerfile** 을 본다.

    ⚠️ 갈리면 스모크는 계속 초록인데 운영 이미지만 조용히 달라진다 — 그리고 그
    차이는 **프로덕션 첫 문서**에서만 드러난다. 워커 이미지는 파서 모델을 굽고
    라이브러리를 핀하므로 차이가 곧 다른 결과다.

    🔴 이 단언이 필요해진 것은 A10 이후다. 그전에는 스모크만 이 이미지를 빌드했고,
    `INGEST_SMOKE_WORKFLOW` 는 *배포가 아직 이것을 push 하지 않는다*는 공백을
    등재하는 데 쓰였다. 공백이 닫히면서 그 상수가 놀게 됐으므로 **드리프트**를
    보게 바꾼다 — 쓰지 않는 상수는 다음 사람에게 '검사했다'로 읽힌다.
    """
    dockerfile = "deploy/local/ingest-worker/Dockerfile"
    smoke = INGEST_SMOKE_WORKFLOW.read_text(encoding="utf-8")
    assert dockerfile in smoke, "스모크가 워커 Dockerfile 을 빌드하지 않는다"
    assert dockerfile in _source(), "배포가 스모크와 다른 이미지를 만든다"


def test_the_sandbox_control_service_is_deployed_private() -> None:
    """🚨 **정본 규칙**: 제어 서비스는 인터넷에서 도달할 수 없어야 한다.

    🔴 이 서비스는 신뢰할 수 없는 코드의 실행을 지휘한다. 공개로 열리면 그것은 인터넷에서
       도달 가능한 **임의 코드 실행 요청 표면**이 된다. 공유 비밀이 앞에 있지만, 비밀 하나가
       유일한 방어가 되는 상태와 네트워크에서 도달조차 못 하는 상태는 다르다.

    🔒 러너 Job 이 시크릿을 하나도 받지 않는 것도 함께 잰다. 그 Job 안에서 도는 코드는
       컨테이너의 env 를 전부 읽을 수 있으므로, 거기 실린 시크릿은 실행된 코드에게 준 것과
       같다.
    """
    source = _source()
    step = source.split("- name: Deploy the sandbox runner job and its control service", 1)[
        1
    ].split("- name: Restore production", 1)[0]

    control = step.split('gcloud run deploy "$SANDBOX_CONTROL_SERVICE"', 1)[1]
    assert "--ingress internal" in control
    assert "--no-allow-unauthenticated" in control
    assert '--set-secrets "$SANDBOX_CONTROL_SECRET_MAP"' in control
    assert "$RUNTIME_SECRET_MAP" not in control, (
        "제어 서비스가 제품 시크릿 전체를 마운트한다 - 프로세스를 나눈 의미가 사라진다"
    )

    runner = step.split('gcloud run jobs deploy "$SANDBOX_RUNNER_JOB"', 1)[1].split("--quiet", 1)[0]
    assert "--set-secrets" not in runner, "러너 Job 에 시크릿이 실렸다"
    assert "--max-retries 0" in runner, (
        "재시도가 켜지면 같은 요청이 두 번 실행되는데 원장은 한 번으로 본다"
    )
