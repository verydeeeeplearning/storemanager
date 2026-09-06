"""Terraform 과 배포 워크플로가 같은 리소스 집합을 말한다 (PLAN_62 Phase 3).

## 🔴 지금 소유자가 둘이다

`.github/workflows/backend-deploy.yml` 과 `.github/workflows/web-deploy.yml` 이
`gcloud run deploy` 로 서비스와 Job 을 만들고, `infra/terraform/modules/runtime` 이 같은
것을 선언한다. **해소는 GCP 작업 재개 시점이다**(D62-12 로 지금은 보류). 그때 워크플로는
이미지 빌드와 push 까지만 하고 리소스 수렴은 `terraform apply` 가 맡는다.

## 그때까지 무엇이 위험한가

한쪽에만 리소스를 더하는 것이다. 워크플로에 Job 을 하나 더하고 Terraform 에 안 더하면,
나중에 `terraform apply` 로 넘어가는 날 그 Job 이 **조용히 사라진다.** 반대로 Terraform 에만
더하면 그것은 오늘 아무 일도 하지 않으면서 "선언했다" 로 문서에 남는다.

🔒 이 센서는 두 곳을 **이름 집합**으로 대조한다. 이름이 갈라지는 순간 빨개진다.

⚠️ 이름만 본다. 이미지·env·시크릿·CPU 는 보지 않는다. 그것까지 비교하려면 두 표현을
같은 형태로 정규화해야 하는데, 그 정규화 자체가 틀리면 **틀린 근거로 초록**이 된다
([[list-agreement-is-not-correctness]]). 이름 집합은 정규화 없이 비교할 수 있다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

BACKEND_WORKFLOW = Path(".github/workflows/backend-deploy.yml")
WEB_WORKFLOW = Path(".github/workflows/web-deploy.yml")
RUNTIME_TF = Path("infra/terraform/modules/runtime/main.tf")
TFVARS = Path("infra/terraform/envs/prod/terraform.tfvars")

# 워크플로 env 에서 리소스 이름을 담는 키. 이름이 `vars.X || 'default'` 형태다.
_SERVICE_KEYS = ("API_SERVICE", "SANDBOX_CONTROL_SERVICE")
_JOB_KEYS = (
    "MIGRATION_JOB",
    "CHECKPOINTER_SETUP_JOB",
    "RUNTIME_BOOTSTRAP_JOB",
    "GRANTS_INGEST_JOB",
    "DOSSIER_WORKER_JOB",
    "OBSERVATION_JOB",
    "AUTOMATION_JOB",
    "OKF_INGEST_JOB",
    "OKF_PURGE_JOB",
    "SANDBOX_RUNNER_JOB",
)
# Scheduler 는 Job 과 같은 이름을 쓴다. 예외는 tick 하나로, 그것만 서비스를 친다.
_SCHEDULER_ONLY_KEYS = ("TICK_JOB",)

# 🔒 배포 시점에만 도는 Job 셋. 주기 실행이 **없는 것이 설계다.**
#    스키마를 바꾸거나 보호된 baseline 을 심는 일을 cron 에 걸면 배포 순서 밖에서 돈다.
_DEPLOY_TIME_JOB_KEYS = frozenset(
    {"MIGRATION_JOB", "CHECKPOINTER_SETUP_JOB", "RUNTIME_BOOTSTRAP_JOB"}
)

#: 🔴 **세 번째 범주다** (PLAN_65 Phase 4). 샌드박스 러너는 배포 시점 Job 도 주기 Job 도
#:    아니다 - 제어 서비스가 요청을 받을 때마다 친다. 이 범주를 만들지 않으면 아래
#:    `_SCHEDULED_JOB_KEYS` 가 그 Job 에도 Scheduler 를 요구하고, 그 요구를 만족시키면
#:    **아무도 요청하지 않은 샌드박스 실행이 주기적으로 돈다.**
_ON_DEMAND_JOB_KEYS = frozenset({"SANDBOX_RUNNER_JOB"})

_SCHEDULED_JOB_KEYS = tuple(
    key for key in _JOB_KEYS if key not in _DEPLOY_TIME_JOB_KEYS | _ON_DEMAND_JOB_KEYS
)


def _workflow_default(source: str, key: str) -> str:
    """`KEY: ${{ vars.X || 'name' }}` 에서 기본 이름을 뽑는다.

    🔒 `vars.X` 쪽이 아니라 **기본값**을 읽는다. 저장소 변수는 이 레포에 없고, 없을 때
    실제로 쓰이는 이름이 기본값이기 때문이다.
    """
    match = re.search(rf"^\s*{key}:.*?\|\|\s*'([^']+)'", source, re.M)
    assert match is not None, f"워크플로에서 {key} 의 기본 이름을 찾지 못했다"
    return match.group(1)


@pytest.fixture(scope="module")
def prefix() -> str:
    tfvars = TFVARS.read_text(encoding="utf-8")
    match = re.search(r'^\s*service_prefix\s*=\s*"([^"]+)"', tfvars, re.M)
    # tfvars 에 없으면 모듈 기본값이다. 그 기본값의 정본은 envs/prod/variables.tf 다.
    if match is not None:
        return match.group(1)
    variables = Path("infra/terraform/envs/prod/variables.tf").read_text(encoding="utf-8")
    block = variables[variables.index('variable "service_prefix"') :]
    fallback = re.search(r'default\s*=\s*"([^"]+)"', block)
    assert fallback is not None, "service_prefix 의 기본값을 찾지 못했다"
    return fallback.group(1)


@pytest.fixture(scope="module")
def terraform_names(prefix: str) -> dict[str, set[str]]:
    """Terraform 이 선언한 이름을 종류별로 모은다."""
    source = RUNTIME_TF.read_text(encoding="utf-8")

    services = {f"{prefix}-{key}" for key in _for_each_keys(source, "shared_image_services")}
    services.add(f"{prefix}-web")

    jobs = {f"{prefix}-{key}" for key in _for_each_keys(source, "jobs")}

    schedulers = {f"{prefix}-{key}" for key in _for_each_keys(source, "job_schedules")}
    schedulers.add(f"{prefix}-tick")

    return {"services": services, "jobs": jobs, "schedulers": schedulers}


def _for_each_keys(source: str, local_name: str) -> set[str]:
    """`locals` 의 한 지도에서 최상위 키를 뽑는다.

    ⚠️ 중첩된 지도의 키를 함께 세면 안 된다. 중괄호 깊이가 1인 줄에서만 키를 읽는다.
    """
    marker = f"\n  {local_name} = {{"
    start = source.index(marker) + len(marker) - 1
    keys: set[str] = set()
    depth = 0
    for line in source[start:].splitlines():
        opens = line.count("{")
        closes = line.count("}")
        if depth == 1:
            match = re.match(r'\s*"?([A-Za-z][A-Za-z0-9_-]*)"?\s*=\s*\{', line)
            if match:
                keys.add(match.group(1))
        depth += opens - closes
        if depth == 0 and keys:
            break
    assert keys, f"locals.{local_name} 에서 키를 뽑지 못했다"
    return keys


def test_the_service_names_match(terraform_names: dict[str, set[str]]) -> None:
    backend = BACKEND_WORKFLOW.read_text(encoding="utf-8")
    web = WEB_WORKFLOW.read_text(encoding="utf-8")
    workflow = {_workflow_default(backend, key) for key in _SERVICE_KEYS}
    workflow.add(_workflow_default(web, "WEB_SERVICE"))
    # 🔴 worker 는 아직 워크플로에 없다. `/tick` 을 옮긴 것은 코드까지이고, 그 서비스를
    #    실제로 만드는 일은 GCP 작업 재개 시점이다(D62-12). 그 공백을 여기 등재한다.
    #    문서 대신 센서로 적으면 상태가 바뀔 때 갱신이 강제된다.
    expected_gap = {name for name in terraform_names["services"] if name.endswith("-worker")}
    assert len(expected_gap) == 1, "worker 서비스 선언이 사라졌거나 늘었다"

    assert terraform_names["services"] - expected_gap == workflow, (
        f"서비스 이름이 갈라졌다.\n"
        f"  Terraform: {sorted(terraform_names['services'])}\n"
        f"  워크플로 : {sorted(workflow)}\n"
        f"  등재된 공백: {sorted(expected_gap)}\n"
        "한쪽에만 있는 리소스는 `terraform apply` 로 넘어가는 날 조용히 사라지거나, "
        "오늘 아무 일도 하지 않으면서 선언된 것처럼 보인다."
    )


def test_the_job_names_match(terraform_names: dict[str, set[str]]) -> None:
    source = BACKEND_WORKFLOW.read_text(encoding="utf-8")
    workflow = {_workflow_default(source, key) for key in _JOB_KEYS}
    assert terraform_names["jobs"] == workflow, (
        f"Job 이름이 갈라졌다.\n"
        f"  Terraform 에만: {sorted(terraform_names['jobs'] - workflow)}\n"
        f"  워크플로에만  : {sorted(workflow - terraform_names['jobs'])}"
    )


def test_the_scheduler_names_match(terraform_names: dict[str, set[str]]) -> None:
    source = BACKEND_WORKFLOW.read_text(encoding="utf-8")
    workflow = {_workflow_default(source, key) for key in _SCHEDULED_JOB_KEYS}
    workflow |= {_workflow_default(source, key) for key in _SCHEDULER_ONLY_KEYS}
    assert terraform_names["schedulers"] == workflow, (
        f"Scheduler 이름이 갈라졌다.\n"
        f"  Terraform 에만: {sorted(terraform_names['schedulers'] - workflow)}\n"
        f"  워크플로에만  : {sorted(workflow - terraform_names['schedulers'])}\n"
        "🔒 주기 실행이 한쪽에만 있으면 그 배치는 **실패가 아니라 침묵**으로 빠진다."
    )


def test_the_deploy_time_jobs_are_deliberately_unscheduled(
    terraform_names: dict[str, set[str]], prefix: str
) -> None:
    """배포 시점 Job 셋에 Scheduler 가 없는 것이 누락이 아니라 설계인가.

    🔒 스키마 변경과 baseline 프로비저닝을 주기 실행에 걸면 배포와 무관하게 아무 때나
    돈다. 이 셋은 배포 파이프라인이 순서를 지켜 한 번씩 실행한다.

    🥇 **공백을 센서로 등재하는 자리다.** 이것을 산문으로만 적어 두면 누가 "빠졌네" 하고
    Scheduler 를 더할 때 아무것도 막지 않는다([[register-gaps-as-sensors]]).
    """
    unscheduled = {"migrate", "checkpointer-setup", "runtime-bootstrap"}
    for suffix in unscheduled:
        name = f"{prefix}-{suffix}"
        assert name in terraform_names["jobs"], f"{name} Job 선언이 사라졌다"
        assert name not in terraform_names["schedulers"], (
            f"{name} 에 Scheduler 가 붙었다. 이 Job 은 배포 순서 안에서만 돌아야 한다."
        )


def test_the_on_demand_job_is_deliberately_unscheduled(
    terraform_names: dict[str, set[str]], prefix: str
) -> None:
    """샌드박스 러너에 Scheduler 가 없는 것이 누락이 아니라 설계인가.

    🚨 여기 Scheduler 가 붙으면 **아무도 요청하지 않은 샌드박스 실행이 주기적으로 돈다.**
       그 Job 은 신뢰할 수 없는 코드를 돌리는 자리이므로, 주기 실행은 비용 문제가 아니라
       실행 표면이 스스로 열리는 문제다.

    🥇 산문으로만 적어 두면 누가 *"이 Job 만 스케줄이 없네"* 하고 붙일 때 아무것도 막지
       않는다([[register-gaps-as-sensors]]).
    """
    name = f"{prefix}-sandbox-runner"
    assert name in terraform_names["jobs"], f"{name} Job 선언이 사라졌다"
    assert name not in terraform_names["schedulers"], (
        f"{name} 에 Scheduler 가 붙었다. 이 Job 은 제어 서비스가 요청마다 친다."
    )
