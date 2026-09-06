"""최악의 동시 커넥션이 Cloud SQL 상한을 넘지 않는가 (감사 2026-09-03 · 치명적 #5).

## 🔴 왜 한 파일을 봐서는 보이지 않는가

이 예산은 **세 출처**에 흩어져 있다.

| 항목 | 어디에 있나 |
|---|---|
| api·worker 최대 인스턴스 | `infra/terraform/modules/runtime/variables.tf` |
| Job 종수 | `infra/terraform/modules/runtime/main.tf` 의 `local.jobs` |
| 풀 크기 `STOREOS_DB_POOL_MAX` | `.github/workflows/backend-deploy.yml` (런타임 env 소유자) |
| 등급별 `max_connections` | Cloud SQL 이 등급에서 정한다 |

어느 파일도 나머지를 모른다. 그래서 각 파일이 저마다 합리적인 값을 갖고도 **곱이 상한을
2.4배 넘겼다**(`10×10 + 5×10 + 9×10 = 240` 대 100).

## 🔴 이 수정은 한 번 죽은 값이 됐다

처음에는 `STOREOS_DB_POOL_MAX=3` 을 Terraform `runtime_env` 에 넣었다. 그 뒤 컨테이너
안쪽의 소유권을 워크플로로 옮기자(`test_runtime_config_ownership.py`) Terraform 쪽 값은
런타임에 닿지 않게 됐고, 워크플로에는 그 값이 없었다. 즉 수정은 커밋돼 있는데 효과는 0
이었다. 소유권을 옮길 때 값이 따라오지 않은 것을 **재서** 발견했다. 이 파일은 그것이
다시 일어나지 않게, 런타임의 실제 소유자에서 값을 읽는다.

⚠️ 이 파일은 상한이 *충분한지* 말하지 않는다. 넘지 않는지만 본다.
"""

from __future__ import annotations

import re
from pathlib import Path

RUNTIME_VARIABLES = Path("infra/terraform/modules/runtime/variables.tf")
RUNTIME_MAIN = Path("infra/terraform/modules/runtime/main.tf")
ENV_VARIABLES = Path("infra/terraform/envs/prod/variables.tf")
WORKFLOW = Path(".github/workflows/backend-deploy.yml")

#: Cloud SQL for PostgreSQL 의 등급별 `max_connections` 기본값. 공식 문서의 메모리 구간표를
#: 그대로 옮겼다(2026-09-03 조회). 등급이 표에 없으면 **모른다고 실패**한다 — 추정값으로
#: 통과시키면 이 파일이 지키는 것이 사라진다.
_MAX_CONNECTIONS_BY_TIER: dict[str, int] = {
    "db-custom-1-3840": 100,  # 3.75GB 이상 6GB 미만
    "db-custom-2-7680": 200,  # 6GB 이상 7.5GB 미만
    "db-custom-2-8192": 400,  # 7.5GB 이상 15GB 미만
    "db-custom-4-16384": 500,  # 15GB 이상 30GB 미만
}

#: 운영자 세션과 Postgres 가 superuser 용으로 예약하는 슬롯(`superuser_reserved_connections`
#: 기본 3)을 위해 남겨 두는 여유. 정확히 상한까지 쓰면 장애 때 아무도 접속할 수 없다.
_HEADROOM = 10


def _tf_default(path: Path, name: str) -> str:
    text = path.read_text(encoding="utf-8")
    pattern = rf'variable "{name}"\s*\{{.*?default\s*=\s*"?([^"\n]+?)"?\n'
    match = re.search(pattern, text, re.DOTALL)
    assert match is not None, f"{path} 에서 variable {name!r} 의 default 를 찾지 못했다"
    return match.group(1).strip()


#: 🔒 **데이터베이스에 붙지 않는 Job.** 세면 예산이 없는 커넥션을 있다고 세게 된다.
#:    샌드박스 러너에는 DSN 이 아예 주어지지 않는다 - 그 Job 의 배포 명령에는
#:    `--set-secrets` 가 없고, 그 사실은
#:    `test_backend_deploy_workflow.py::test_the_sandbox_control_service_is_deployed_private`
#:    가 잰다. 이 목록에 이름을 더하려면 그 Job 에도 같은 시험을 먼저 붙여라.
_JOBS_WITHOUT_A_DATABASE = frozenset({"sandbox-runner"})


def _job_names() -> list[str]:
    """`local.jobs` 의 최상위 키.

    🔴 **이 파서는 지도를 하나 더 세고 있었다** (2026-09-06 실측). 여는 중괄호에서 깊이를
       0 으로 시작했기 때문에 `jobs` 의 닫는 중괄호가 종료로 읽히지 않았고, 스캔이 다음
       지도인 `job_schedules` 까지 삼켰다. 그래서 Job 이 9개일 때 15개로 셌다.

    ⚠️ 그 오차는 예산을 **보수적인 쪽으로** 틀리게 했으므로 아무 신호도 내지 않았다. 값이
       상한(100)에 정확히 걸려 있었고, Job 을 하나 더하자 그때서야 빨개졌다. 즉 이 파일이
       그동안 지킨 것은 자기가 지킨다고 말한 것과 달랐다
       ([[list-agreement-is-not-correctness]]).
    """
    text = RUNTIME_MAIN.read_text(encoding="utf-8")
    opening = text.index("{", text.index("\n  jobs = {"))
    depth, end = 1, None
    for index in range(opening + 1, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                end = index
                break
    assert end is not None, "local.jobs 의 끝을 찾지 못했다"
    names = re.findall(r'^\s{4}"([a-z0-9-]+)"\s*=\s*\{', text[opening:end], re.MULTILINE)
    assert len(names) >= 5, f"Job 파서가 {names} 만 찾았다 — 표현이 바뀌었다면 이 추출기를 고쳐라"
    return names


def _database_job_count() -> int:
    return len([name for name in _job_names() if name not in _JOBS_WITHOUT_A_DATABASE])


def _workflow_pool_max() -> int:
    """런타임 env 의 **실제 소유자**에서 읽는다. Terraform 쪽 값은 런타임에 닿지 않는다."""
    text = WORKFLOW.read_text(encoding="utf-8")
    line = re.search(r'runtime_env="\^\|\^(.*?)"\n', text, re.DOTALL)
    assert line is not None, "workflow 에서 runtime_env= 줄을 찾지 못했다"
    match = re.search(r"\|STOREOS_DB_POOL_MAX=(\d+)\|", line.group(1))
    assert match is not None, (
        "워크플로 runtime_env 에 STOREOS_DB_POOL_MAX 가 없다.\n"
        "🔴 코드 기본값은 10 이고, 그러면 최악의 동시 커넥션이 Cloud SQL 상한을 넘는다. "
        "이 값은 한 번 Terraform 에만 있어서 죽은 값이 된 적이 있다 — 런타임 env 의 소유자는 "
        "워크플로다."
    )
    return int(match.group(1))


def test_worst_case_connections_fit_under_the_tier_limit() -> None:
    """🚨 **핵심 단언** — 모든 프로세스가 풀을 꽉 채워도 상한 아래인가."""
    tier = _tf_default(ENV_VARIABLES, "sql_tier")
    assert tier in _MAX_CONNECTIONS_BY_TIER, (
        f"등급 {tier!r} 의 max_connections 를 모른다. 공식 문서에서 확인해 "
        "`_MAX_CONNECTIONS_BY_TIER` 에 넣어라 — 추정으로 통과시키지 않는다."
    )
    limit = _MAX_CONNECTIONS_BY_TIER[tier]

    api = int(_tf_default(RUNTIME_VARIABLES, "api_max_instances"))
    worker = int(_tf_default(RUNTIME_VARIABLES, "worker_max_instances"))
    # 🔒 제어 서비스도 자기 원장에 붙는다. 역할과 DSN 이 다를 뿐 커넥션은 같은 인스턴스에서
    #    센다 - 등급 상한은 데이터베이스 하나의 것이지 역할별이 아니다.
    control = int(_tf_default(RUNTIME_VARIABLES, "sandbox_control_max_instances"))
    jobs = _database_job_count()
    pool = _workflow_pool_max()

    worst = (api + worker + control + jobs) * pool
    assert worst + _HEADROOM <= limit, (
        f"최악의 동시 커넥션 {worst} + 여유 {_HEADROOM} 이 등급 {tier} 의 상한 {limit} 을 넘는다.\n"
        f"  api {api} × {pool} + worker {worker} × {pool} + 제어 {control} × {pool}"
        f" + Job {jobs} × {pool}\n"
        "🔴 api 하나만 상한까지 확장해도 나머지가 *'remaining connection slots are reserved'* "
        "로 붙지 못한다 — 사용자 요청이 몰리는 바로 그때 자율 루프와 배치가 함께 죽는다.\n"
        "셋 중 하나를 하라: 풀을 줄이거나, 인스턴스 상한을 줄이거나, "
        "등급을 올리고 이 표를 갱신하라."
    )


def test_the_budget_check_would_catch_the_original_defect() -> None:
    """🔒 음성 대조 — 감사가 찾은 값(풀 10)을 넣으면 정말 빨개지는가."""
    tier = _tf_default(ENV_VARIABLES, "sql_tier")
    limit = _MAX_CONNECTIONS_BY_TIER[tier]
    api = int(_tf_default(RUNTIME_VARIABLES, "api_max_instances"))
    worker = int(_tf_default(RUNTIME_VARIABLES, "worker_max_instances"))
    control = int(_tf_default(RUNTIME_VARIABLES, "sandbox_control_max_instances"))
    jobs = _database_job_count()

    original = (api + worker + control + jobs) * 10
    assert original > limit, (
        f"코드 기본값 10 으로도 상한 안이다({original} ≤ {limit}). 그러면 이 파일은 아무것도 "
        "지키지 않는다 — 등급이나 인스턴스 수가 바뀌었다면 머리말의 근거를 다시 써라."
    )


def test_the_job_parser_stops_at_the_end_of_the_jobs_map() -> None:
    """🔒 파서 대조 — 이것이 없으면 위 예산이 **틀린 수**로 통과한다.

    🔴 실제로 그랬다. 스캔이 `job_schedules` 까지 삼켜 Job 9개를 15개로 셌고, 그 오차는
       예산을 보수적으로 만들었기 때문에 어떤 시험도 빨개지지 않았다. 같은 이름이 두 번
       나오는지 보면 그 종류의 조용한 삼킴이 다시 서지 않는다 - 두 지도의 키가 겹치기
       때문이다(`grants-ingest` 등 6개가 양쪽에 있다).
    """
    names = _job_names()
    assert "sandbox-runner" in names, "러너 Job 이 목록에서 사라졌다"
    assert len(names) == len(set(names)), f"같은 이름이 두 번 나온다 - 지도를 더 삼켰다: {names}"
