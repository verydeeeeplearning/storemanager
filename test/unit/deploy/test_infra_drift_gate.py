"""Terraform 표류 게이트의 모양 (PLAN_62 Phase 5 · `.infra` W8).

## 🔴 이 파일이 지키는 것은 "표류가 없다" 가 아니다

⚠️ 표류가 실제로 없는지는 `terraform plan` 만 안다. 그것은 GCP 연결을 요구하고 D62-12 로
접촉이 보류돼 있으므로 **아직 한 번도 돌지 않았다.** 이 파일은 그 대신 *"돌게 됐을 때
표류를 놓치지 않는 모양인가"* 를 지킨다.

그 구별이 중요한 이유는, 조건부 잡이 건너뛰면 GitHub 이 그것을 **초록**으로 그리기
때문이다. 건너뛴 검사와 통과한 검사가 같은 체크 표시로 보이면 *"아무도 보지 않았다"* 가
*"표류가 없다"* 로 읽힌다([[zero-firings-looks-like-idle]]).

## 🔴 종료 코드 하나가 이 게이트의 전부다

`terraform plan -detailed-exitcode` 는 **0=변경 없음 · 1=실패 · 2=변경 있음**을 낸다.
`|| true` 나 `continue-on-error: true` 를 한 번 붙이면 2가 0처럼 보이고, 그 순간 이
워크플로는 아무것도 검사하지 않으면서 초록을 계속 낸다.

🔒 그래서 아래 단언들은 그 우회 경로를 **이름으로** 막는다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOW = Path(".github/workflows/infra-drift.yml")

#: GCP 접촉이 보류된 동안 drift 잡을 재우는 조건. 재개하면 이 값이 채워지고 잡이 선다.
GATE_VARIABLE = "GCP_PROJECT_ID"


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    assert WORKFLOW.exists(), f"{WORKFLOW} 가 없다. 표류 게이트가 사라졌다"
    loaded = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


@pytest.fixture(scope="module")
def source(workflow: dict[str, Any]) -> str:
    """🔴 **원문이 아니라 파싱 결과를 문자열로 되돌려 준다.**

    처음에는 원문을 그대로 읽었는데, 아래 금지어 단언이 그 금지어를 *설명하는 주석*을
    잡아 스스로 실패했다. 워크플로 주석에 `|| true` 를 쓰지 말라고 적는 순간 그 문자열이
    파일에 존재하기 때문이다.

    ⚠️ 그 실패는 시끄러웠으니 다행이었다. 반대 방향이 진짜 위험하다. 주석에 적힌
    설명 문장이 **단언을 만족시켜** 실제 배선이 없는데도 초록이 되는 경우다. 이 세션에서
    같은 종류를 이미 한 번 겪었다(업타임 체크가 `/readyz` 를 피하는 이유를 적은 주석이
    `"/readyz" not in source` 를 통과시켰다).

    🔒 파서는 주석을 버린다. 그래서 여기 남는 것은 **실행되는 것뿐**이다.
    """
    return yaml.safe_dump(workflow, allow_unicode=True, default_flow_style=False)


@pytest.fixture(scope="module")
def plan_run(workflow: dict[str, Any]) -> str:
    """plan 단계의 셸 본문만 꺼낸다.

    ⚠️ 위 `source` 는 substring 검사에는 맞지만 **줄 앵커 정규식에는 못 쓴다.**
    `safe_dump` 가 여러 줄 스칼라를 다시 인코딩하면서 줄머리가 달라진다(실측: 같은
    정규식이 원문에서 3건, 덤프에서 0건). 종료 코드 분기는 줄 단위로 봐야 하므로
    문자열을 여기서 따로 꺼낸다.
    """
    steps = workflow["jobs"]["drift"]["steps"]
    matches = [
        str(step.get("run", ""))
        for step in steps
        if "-detailed-exitcode" in str(step.get("run", ""))
    ]
    assert len(matches) == 1, f"plan 단계를 하나로 특정하지 못했다: {len(matches)}건"
    return matches[0]


def _jobs(workflow: dict[str, Any]) -> dict[str, Any]:
    jobs = workflow.get("jobs")
    assert isinstance(jobs, dict)
    return jobs


def test_validate_runs_without_gcp(workflow: dict[str, Any]) -> None:
    """🔒 문법 검증은 GCP 없이 **오늘부터** 돈다.

    두 잡을 합치면 GCP 가 붙기 전까지 validate 도 함께 잠들고, 그동안 문법이 깨진
    Terraform 이 머지된다.
    """
    validate = _jobs(workflow)["validate"]
    assert "if" not in validate, "validate 에 조건이 붙었다. GCP 없이도 돌아야 한다"

    steps = validate["steps"]
    runs = "\n".join(str(step.get("run", "")) for step in steps)
    # `-backend=false` 가 원격 state 접촉을 막는 유일한 장치다.
    assert runs.count("-backend=false") >= 2, (
        "init 에 -backend=false 가 없으면 원격 state 에 접속하려 하고, "
        "자격증명이 없는 PR 에서 그것은 문법 오류와 구별되지 않는 실패가 된다"
    )


def test_every_module_is_validated_individually(source: str) -> None:
    """🔴 환경 하나만 검증하면 **호출되지 않는 모듈**의 오류가 통과한다.

    이 레포에는 그런 모듈이 실제로 있다.
    """
    assert "infra/terraform/modules/*/" in source, (
        "모듈을 개별 검증하는 루프가 없다. 아직 배선되지 않은 모듈이 검증 사각지대가 된다"
    )


def test_the_plan_step_uses_detailed_exitcode(plan_run: str) -> None:
    assert "-detailed-exitcode" in plan_run, (
        "-detailed-exitcode 가 없으면 plan 은 변경이 있어도 0을 낸다. 표류를 볼 수 없다"
    )


def test_the_drift_step_never_swallows_the_exit_code(source: str) -> None:
    """🔴 이 게이트를 무력화하는 데 필요한 것은 **한 줄**이다.

    `|| true` 도, `continue-on-error: true` 도 종료 코드 2를 0으로 바꾼다. 그러면
    워크플로는 계속 초록이면서 아무것도 검사하지 않는다.
    """
    forbidden = {
        "|| true": "종료 코드를 통째로 삼킨다",
        "continue-on-error": "잡의 실패를 성공으로 보고한다",
        "terraform_wrapper: true": "wrapper 가 종료 코드를 가공한다",
    }
    found = [f"{needle} ({why})" for needle, why in forbidden.items() if needle in source]
    assert not found, f"표류 판정을 무력화하는 표현이 있다: {found}"

    # setup-terraform 의 wrapper 는 **기본값이 true** 다. 명시적으로 꺼야 한다.
    assert source.count("terraform_wrapper: false") >= 2, (
        "setup-terraform 의 wrapper 는 기본이 켜짐이고, 켜지면 종료 코드가 가공된다"
    )


def test_exit_code_two_is_treated_as_failure(plan_run: str) -> None:
    """0·1·2 가 서로 다른 사건이므로 분기가 셋이어야 한다.

    ⚠️ 특히 1(plan 실패)을 통과로 접으면 **판정 불가**가 *"표류 없음"* 이 된다.
    """
    case_arms = re.findall(r"^\s*(0|2|\*)\)", plan_run, flags=re.MULTILINE)
    assert set(case_arms) == {"0", "2", "*"}, (
        f"plan 종료 코드 분기가 0·2·기타 셋이 아니다: {case_arms}"
    )


def test_the_case_switches_on_the_real_exit_code(plan_run: str) -> None:
    """🔴 분기가 있다는 것과 **진짜 종료 코드로** 분기한다는 것은 다른 문장이다.

    뮤테이션으로 확인했다: `code=$?` 를 `code=0` 으로 바꾸면 case 문 세 갈래가 그대로
    남아 있는데도 표류가 영원히 0으로 판정된다. 모양만 보는 단언은 그것을 놓친다.

    ⚠️ `$?` 는 **직전 명령의 코드**다. plan 과 그 대입 사이에 명령이 하나라도 끼면
    (`echo` 한 줄이라도) 그 명령의 코드를 읽게 되고, 그 값은 거의 항상 0이다.
    """
    lines = plan_run.splitlines()
    plan_starts = [i for i, line in enumerate(lines) if "-chdir" in line and " plan" in line]
    assert len(plan_starts) == 1, f"plan 호출을 하나로 특정하지 못했다: {plan_starts}"

    index = plan_starts[0]
    while lines[index].rstrip().endswith("\\"):  # 줄바꿈 이어쓰기를 건넌다
        index += 1

    following = next(line.strip() for line in lines[index + 1 :] if line.strip())
    match = re.fullmatch(r"(\w+)=\$\?", following)
    assert match, (
        f"plan 바로 다음 줄이 종료 코드 대입이 아니다: {following!r}. "
        "$? 는 직전 명령의 코드이므로 사이에 명령이 끼면 plan 의 코드를 잃는다"
    )

    variable = match.group(1)
    assert re.search(rf'case\s+"?\$\{{?{variable}\}}?"?\s+in', plan_run), (
        f"case 가 {variable} 로 분기하지 않는다. 다른 값으로 분기하면 판정이 사라진다"
    )


def test_the_drift_arms_actually_fail(plan_run: str) -> None:
    """🔴 분기의 **본문**이 실패해야 게이트다.

    뮤테이션으로 확인했다: `::error::` 주석만 지워도 단언 셋이 그대로 통과했다. 표류를
    감지하고 메시지만 찍은 뒤 0으로 끝나면 그것은 게이트가 아니라 로그다.
    """
    arms = dict(re.findall(r"^\s*(0|2|\*)\)(.*?);;", plan_run, flags=re.MULTILINE | re.DOTALL))
    assert set(arms) == {"0", "2", "*"}, f"분기가 셋이 아니다: {sorted(arms)}"

    assert "exit 1" in arms["2"], "표류(코드 2)를 감지하고도 성공으로 끝난다"
    assert "exit 1" in arms["*"], "plan 실패(코드 1)를 성공으로 끝낸다. 판정 불가가 통과가 된다"
    assert "exit" not in arms["0"], "변경 없음(코드 0)이 실패한다. 게이트가 상시 빨강이 된다"


def test_the_drift_job_actually_runs(workflow: dict[str, Any]) -> None:
    """🥇 **등재했던 공백이 닫혔다** (2026-09-03). 그 반대 방향을 이제 지킨다.

    ## 이 단언이 뒤집힌 경위

    앞선 판은 *"drift 잡이 `vars.GCP_PROJECT_ID` 로 게이트돼 있는가"* 를 물었다. D62-12 로
    GCP 접촉이 보류된 동안의 정상 상태를 고정하고, 재개할 때 갱신을 강제하려는 등재였다
    ([[register-gaps-as-sensors]]). 재개하자 설계대로 발화했다.

    ## 🔴 그런데 그 게이트는 애초에 영원히 거짓이었다

    ⚠️ `GCP_PROJECT_ID` 는 `production` **환경** 변수로만 존재하고 저장소 수준에는 없다
    (실측 2026-09-03: 저장소 변수 `total_count` 0, `production` 환경에 2개). 그런데 그
    잡은 `environment:` 를 선언하지 않았으므로 `vars.GCP_PROJECT_ID` 는 저장소 범위에서
    읽혀 **항상 빈 문자열**이었다.

    🔴 즉 사람이 변수를 채워도 그 잡은 서지 않았다. 조건이 기다리는 자리와 사람이 채우는
    자리가 달랐고, 양쪽 다 이름이 같아서 그 차이가 보이지 않았다
    ([[one-field-two-questions]] 의 반대 모양 — 이름 하나가 두 범위를 가리킨다).

    ## 이제 무엇을 지키는가

    두 가지다. **조건부로 되돌리지 않는 것**과, 환경 범위 변수를 읽으려면 `environment:`
    가 **함께** 있어야 한다는 것이다. 둘 중 하나만 있으면 같은 실패로 돌아간다.
    """
    drift = _jobs(workflow)["drift"]

    condition = str(drift.get("if", ""))
    assert condition == "", (
        f"drift 잡이 다시 조건부가 됐다: {condition!r}\n"
        "🔴 건너뛴 잡은 초록이고, 그 초록은 '표류가 없다'가 아니라 '아무도 보지 않았다'다.\n"
        "🔒 정말 조건이 필요하면 **저장소 수준** 변수로 게이트하라. 환경 범위 변수는 "
        "잡 수준 `if` 에서 비어 있다 — 그것이 이 게이트가 한 번도 돌지 않은 이유다."
    )

    environment = drift.get("environment")
    assert environment == "production", (
        f"drift 잡의 environment 가 {environment!r} 다.\n"
        f"`vars.{GATE_VARIABLE}` 과 WIF 식별자는 `production` 환경에만 있으므로, 이 선언이 "
        "없으면 인증 단계가 빈 값으로 들어가 실패한다."
    )


def test_a_skipped_drift_job_is_named_not_hidden(workflow: dict[str, Any], source: str) -> None:
    """⚠️ 건너뛴 잡은 초록이다. 그 초록에 이름을 붙이지 않으면 진술이 뒤바뀐다."""
    report = _jobs(workflow)["report"]
    assert "always()" in str(report.get("if", "")), (
        "report 잡이 always() 가 아니면 앞 잡이 실패할 때 요약 자체가 사라진다"
    )
    assert "미실행" in source, (
        "건너뛴 drift 를 '미실행' 로 이름 붙이는 요약이 없다. "
        "'아무도 보지 않았다'가 '표류가 없다'로 읽힌다"
    )


def test_the_report_job_fails_when_a_dependency_failed(workflow: dict[str, Any]) -> None:
    """🔴 `always()` 로 선 잡은 앞 잡의 실패를 **삼킬 수 있다.**

    이 모양의 흔한 사고이므로 실패를 되살리는 단계가 있는지 확인한다.
    """
    steps = _jobs(workflow)["report"]["steps"]
    conditions = " ".join(str(step.get("if", "")) for step in steps)
    assert "needs.validate.result" in conditions, "validate 실패가 되살려지지 않는다"
    assert "needs.drift.result" in conditions, "drift 실패가 되살려지지 않는다"

    exits = [step for step in steps if str(step.get("run", "")).strip() == "exit 1"]
    assert len(exits) >= 2, f"실패를 되살리는 단계가 부족하다: {len(exits)}"


def test_drift_is_checked_on_a_schedule_not_only_on_pull_requests(
    workflow: dict[str, Any],
) -> None:
    """표류는 사람이 콘솔을 만질 때 생긴다. PR 과 아무 상관이 없다."""
    # ⚠️ YAML 의 `on:` 은 파서가 불리언 True 로 읽는다(Norway problem 의 사촌).
    triggers = workflow.get("on") or workflow.get(True)
    assert isinstance(triggers, dict)
    assert "schedule" in triggers, (
        "주기 실행이 없으면 표류는 누군가 infra/ 를 고칠 때만 보인다. "
        "그런데 표류는 정확히 코드를 고치지 않고 콘솔을 고칠 때 생긴다"
    )
