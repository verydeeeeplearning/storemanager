"""값싼 검사가 **비싼 검증 앞을 막지 않는가** — CI 게이트 배치 규칙 (2026-08-18).

## 🔴 같은 형태를 이 레포 CI 에서 세 번 찾았다

| 워크플로 | 막던 것 → 가려진 것 |
|---|---|
| `live-adapter-checks` | 시크릿 7개 단일 게이트(`LAW_OC` 미설정) → provider 스모크 **매일 0회** |
| `e2e` | 정적 소스 가드(브라우저 불필요) → **Playwright 90건이 6 push 동안 실행 0회** |
| `backend-tests` | lint·format·typecheck → pytest 4227건 + security·readiness 게이트 |

핵심은 "빨갛다" 가 아니다. 막힌 뒤의 단계는 **"실패" 가 아니라 "실행된 적 없음"** 이 되고,
잡 결과에서 그 둘이 **구별되지 않는다.** `e2e` 에서는 그 기간에 실제 실패 3건이 쌓였다.

## 🔒 이 센서가 **백엔드** 스위트에 있는 이유

자기가 설명하는 잡 안에 살면, 그 잡이 다른 이유로 죽을 때 이 센서도 함께 침묵한다 —
정확히 지금 막으려는 병이다. `e2e` 규칙까지 여기서 본다.

⚠️ 텍스트가 아니라 **YAML 구조**로 읽는다. 스텝 이름·들여쓰기가 바뀌어도 규칙은 남는다
(레포에 이미 `import yaml` 선례가 둘 있다).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

WORKFLOWS = Path(".github/workflows")


def _jobs(name: str) -> dict[str, Any]:
    data = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    return dict(data["jobs"])


def _run_commands(step: Any) -> str:
    return str(step.get("run", "")) if isinstance(step, dict) else ""


def _steps_before(job: dict[str, Any], marker: str) -> tuple[list[Any], bool]:
    """`marker` 를 실행하는 스텝 앞의 스텝들과, marker 를 찾았는지."""
    steps = job.get("steps", [])
    for index, step in enumerate(steps):
        if marker in _run_commands(step):
            return steps[:index], True
    return steps, False


# (워크플로, 잡, 비싼 검증을 식별하는 조각, 그 앞에 허용되는 셋업 조각들)
CASES = (
    (
        "e2e.yml",
        "e2e",
        "pnpm run e2e:test",
        ("pnpm install", "playwright install"),
    ),
    (
        "backend-tests.yml",
        "pytest",
        "uv run pytest",
        ("uv sync", "pnpm install", "docker run", "pg_isready"),
    ),
)


def test_every_case_actually_resolves() -> None:
    """🔒 양성 대조 — 잡이나 marker 를 못 찾으면 아래 단언이 전부 공허하다."""
    for workflow, job_name, marker, _allowed in CASES:
        jobs = _jobs(workflow)
        assert job_name in jobs, f"{workflow}: `{job_name}` 잡이 없다 — 구조가 바뀌었다"
        _before, found = _steps_before(jobs[job_name], marker)
        assert found, f"{workflow}/{job_name}: {marker!r} 를 실행하는 스텝이 없다"


def test_nothing_but_setup_runs_before_the_expensive_verification() -> None:
    """🚨 **정본 RED** — 비싼 검증 앞에는 셋업만 온다.

    앞에 검사를 하나 세우면 그것이 깨지는 순간 뒤는 *"실패"* 가 아니라 **"실행된 적 없음"**
    이 되고, 두 상태는 잡 결과에서 똑같이 빨갛게 보인다.
    """
    offenders: list[str] = []
    for workflow, job_name, marker, allowed in CASES:
        before, _found = _steps_before(_jobs(workflow)[job_name], marker)
        for step in before:
            command = _run_commands(step)
            if command and not any(fragment in command for fragment in allowed):
                title = step.get("name", "(이름 없음)") if isinstance(step, dict) else "?"
                offenders.append(f"{workflow}/{job_name}: {title}")

    assert not offenders, (
        f"비싼 검증 앞에 셋업이 아닌 스텝이 있다: {offenders}. 그 스텝이 깨지면 뒤는 "
        "'실패' 가 아니라 '실행된 적 없음' 이 되고, 둘은 잡 결과에서 구별되지 않는다. "
        "값싼 정적 검사라면 **형제 잡**으로 옮겨라 — 거기서 깨져도 비싼 검증은 계속 돈다."
    )


def test_the_moved_checks_still_run_in_a_sibling_job() -> None:
    """🔒 **옮긴 것이지 지운 것이 아니다.**

    나눌 때 가장 쉬운 실수는 하나를 흘리는 것이다. 흘리면 위 규칙은 통과하고 검사만
    사라진다 — 이 파일이 오히려 삭제를 정당화하게 된다.
    """
    e2e_quality = _jobs("e2e.yml")["web-quality"]
    guard = [s for s in e2e_quality["steps"] if "e2e-mock.test.mjs" in _run_commands(s)]
    assert len(guard) == 1, (
        f"prod mock 가드가 `web-quality` 에서 {len(guard)}회다(기대 1). 0이면 CI 에서 "
        "사라진 것이고, 2 이상이면 중복 실행이다."
    )

    backend_quality = _jobs("backend-tests.yml")["quality"]
    commands = " ".join(_run_commands(s) for s in backend_quality["steps"])
    # 🔒 `mypy src` 가 아니라 `mypy` 다. 경로 인자는 `[tool.mypy].files` 를 덮어쓰므로
    #    이 레포는 인자를 주지 않는다(`test_gate_scope_covers_the_image.py` 가 강제한다).
    for check in ("uv lock --check", "ruff check", "ruff format --check", "run mypy"):
        assert check in commands, (
            f"`quality` 잡에 {check!r} 가 없다 — pytest 잡에서 들어내면서 흘렸다면 그 "
            "검사는 CI 에서 완전히 사라진 것이다."
        )


def _uses(step: object) -> str:
    return str(step.get("uses", "")) if isinstance(step, dict) else ""


def _artifact_names(job: dict[str, Any], action: str) -> list[str]:
    """`actions/upload-artifact` · `download-artifact` 스텝이 지목한 이름들."""
    names = []
    for step in job.get("steps", []):
        if isinstance(step, dict) and action in _uses(step):
            names.append(str((step.get("with") or {}).get("name", "")))
    return names


def test_the_release_gate_is_a_sibling_job_not_a_trailing_step() -> None:
    """🚨 **정본 RED** — 출시 게이트는 pytest 잡의 **마지막 스텝이면 안 된다**.

    2026-08-30 실측: 4단계(`check_readiness_manifest.py`)가 `pytest` 잡의 꼬리에 붙어
    있어서, T1(prod 조립)이 벤더 대기로 blocking 공백에 등재되자 **잡 전체가 빨개졌다**.
    그러면 잡 결과 하나가 두 질문에 답하게 된다 — *"코드가 깨졌나"* 와
    *"출시 준비가 됐나"*. 앞의 잡 분리(§ 파일 머리말)와 정확히 같은 병이다.

    🔒 이것은 **게이트를 무르게 하는 것이 아니다.** 출시 게이트는 여전히 빨갛고,
       `backend-deploy` 는 워크플로 **전체**를 부르므로 배포도 여전히 막힌다
       (`test_the_deploy_gate_still_calls_the_whole_workflow`). 바뀌는 것은
       *"코드는 건강한가"* 를 그 빨강과 **따로 읽을 수 있게** 되는 것뿐이다.
    """
    jobs = _jobs("backend-tests.yml")
    marker = "check_readiness_manifest.py"

    owners = [
        name
        for name, job in jobs.items()
        if any(marker in _run_commands(step) for step in job.get("steps", []))
    ]
    assert owners == ["release-readiness"], (
        f"출시 매니페스트 게이트를 실행하는 잡이 {owners} 다(기대: ['release-readiness']). "
        "0개면 게이트가 CI 에서 사라진 것이고, 'pytest' 가 끼어 있으면 아직 꼬리에 붙어 "
        "있는 것이며, 둘 다면 중복 실행이다."
    )

    release = jobs["release-readiness"]
    needs = release.get("needs")
    needs = [needs] if isinstance(needs, str) else list(needs or [])
    assert "pytest" in needs, (
        f"`release-readiness` 의 needs 가 {needs} 다 — readiness junit XML 을 만드는 것이 "
        "`pytest` 잡이므로 그 잡에 종속되지 않으면 입력 없이 돈다."
    )

    # 🔒 나누면서 **입력을 흘리는 것**이 이 분리의 유일한 조용한 실패 모드다.
    #    아티팩트 이름이 어긋나도 잡은 빨갛게 뜨는데, 그 빨강이 *"출시 미준비"* 와
    #    구별되지 않는다 — 정확히 이 파일이 막으려는 모양이 한 겹 안쪽에서 재발한다.
    produced = _artifact_names(jobs["pytest"], "upload-artifact")
    consumed = _artifact_names(release, "download-artifact")
    assert produced and produced == consumed, (
        f"readiness junit 아티팩트 이름이 어긋난다: 생산 {produced} · 소비 {consumed}. "
        "어긋나면 게이트가 '파일 없음' 으로 빨개지고 그것이 '출시 미준비' 처럼 보인다."
    )


def test_the_deploy_gate_still_calls_the_whole_workflow() -> None:
    """🔒 잡을 나눠도 배포 게이트 계약이 유지되는가.

    `backend-deploy.yml` 이 **워크플로 전체**를 `uses:` 로 부르기 때문에 잡을 나눠도
    안전했다. 만약 특정 잡을 지목하는 형태로 바뀌면 나머지 잡은 배포 게이트 밖이 된다.
    """
    deploy = (WORKFLOWS / "backend-deploy.yml").read_text(encoding="utf-8")
    assert "uses: ./.github/workflows/backend-tests.yml" in deploy, (
        "배포 게이트가 더 이상 backend-tests 워크플로 전체를 호출하지 않는다 — "
        "어느 잡이 게이트 밖으로 나갔는지 확인하라."
    )


def test_the_required_check_list_names_every_job() -> None:
    """🚨 **정본 RED**: 필수 체크 목록은 잡을 나눌 때마다 낡는다 (2026-09-04).

    `backend-tests.yml` 말미에는 *"브랜치 보호를 걸 수 있게 되면 이 잡들을 필수 체크로
    넣어라"* 는 목록이 있다. 그런데 그 목록은 주석이라 `yaml.safe_load` 에 보이지 않고,
    잡을 더할 때 함께 고쳐야 한다는 것을 아무것도 강제하지 않았다. 실제로 한때 그 자리에
    *"셋 다"* 라고 적혀 있었고 같은 문단이 *"이 파일이 잡 구조를 직접 읽는다"* 고
    주장했지만, 이 파일에 그 목록을 읽는 단언은 없었다. 산문이 자기가 가드라고 주장한
    것이지 가드였던 적은 없다.

    🔒 **양방향으로 본다.** 목록에만 있는 이름은 사라진 잡을 가리키므로 브랜치 보호 설정
       자체가 실패한다. 반대로 잡에만 있는 이름은 **조용히 선택사항이 된 게이트**이며,
       이쪽이 더 위험하다. 한 방향만 보면 뒤쪽을 못 본다.
    """
    # 🔒 앵커는 **줄 머리**로 고정한다. 처음에는 `"required_checks:" in line` 이었는데,
    #    같은 파일의 설명 주석이 그 이름을 언급하자 곧바로 2건이 잡혔다(2026-09-04 실측).
    #    문서가 자기를 설명하는 문장이 앵커와 같은 모양이면, 설명을 쓸수록 센서가 깨진다.
    body = (WORKFLOWS / "backend-tests.yml").read_text(encoding="utf-8")
    rows = [line for line in body.splitlines() if line.strip().startswith("# required_checks:")]
    assert len(rows) == 1, (
        f"줄 머리 `# required_checks:` 행이 {len(rows)}개다(기대 1). 0이면 필수 체크 목록이 "
        "사라진 것이고, 2 이상이면 어느 쪽이 정본인지 알 수 없다."
    )

    payload = rows[0].split("required_checks:", 1)[1]
    declared = {name.strip() for name in payload.split(",") if name.strip()}
    actual = set(_jobs("backend-tests.yml"))

    # 🔒 양성 대조. 파싱이나 YAML 읽기가 죽으면 아래 비교가 공허하게 통과한다.
    assert declared, "`required_checks:` 행에서 잡 이름을 하나도 뽑지 못했다. 센서가 비었다"
    assert len(actual) >= 3, f"backend-tests.yml 의 잡이 {len(actual)}개다. 구조를 못 읽었다"

    assert declared == actual, (
        f"필수 체크 목록과 실제 잡 집합이 어긋난다. 목록에만 있음: {sorted(declared - actual)} · "
        f"잡에만 있음: {sorted(actual - declared)}. 뒤쪽이 특히 위험하다. 브랜치 보호를 걸 때 "
        "그 잡이 조용히 선택사항이 되고, 빨개도 아무도 막지 않는다."
    )


def test_the_harness_job_stays_free_of_the_infrastructure_it_was_split_from() -> None:
    """🚨 **정본 RED**: 분리의 이득은 `harness` 가 인프라를 다시 끌어들이는 순간 사라진다.

    2026-09-04 에 `test/harness` 를 형제 잡으로 뗀 이유는 하나다. 이 센서들이 kp-db 콜드
    빌드(AGE 소스컴파일 ~5분)와 `pnpm install` 뒤에 있어서, 인프라가 죽으면 센서 신호가
    통째로 사라졌다. 그때 빨강은 *"센서가 위반을 잡았다"* 와 *"센서가 돌지 못했다"* 를
    구별하지 못한다.

    ⚠️ 이 분리는 **되돌리기 쉽다.** 잡에 서비스 컨테이너나 `docker`·`pnpm` 스텝을 하나만
       더해도 잡 이름은 그대로인 채 종속이 되살아나고, 그러면 잡이 둘로 남은 채 이득만
       없어진다. 그 상태는 어떤 빨강도 내지 않으므로 여기서 고정한다.
    """
    jobs = _jobs("backend-tests.yml")
    assert "harness" in jobs, (
        "`harness` 잡이 없다. 되돌렸다면 `test/harness` 센서는 다시 `pytest` 잡의 인프라 "
        "뒤에서만 돌고, 인프라 실패가 센서 신호를 삼킨다."
    )
    harness = jobs["harness"]

    sensors = [s for s in harness.get("steps", []) if "pytest test/harness" in _run_commands(s)]
    assert len(sensors) == 1, (
        f"`harness` 잡에서 `pytest test/harness` 스텝이 {len(sensors)}회다(기대 1). "
        "0이면 잡만 남고 검사가 사라진 것이다."
    )

    assert "services" not in harness, (
        "`harness` 잡에 서비스 컨테이너가 생겼다. 이 잡의 존재 이유는 DB 없이 도는 것이다. "
        "종속이 돌아오면 분리의 이득이 사라진다."
    )
    reattached = [
        step.get("name", "(이름 없음)") if isinstance(step, dict) else "?"
        for step in harness.get("steps", [])
        if any(token in _run_commands(step) for token in ("docker", "pnpm", "pg_isready"))
    ]
    assert not reattached, (
        f"`harness` 잡에 인프라 스텝이 다시 붙었다: {reattached}. 이 잡은 checkout 과 "
        "`uv sync` 만으로 돌아야 한다(실측 90초)."
    )


# CI 의 값싼 잡과 로컬 진입점이 **둘 다** 돌아야 하는 검사. 이름이 아니라 명령 조각으로
# 적는다. 스크립트 이름은 바뀌어도 검사는 남기 때문이다.
#
# (설명, 워크플로, CI 잡들, 로컬 스크립트 키들, 양쪽이 담아야 하는 검사 조각들)
# 각 목록은 **양쪽에 다 있어야 하는 것**만 담는다. 한쪽에만 정당하게 있는 것
# (CI 의 `pnpm install`, 로컬의 `api:check`, CI 의 `web build`)은 여기 넣지 않는다.
PARITY_CASES = (
    (
        "백엔드 값싼 게이트",
        "backend-tests.yml",
        ("quality", "harness"),
        ("verify:static", "verify:sensors"),
        (
            "uv lock --check",
            "ruff check .",
            "ruff format --check .",
            "run mypy",
            # ⚠️ 2026-09-05 이전에는 `pytest test/harness` 였다. 로컬 `verify:sensors` 가
            #    `uv run pytest test`(전 묶음)로 넓어지면서 그 리터럴이 더는 양쪽에 없다 —
            #    로컬이 CI 의 **상위집합**이 됐는데 문자열 비교는 그것을 좁아진 것과 구별하지
            #    못한다. 그래서 여기서는 양쪽의 공통분모만 본다.
            # 🔒 *"어느 묶음이 범위에서 빠졌는가"* 는 이 센서가 아니라
            #    `test/harness/test_verify_declares_what_it_does_not_run.py` 가 지킨다.
            #    거기서는 `test/` 아래 각 묶음이 범위 안에 있거나 사유와 함께 등재되거나
            #    둘 중 하나임을 강제하므로, 묶음이 조용히 빠지면 그쪽이 빨개진다.
            "pytest test",
        ),
    ),
    (
        "웹 품질 게이트",
        "e2e.yml",
        ("web-quality",),
        ("verify:web",),
        (
            "typecheck",
            "web lint",
            "web test:unit",
            "e2e-mock.test.mjs",
            "archive/mobile test",
        ),
    ),
)


def test_the_local_entry_point_and_the_cheap_ci_jobs_run_the_same_checks() -> None:
    """🚨 **정본 RED**: 로컬 초록이 CI 에 대해 거짓말하면 안 된다 (2026-09-04).

    2026-09-04 이전에는 *"전부 검증"* 하는 방법이 다섯 출처에 흩어져 있었고 어느 하나도
    전체의 3분의 1을 넘게 담지 않았다. `pnpm run verify` 가 그 다섯을 치환했는데, 그러면
    새 실패 모드가 생긴다. **CI 는 검사를 넓혔는데 `verify` 는 그대로인 경우**다. 그때
    로컬은 초록인데 PR 은 빨갛고, 그 차이의 원인이 어디에도 적혀 있지 않다.

    🔒 반대 방향도 본다. `verify` 에만 있는 검사는 CI 가 보지 않는 검사이며, 그것은
       *"로컬에서 돌리면 잡힌다"* 는 약속이 사람의 기억에만 남았다는 뜻이다.

    ⚠️ 이 센서는 두 쪽을 **같은 모양으로 만들라**는 뜻이 아니다. CI 는 신호를 가르려고
       잡을 셋으로 나누고 로컬은 한 명령으로 합친다. 배치는 달라도 **내용은 같아야 한다.**
    """
    scripts = json.loads(Path("package.json").read_text(encoding="utf-8"))["scripts"]
    problems: list[str] = []

    for label, workflow, ci_jobs, local_keys, checks in PARITY_CASES:
        jobs = _jobs(workflow)
        absent = [name for name in ci_jobs if name not in jobs]
        assert not absent, f"{label}: CI 잡 {absent} 가 {workflow} 에 없다. 이 목록도 함께 고쳐라."
        no_script = [key for key in local_keys if key not in scripts]
        assert not no_script, f"{label}: package.json 에 {no_script} 스크립트가 없다."

        ci = " ".join(
            _run_commands(step) for name in ci_jobs for step in jobs[name].get("steps", [])
        )
        local = " ".join(scripts[key] for key in local_keys)

        # 🔒 양성 대조. 둘 중 하나라도 비면 아래 비교가 공허하게 통과한다.
        assert len(ci) > 50, f"{label}: CI 명령을 {len(ci)}자만 읽었다. 잡 구조를 못 읽었다"
        assert len(local) > 50, f"{label}: 로컬 명령을 {len(local)}자만 읽었다"

        for check in checks:
            in_ci, in_local = check in ci, check in local
            if in_ci and in_local:
                continue
            if not in_ci and not in_local:
                where = "양쪽 어디에도 없음"
            else:
                where = "CI 에만" if in_ci else "로컬에만"
            problems.append(f"{label}: {check!r} 가 {where}")

    assert not problems, (
        f"CI 와 로컬 `verify` 가 같은 검사를 담지 않는다: {problems}. "
        "'양쪽 어디에도 없음' 이 가장 위험하다. 검사가 두 곳에서 동시에 사라져도 "
        "아무도 빨개지지 않는다."
    )


def test_running_verify_actually_runs_its_parts() -> None:
    """🔒 **나눈 것을 다시 부르는지** 확인한다.

    `verify` 가 하위 스크립트를 부르지 않으면 목록만 존재하고 아무도 돌지 않는다. 그
    상태는 어떤 빨강도 내지 않으므로 여기서 고정한다.
    """
    scripts = json.loads(Path("package.json").read_text(encoding="utf-8"))["scripts"]
    assert "verify" in scripts, "`verify` 진입점이 사라졌다. 명령이 다시 다섯 곳으로 흩어진다"

    parts = [key for key in scripts if key.startswith("verify:") and key != "verify:full"]
    assert parts, "`verify:*` 하위 스크립트가 하나도 없다. 이 센서가 비었다"

    umbrella = scripts["verify"]
    orphans = [part for part in parts if part not in umbrella]
    assert not orphans, (
        f"`verify` 가 {orphans} 를 부르지 않는다. 하위 스크립트는 남아 있지만 "
        "`pnpm run verify` 한 번으로는 돌지 않는다."
    )


def test_the_browser_suite_uploads_its_trace_on_failure() -> None:
    """실패했을 때 **왜** 실패했는지 회수할 수 있어야 한다.

    trace 가 없으면 CI 에서만 나는 실패는 그대로 미궁이다.
    """
    body = (WORKFLOWS / "e2e.yml").read_text(encoding="utf-8")
    assert "if: ${{ failure() }}" in body and "playwright-report/**" in body, (
        "실패 시 trace 업로드가 사라졌다 — CI 전용 실패를 진단할 방법이 없어진다"
    )


def _pytest_invocations() -> list[tuple[str, str, str]]:
    """워크플로 전체에서 pytest 를 부르는 스텝 — (워크플로, 잡, 명령)."""
    found: list[tuple[str, str, str]] = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for job_name, job in dict(data.get("jobs", {})).items():
            for step in job.get("steps", []):
                command = _run_commands(step)
                if "pytest" in command:
                    found.append((path.name, str(job_name), command))
    return found


def test_no_workflow_adds_its_own_quiet_flag_to_pytest() -> None:
    """🔴 **`-q` 하나가 `N passed` 줄을 지운다** (2026-08-18 실측).

    `pyproject.toml` 의 `addopts` 가 이미 `-q` 다. 명령줄에 하나 더 붙으면 `-qq` 가 되고,
    pytest 는 그때 마지막 개수 줄을 **출력하지 않는다.** 그 줄은 장식이 아니라 **테스트가
    사라진 것을 알아채는 유일한 신호**다 — 지워진 테스트는 실패하지 않으므로 exit 0 은
    삭제에 대해 아무 말도 하지 않는다. 실제로 한 번, 스크립트 편집이 테스트 4개를
    삼켰는데 스위트가 초록이었다(`docs/HARNESS_PROTOCOL.md` §7).

    ⚠️ CI 에서 특히 위험하다. `live-adapter-checks` 의 라이브 테스트는 시크릿 게이트
    뒤라 **아무도 로컬에서 돌려 보지 않는다** — 거기서 조용히 줄어들면 볼 사람이 없다.
    """
    invocations = _pytest_invocations()

    # 🔒 양성 대조 — 하나도 못 찾으면 아래 단언이 전부 공허하다.
    assert invocations, "워크플로에서 pytest 호출을 하나도 못 찾았다 — 이 센서가 비었다"

    offenders = [
        (workflow, job)
        for workflow, job, command in invocations
        if any(token in ("-q", "-qq", "--quiet") for token in command.split())
    ]
    assert not offenders, (
        f"{offenders} 가 pytest 에 자체 `-q` 를 붙인다. `addopts` 의 `-q` 와 합쳐져 "
        "`-qq` 가 되고 개수 줄이 사라진다 — 테스트가 지워져도 초록이다. 조용하게 하려면 "
        "`addopts` 를 고쳐라(한 곳)."
    )


def test_the_addopts_premise_still_holds() -> None:
    """🔒 위 규칙의 **전제**를 고정한다 — `addopts` 에서 `-q` 가 빠지면 규칙이 과하다.

    전제가 바뀌었는데 규칙만 남으면, 다음 사람은 이유를 모른 채 규칙을 지키거나 지운다.
    """
    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")
    addopts = [line for line in pyproject.splitlines() if line.strip().startswith("addopts")]

    assert addopts, "pyproject 에 addopts 가 없다 — 위 규칙의 전제가 사라졌다"
    assert any("-q" in line for line in addopts), (
        f"addopts 가 더 이상 `-q` 를 담지 않는다({addopts}) — 워크플로의 `-q` 금지 규칙을 "
        "다시 판단하라. 지금은 그 둘이 합쳐져 `-qq` 가 되는 것이 이유다."
    )


# ---------------------------------------------------------------------------
# 문서가 시키는 확인이 실제로 가능한가 (2026-09-05, TST-3)
# ---------------------------------------------------------------------------

_WORKFLOWS_THE_CONTRIBUTOR_IS_TOLD_TO_CHECK = ("backend-tests.yml", "e2e.yml")


def _push_branches(name: str) -> list[str]:
    """이 워크플로가 `push` 로 도는 브랜치 목록. 판정을 함수로 뽑아 대조가 같은 것을 부른다."""
    document = yaml.safe_load(Path(".github/workflows").joinpath(name).read_text(encoding="utf-8"))
    # 🔴 YAML 에서 `on:` 은 불리언 `True` 로 파싱된다. 문자열 키로만 찾으면 늘 빈 목록이
    #    나오고, 그러면 아래 규칙이 **모든 워크플로를 위반으로** 잡는다.
    triggers = document.get("on", document.get(True, {})) or {}
    push = triggers.get("push") or {}
    return list(push.get("branches") or [])


def test_the_trigger_reader_is_not_blind() -> None:
    """🔒 양성·음성 대조. **정본이 부르는 함수를 그대로 부른다.**

    `on:` 이 불리언으로 파싱되는 함정 때문에 이 판정은 조용히 빈 목록을 줄 수 있다.
    """
    for name in _WORKFLOWS_THE_CONTRIBUTOR_IS_TOLD_TO_CHECK:
        branches = _push_branches(name)
        assert branches, f"{name} 의 push 브랜치 목록을 못 읽는다 — `on:` 파싱이 깨졌다"
        assert "main" in branches, f"{name} 의 push 목록에서 main 을 못 찾는다: {branches}"


def test_contributing_does_not_promise_a_run_that_never_gets_scheduled() -> None:
    """🚨 **정본 RED**: 작업 브랜치에서 CI 결론을 보라고 시키려면 그 실행이 생겨야 한다.

    🔴 실측 2026-09-05(TST-3). `CONTRIBUTING.md` §5 는 머지 전에
       `gh run list --branch <브랜치>` 로 결론을 보라고 시키는데, 두 워크플로는
       `pull_request` 와 `main` 으로의 `push` 에서만 돈다. 즉 PR 을 열기 전에는 실행이
       **하나도 생기지 않고** 그 명령은 빈 목록을 준다. 빈 목록은 *"아직 안 끝났다"* 와
       구별되지 않으므로, 그것을 초록으로 읽으면 검증되지 않은 머지가 된다.

    이 규칙은 둘 중 하나를 요구한다. 작업 브랜치를 `push` 목록에 넣거나, 문서가 **PR 을
    먼저 열어야 결론이 생긴다**고 적는 것이다. 지금은 뒤쪽을 골랐다.
    """
    contributing = Path("CONTRIBUTING.md").read_text(encoding="utf-8")
    tells_to_check = "gh run list --branch" in contributing

    only_main = all(
        _push_branches(name) == ["main"] for name in _WORKFLOWS_THE_CONTRIBUTOR_IS_TOLD_TO_CHECK
    )
    warns_about_the_empty_list = "PR 을 열기 전에는 볼 결론이 없다" in contributing

    assert not (tells_to_check and only_main and not warns_about_the_empty_list), (
        "`CONTRIBUTING.md` 가 작업 브랜치에서 CI 결론을 보라고 시키는데, 워크플로는 "
        "`main` push 와 `pull_request` 에서만 돈다. 작업 브랜치를 push 목록에 넣거나, "
        "PR 을 먼저 열어야 결론이 생긴다는 사실을 §5 에 적어라."
    )
