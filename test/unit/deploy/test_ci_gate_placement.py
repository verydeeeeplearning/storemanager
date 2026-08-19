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
    for check in ("uv lock --check", "ruff check", "ruff format --check", "mypy src"):
        assert check in commands, (
            f"`quality` 잡에 {check!r} 가 없다 — pytest 잡에서 들어내면서 흘렸다면 그 "
            "검사는 CI 에서 완전히 사라진 것이다."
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
