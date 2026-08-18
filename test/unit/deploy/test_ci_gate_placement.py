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
