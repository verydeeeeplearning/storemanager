"""PLAN_66 OBS-01/02 Langfuse OSS 배포 계약 센서.

이 센서는 Langfuse Cloud에 연결하거나 실제 자격증명을 사용하지 않는다. 로컬 compose의
이미지·초기화 키 경계와 production 배포의 public/secret 공급 경계를 서로 대조한다.
health 응답이나 파일 존재만으로는 재현 가능한 배포를 증명할 수 없으므로, 이미지 ref와
실제 Secret Manager/환경변수 소비 지점을 함께 읽는다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
COMPOSE = ROOT / "deploy/local/langfuse/compose.yaml"
LOCAL_ENV_EXAMPLE = ROOT / "deploy/local/langfuse/.env.example"
LOCAL_README = ROOT / "deploy/local/langfuse/README.md"
ROOT_ENV_EXAMPLE = ROOT / ".env.example"
BOOTSTRAP = ROOT / "deploy/gcp/bootstrap-production.sh"
TERRAFORM = ROOT / "infra/terraform/envs/prod/main.tf"
WORKFLOW = ROOT / ".github/workflows/backend-deploy.yml"
RUNBOOK = ROOT / "docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md"

EXPECTED_IMAGES = {
    "langfuse-web": "langfuse/langfuse:3.225.2",
    "langfuse-worker": "langfuse/langfuse-worker:3.225.2",
    "postgres": "postgres:16.4",
    "clickhouse": "clickhouse/clickhouse-server:24.3.6.48",
    "redis": "redis:7.2.5",
    "minio": "minio/minio:RELEASE.2024-06-13T22-53-53Z",
}


@pytest.fixture(scope="module")
def compose() -> dict[str, object]:
    assert COMPOSE.is_file(), f"Langfuse compose가 없다: {COMPOSE}"
    parsed = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict), "compose가 YAML object가 아니다"
    return parsed


def test_local_compose_uses_one_explicit_immutable_image_pin_per_service(compose) -> None:
    """web/worker와 저장소가 major/latest/무태그로 떠서 재현성이 바뀌지 않는다."""
    pins = compose.get("x-image-pins")
    services = compose.get("services")
    assert isinstance(pins, dict) and set(pins) == set(EXPECTED_IMAGES)
    assert isinstance(services, dict) and set(services) == set(EXPECTED_IMAGES)

    for service_name, expected in EXPECTED_IMAGES.items():
        service = services[service_name]
        assert isinstance(service, dict)
        assert pins[service_name] == expected
        assert service.get("image") == expected
        assert "${" not in expected
        if "@sha256:" in expected:
            assert re.search(r"@sha256:[0-9a-f]{64}$", expected)
        else:
            image, _, tag = expected.rpartition(":")
            assert image and tag
            assert tag not in {"latest", "3", "7", "16", "24.3"}

    assert pins["langfuse-web"].rsplit(":", 1)[1] == pins["langfuse-worker"].rsplit(":", 1)[1]


def test_compose_separates_server_initialization_keys_from_storeos_client_keys(compose) -> None:
    """headless init의 프로젝트 키가 Store OS 런타임 시크릿으로 굳어지지 않는다."""
    services = compose["services"]
    web_env = services["langfuse-web"]["environment"]
    assert "LANGFUSE_INIT_PROJECT_PUBLIC_KEY" in web_env
    assert "LANGFUSE_INIT_PROJECT_SECRET_KEY" in web_env
    assert "LANGFUSE_PUBLIC_KEY" not in web_env
    assert "LANGFUSE_SECRET_KEY" not in web_env

    compose_text = COMPOSE.read_text(encoding="utf-8")
    assert "LANGFUSE_INIT_PROJECT_SECRET_KEY: ${LANGFUSE_INIT_PROJECT_SECRET_KEY:-" in compose_text
    assert "LANGFUSE_EE_LICENSE_KEY:" not in compose_text

    local_env = LOCAL_ENV_EXAMPLE.read_text(encoding="utf-8")
    assert "LANGFUSE_INIT_PROJECT_PUBLIC_KEY=" in local_env
    assert "LANGFUSE_INIT_PROJECT_SECRET_KEY=" in local_env
    assert "LANGFUSE_POSTGRES_PASSWORD=" in local_env
    assert "LANGFUSE_PUBLIC_KEY=" not in local_env
    assert "LANGFUSE_SECRET_KEY=" not in local_env

    root_env = ROOT_ENV_EXAMPLE.read_text(encoding="utf-8")
    assert "LANGFUSE_PUBLIC_KEY=" in root_env
    assert "LANGFUSE_SECRET_KEY=" in root_env
    assert "LANGFUSE_INIT_PROJECT_SECRET_KEY=" not in root_env


def test_local_stack_limits_exposure_and_disables_both_telemetry_consumers(compose) -> None:
    services = compose["services"]
    assert services["langfuse-web"]["ports"] == ["127.0.0.1:3001:3000"]
    for name in ("langfuse-web", "langfuse-worker"):
        assert services[name]["environment"].get("TELEMETRY_ENABLED") == "false"
    for name in ("postgres", "clickhouse", "redis", "minio"):
        assert not services[name].get("ports")


def test_pending_queue_uses_explicit_persistent_storage(compose) -> None:
    redis = compose["services"]["redis"]
    assert redis["volumes"] == ["langfuse-redis:/data"]
    assert "langfuse-redis" in compose["volumes"]
    command = redis["command"]
    assert isinstance(command, list)
    assert command[command.index("--appendonly") + 1] == "yes"
    assert command[command.index("--appendfsync") + 1] == "everysec"


def test_production_secret_map_contains_only_the_private_project_key() -> None:
    """public key는 vars, secret key는 Secret Manager map에만 존재한다."""
    bootstrap = BOOTSTRAP.read_text(encoding="utf-8")
    terraform = TERRAFORM.read_text(encoding="utf-8")
    workflow = WORKFLOW.read_text(encoding="utf-8")
    runbook = RUNBOOK.read_text(encoding="utf-8")

    assert "LANGFUSE_SECRET_KEY" in bootstrap
    assert "langfuse-secret-key" in bootstrap
    assert re.search(r'LANGFUSE_SECRET_KEY\s*=\s*"langfuse-secret-key"', terraform)
    assert "LANGFUSE_SECRET_KEY" in workflow
    assert "LANGFUSE_SECRET_KEY" in runbook
    assert "LANGFUSE_PUBLIC_KEY: ${{ vars.LANGFUSE_PUBLIC_KEY }}" in workflow
    assert '--set-secrets "$RUNTIME_SECRET_MAP"' in workflow
    assert "${LANGFUSE_SECRET_KEY}" not in workflow

    secret_map = terraform.split("runtime_secret_by_env = {", 1)[1].split("\n  }", 1)[0]
    assert "LANGFUSE_SECRET_KEY" in secret_map
    assert "LANGFUSE_PUBLIC_KEY" not in secret_map


def test_production_preflight_rejects_cloud_and_requires_the_allowlisted_oss_route() -> None:
    """candidate 생성 전에 Cloud·평문·allowlist mismatch가 실패한다."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "LANGFUSE_OTLP_ENDPOINT must be our HTTPS self-host trace route" in workflow
    assert '"cloud.langfuse.com"' in workflow
    assert "LANGFUSE_OTLP_HOSTS contains a non-self-host entry" in workflow
    assert "LANGFUSE_OTLP_HOSTS must contain the endpoint hostname" in workflow
    assert "/api/public/otel/v1/traces" in workflow
    assert "OTEL_EXPORTER_OTLP_HEADERS" not in workflow

    # The application-side validator is the second, runtime-owned guard.
    from src.infrastructure.observability.trace_destination import validated_otlp_endpoint

    with pytest.raises(RuntimeError, match="vendor-hosted|self-host"):
        validated_otlp_endpoint(
            "https://cloud.langfuse.com/api/public/otel/v1/traces",
            env={
                "APP_ENV": "prod",
                "STOREOS_TRACE_SINK_HOSTS": "cloud.langfuse.com",
            },
        )
    endpoint = "https://langfuse.internal.example.com/api/public/otel/v1/traces"
    assert (
        validated_otlp_endpoint(
            endpoint,
            env={
                "APP_ENV": "prod",
                "STOREOS_TRACE_SINK_HOSTS": "langfuse.internal.example.com",
            },
        )
        == endpoint
    )


def test_local_runbook_keeps_oss_and_external_observability_gates_distinct() -> None:
    """compose parse/health는 실제 production 수신·회전·복원을 대신하지 않는다."""
    readme = LOCAL_README.read_text(encoding="utf-8")
    assert re.search(r"Langfuse Cloud나 Enterprise\s+라이선스를 전제로 하지 않는다", readme)
    assert re.search(r"OBS-03/04의\s+외부 검증", readme)
    assert "docker compose --env-file deploy/local/langfuse/.env" in readme
    assert "LANGFUSE_SECRET_KEY`는 secret binding으로만 주입" in readme
