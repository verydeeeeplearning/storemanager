import re
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path("deploy/gcp/bootstrap-production.sh")
TEMPLATE = Path("deploy/gcp/production.env.example")


def _bash() -> str:
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    return str(git_bash) if git_bash.is_file() else "bash"


def _source() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def _array(source: str, name: str) -> list[str]:
    body = re.search(rf"readonly -a {name}=\(\n(.*?)\n\)", source, re.DOTALL)
    assert body is not None
    return [line.strip() for line in body.group(1).splitlines()]


def test_bootstrap_is_valid_bash_and_preflights_before_mutation() -> None:
    source = _source()
    result = subprocess.run(
        [_bash(), "-n"], input=source.encode(), capture_output=True, check=False
    )
    assert result.returncode == 0, result.stderr.decode()
    main = source.split("main() {", 1)[1]
    assert main.index("preflight\n") < main.index("enable_apis\n")
    assert 'source "$config_file"' not in source
    assert 'load_config "$config_file"' in source


@pytest.mark.parametrize("duplicate", [False, True])
def test_bootstrap_config_parser_preserves_duplicate_rejection_on_local_bash(
    tmp_path: Path, duplicate: bool
) -> None:
    config = tmp_path / "bootstrap.cfg"
    config.write_text(
        "VPC_SUBNET_CIDR='10.4.0.0/24'\n"
        + ("VPC_SUBNET_CIDR='10.5.0.0/24'\n" if duplicate else ""),
        encoding="utf-8",
    )
    # Only the config parser runs; no bootstrap main, cloud command or mutation.
    loader = _source().split("load_config() {", 1)[1].split("\nvalidate_config()", 1)[0]
    program = (
        "set -euo pipefail\n"
        "die() { printf '%s\\n' \"$*\" >&2; exit 1; }\n"
        "load_config() {" + loader + '\nload_config "$1"\nprintf \'%s\' "$VPC_SUBNET_CIDR"\n'
    )
    result = subprocess.run(
        [_bash(), "-s", "--", str(config)], input=program.encode(), capture_output=True, check=False
    )
    if duplicate:
        assert result.returncode == 1, result.stderr.decode()
        assert "duplicated" in result.stderr.decode()
    else:
        assert result.returncode == 0, result.stderr.decode()
        assert result.stdout.decode() == "10.4.0.0/24"


def test_bootstrap_provisions_main_locked_keyless_identities_and_minimum_roles() -> None:
    source = _source()
    assert 'readonly GITHUB_REPOSITORY="verydeeeeplearning/storemanager"' in source
    assert "assertion.repository=='${GITHUB_REPOSITORY}'" in source
    assert "assertion.ref=='refs/heads/main'" in source
    assert "assertion.sub=='repo:${GITHUB_REPOSITORY}:environment:${GITHUB_ENVIRONMENT}'" in source
    assert "roles/iam.workloadIdentityUser" in source
    assert "roles/run.admin" in source
    assert "roles/cloudscheduler.admin" in source
    assert "roles/artifactregistry.writer" in source
    assert "roles/serviceusage.serviceUsageConsumer" in source
    assert "roles/iam.serviceAccountUser" in source
    assert "roles/iam.serviceAccountTokenCreator" in source
    assert "roles/owner" not in source
    assert "roles/editor" not in source
    assert "service-account keys create" not in source


def test_bootstrap_creates_seoul_only_empty_secrets_with_scoped_access() -> None:
    source = _source()
    expected_runtime_keys = [
        "STOREOS_APP_DSN",
        "STOREOS_WORKSPACE_PROVISIONING_DSN",
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "KP_APP_DATABASE_URL",
        "TOOL_RECEIPT_HMAC_KEY",
        "SUPABASE_URL",
        "SUPABASE_PUBLISHABLE_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        # 🔒 Langfuse OSS 프로젝트 secret key는 API·worker의 Secret Manager binding으로
        #    주입한다. public key는 비밀이 아니므로 GitHub variable에 남긴다.
        "LANGFUSE_SECRET_KEY",
        "MCP_MANIFEST_JSON",
        "STOREOS_SCOPED_CREDENTIALS_JSON",
        "SANDBOX_CONTROL_ENDPOINT",
        "OUTBOX_DISPATCH_HMAC_KEY",
        # PLAN_54 C9 Phase 7 — 공고 인입. 없으면 `grants_catalog` 가 영원히 빈다.
        "BIZINFO_CRTFC_KEY",
        # 🔴 PLAN_60 P7.4 — 이 넷은 조립이 prod 에서 **요구**하는데 목록에 없었다.
        #    ⚠️ 그리고 이 파일이 **네 번째 사본**이다 — 형제 센서
        #    `test_runtime_secret_parity` 의 머리말은 *"세 출처"* 라고 적고 있었고,
        #    그 셋은 서로 완벽히 일치했다. 합의는 옳음의 증거가 아니다.
        #    소비자에서 역추적하는 쪽은 `test_deploy_covers_prod_requirements.py` 다.
        "AT_REST_KEY",
        "STOREOS_PHONE_HASH_PEPPER",
        "NAVER_CLIENT_ID",
        "NAVER_CLIENT_SECRET",
        # ✅ B1 결정(2026-09-04) — 토스페이먼츠 시크릿 키. 벤더명은 시크릿이 아니다.
        "PAYMENT_GATEWAY_API_KEY",
    ]
    assert _array(source, "RUNTIME_SECRET_KEYS") == expected_runtime_keys
    # 🔒 첨자가 아니라 이름으로 가리킨다 — 배열에서 항목을 빼면 `[9]` 가 다른 시크릿을 가리켰다.
    #    (`${…}` 실행 형태만 본다 — 스크립트 주석이 옛 모양을 정당하게 인용한다.)
    assert "${RUNTIME_SECRET_IDS[0]}" not in source
    assert "${RUNTIME_SECRET_IDS[9]}" not in source
    assert 'grant_secret_access "$APP_DSN_SECRET_ID" "$migration_email"' in source
    assert 'grant_secret_access "$MCP_MANIFEST_SECRET_ID" "$migration_email"' in source
    # 🔴 인입 Job 은 migration SA 로 돈다 — 위 루프(api SA)만으로는 키를 못 읽는다.
    #    못 읽으면 실패가 아니라 **매일 0건**이고, 0건은 이 배치에서 정상이다.
    assert 'readonly BIZINFO_SECRET_ID="bizinfo-crtfc-key"' in source
    assert 'grant_secret_access "$BIZINFO_SECRET_ID" "$migration_email"' in source
    assert 'readonly KP_WRITER_SECRET_ID="kp-database-url"' in source
    assert 'revoke_secret_access "$KP_WRITER_SECRET_ID" "$api_email"' in source
    assert 'grant_secret_access "$KP_WRITER_SECRET_ID" "$migration_email"' in source
    assert 'grant_secret_access "$KP_WRITER_SECRET_ID" "$api_email"' not in source
    assert 'secret_version_ref "$KP_WRITER_SECRET_ID" >/dev/null' in source
    assert 'readonly LAB_REVIEW_KEYS_SECRET_ID="lab01-trusted-reviewer-keys"' in source
    assert 'revoke_secret_access "$LAB_REVIEW_KEYS_SECRET_ID" "$api_email"' in source
    assert 'grant_secret_access "$LAB_REVIEW_KEYS_SECRET_ID" "$migration_email"' in source
    assert 'grant_secret_access "$LAB_REVIEW_KEYS_SECRET_ID" "$api_email"' not in source
    assert "--replication-policy=user-managed" in source
    assert '--locations "$REGION"' in source
    assert "roles/secretmanager.secretAccessor" in source
    assert "secrets versions add" not in source
    assert "--data-file" not in source
    assert "secret_version_ref" in source
    assert "--format='value(name)'" in source
    assert ":latest" not in source
    assert "--infrastructure-only" in source
    assert "STOREOS_ADMIN_DSN=" not in source
    assert re.search(r"nvapi-[A-Za-z0-9_-]{20,}", source) is None


def test_bootstrap_sets_complete_github_environment_without_secret_values() -> None:
    source = _source()
    expected = {
        "GCP_PROJECT_ID",
        "GCP_REGION",
        "GCP_WORKLOAD_IDENTITY_PROVIDER",
        "GCP_DEPLOY_SERVICE_ACCOUNT",
        "GCP_API_RUNTIME_SERVICE_ACCOUNT",
        "GCP_MIGRATION_SERVICE_ACCOUNT",
        "GCP_SCHEDULER_SERVICE_ACCOUNT",
        "GCP_ARTIFACT_REPOSITORY",
        "GCP_VPC_NETWORK",
        "GCP_VPC_SUBNET",
        "GCP_API_SERVICE",
        "GCP_WORKER_SERVICE",
        "GCP_MIGRATION_JOB",
        "GCP_CHECKPOINTER_SETUP_JOB",
        "GCP_RUNTIME_BOOTSTRAP_JOB",
        "GCP_TICK_JOB",
        "GCP_TICK_AUDIENCE",
        "GCP_MIGRATION_SECRET_REF",
        "GCP_APP_DSN_SECRET_REF",
        "GCP_LAB_REVIEW_KEYS_SECRET_REF",
        "GCP_RUNTIME_SECRET_MAP",
        "OUTBOX_DISPATCH_ENDPOINT",
        "SANDBOX_CONTROL_CREDENTIAL_REF",
        "SANDBOX_ALLOWED_NETWORK_HOSTS_JSON",
        "SANDBOX_ALLOWED_SECRET_REFS_JSON",
        "SANDBOX_EXECUTION_PROFILES_JSON",
        "RUNTIME_LIVE_DEPENDENCY_PROBES_JSON",
        # PLAN_49 M6.1 — 플래그가 배포 계약 밖에 있으면 배포 후 32개 라우트가 503이다(D-1).
        "PLAN40_ENABLED_FEATURE_FLAGS",
        "RUNTIME_ARTIFACTS_JSON",
        "RUNTIME_BASELINE_ROUTES_JSON",
    }
    here_doc = source.split("done <<EOF\n", 1)[1].split("\nEOF", 1)[0]
    assert {line.split("\t", 1)[0] for line in here_doc.splitlines()} == expected
    assert '--env "$GITHUB_ENVIRONMENT"' in source

    template = TEMPLATE.read_text(encoding="utf-8")
    for key in _array(source, "RUNTIME_SECRET_KEYS"):
        assert f"{key}=" not in template
    assert "KP_DATABASE_URL=" not in template
    assert "STOREOS_MIGRATION_DSN=" not in template
    assert "LAB01_TRUSTED_REVIEWER_KEYS_JSON=" not in template
    assert re.search(r"nvapi-[A-Za-z0-9_-]{20,}", template) is None


def test_bootstrap_uses_custom_direct_vpc_and_idempotent_resource_checks() -> None:
    source = _source()
    assert "--subnet-mode=custom" in source
    assert "roles/compute.networkUser" in source
    assert 'if gcloud compute networks describe "$VPC_NETWORK"' in source
    assert 'if gcloud compute networks subnets describe "$VPC_SUBNET"' in source
    assert 'if ! gcloud artifacts repositories describe "$ARTIFACT_REPOSITORY"' in source
    assert 'if ! gcloud iam service-accounts describe "$email"' in source
    assert 'if gcloud secrets describe "$secret_id"' in source
