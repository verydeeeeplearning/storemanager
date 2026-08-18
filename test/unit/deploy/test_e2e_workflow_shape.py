"""브라우저 스위트 앞에 **다른 검사**를 세우지 않는다 (실측 2026-08-18).

## 🔴 무슨 일이 있었나

`e2e` 잡은 이런 순서였다:

    Install deps → Install Playwright browsers
      → Verify E2E mock production guard   ← 브라우저가 필요 없는 **정적 소스 검사**
      → Run full app E2E                   ← 진짜 브라우저 스위트

가드가 깨지자 그 뒤의 Playwright 실행이 **아예 시작되지 않았다.** 스위트 상태는 "실패"가
아니라 **"미상"** 이 됐고, 그 상태로 6번의 push 가 지나가는 동안 실제 실패 3건이 쌓였다.
잡 결과는 계속 빨갛기만 해서 *"가드가 빨간 것"* 과 *"E2E 가 깨진 것"* 이 구별되지 않았다.

🔒 **같은 모양을 같은 날 `live-adapter-checks.yml` 에서도 고쳤다** — 거기서는 시크릿 게이트
하나가 무관한 provider 스모크를 매일 가리고 있었다. 두 번 나온 형태는 규칙으로 굳힌다.

## 🔒 이 센서가 **백엔드** 스위트에 있는 이유

자기가 설명하는 잡 안에 살면, 그 잡이 다른 이유로 죽을 때 이 센서도 함께 침묵한다 —
정확히 지금 고치고 있는 병이다. 그래서 `backend-tests` 잡에서 도는 곳에 둔다.
"""

from __future__ import annotations

from pathlib import Path

WORKFLOW = Path(".github/workflows/e2e.yml")

# 브라우저 스위트를 실행하는 스텝을 식별하는 조각.
_BROWSER_RUN = "pnpm run e2e:test"

# 셋업으로 인정하는 run 조각 — 이것들은 실패해도 "스위트가 깨졌다" 로 오해되지 않는다.
_SETUP_FRAGMENTS = (
    "pnpm install",
    "playwright install",
)


def _e2e_job_steps() -> list[str]:
    """`e2e` 잡의 스텝 본문을 순서대로. (`web-quality` 잡은 제외)"""
    body = WORKFLOW.read_text(encoding="utf-8")
    jobs = body.split("\n  e2e:\n", 1)
    assert len(jobs) == 2, "`e2e` 잡을 못 찾았다 — 워크플로 구조가 바뀌었다"
    return jobs[1].split("      - name: ")[1:]


def _run_lines(chunk: str) -> list[str]:
    return [line.strip() for line in chunk.splitlines() if line.strip().startswith("run:")]


def test_the_workflow_is_parsed_at_all() -> None:
    """🔒 양성 대조 — 스텝을 못 읽으면 아래 단언이 전부 공허하다."""
    steps = _e2e_job_steps()
    assert len(steps) >= 3, f"`e2e` 잡에서 스텝을 {len(steps)}개만 읽었다 — 파싱이 빗나갔다"
    assert any(_BROWSER_RUN in step for step in steps), (
        f"브라우저 스위트 실행({_BROWSER_RUN!r})을 못 찾았다 — 이름이 바뀌었다면 갱신하라"
    )


def test_nothing_but_setup_runs_before_the_browser_suite() -> None:
    """🚨 **정본 RED** — 브라우저 스위트 앞에는 셋업만 온다.

    앞에 검사를 하나 세우면 그 검사가 깨지는 순간 스위트는 *"실패"* 가 아니라
    **"실행된 적 없음"** 이 된다. 두 상태는 잡 결과에서 똑같이 빨갛게 보이고, 그래서
    구별되지 않는다.
    """
    steps = _e2e_job_steps()
    browser_at = next(i for i, step in enumerate(steps) if _BROWSER_RUN in step)

    offenders: list[str] = []
    for step in steps[:browser_at]:
        title = step.splitlines()[0].strip()
        for line in _run_lines(step):
            if not any(fragment in line for fragment in _SETUP_FRAGMENTS):
                offenders.append(f"{title}: {line}")

    assert not offenders, (
        f"브라우저 스위트 앞에 셋업이 아닌 스텝이 있다: {offenders}. "
        "그 스텝이 깨지면 E2E 는 '실패' 가 아니라 '실행된 적 없음' 이 되고, 둘은 잡 "
        "결과에서 구별되지 않는다. 정적 검사라면 `web-quality` 잡으로 옮겨라 — 거기서 "
        "깨져도 브라우저 스위트는 계속 돈다. (2026-08-18 에 가드 하나가 이 자리에 있어서 "
        "6번의 push 동안 Playwright 가 실행되지 않았다)"
    )


def test_the_static_guard_still_runs_somewhere() -> None:
    """🔒 **옮긴 것이지 지운 것이 아니다.**

    가드를 다른 잡으로 옮길 때 가장 쉬운 실수는 그냥 지우는 것이다. 지우면 위 테스트는
    통과하고 prod 가드는 사라진다 — 이 파일이 오히려 삭제를 정당화하게 된다.
    """
    body = WORKFLOW.read_text(encoding="utf-8")

    # 🔴 **실행만 센다.** 처음엔 파일명으로 셌는데 같은 워크플로의 **주석**이 그 이름을
    #    언급해 count 가 2가 됐다(즉시 발각). 부분 문자열 센서는 그 문자열이 설명문에도
    #    나타날 수 있다는 것을 먼저 따져야 한다.
    invocation = "run: node --test web/lib/e2e-mock.test.mjs"
    assert body.count(invocation) == 1, (
        f"가드 실행이 {body.count(invocation)}회다(기대 1). 0이면 prod 가드가 "
        "CI 에서 사라진 것이고, 2 이상이면 두 잡이 같은 검사를 중복해 돌린다."
    )
    web_quality = body.split("\n  e2e:\n", 1)[0]
    assert invocation in web_quality, (
        "가드가 `web-quality` 잡에 없다 — 어디로 갔는지 확인하라. 브라우저가 필요 없는 "
        "정적 검사이므로 브라우저 잡에 되돌리면 위 테스트가 다시 빨개진다."
    )


def test_the_browser_suite_uploads_its_trace_on_failure() -> None:
    """실패했을 때 **왜** 실패했는지 회수할 수 있어야 한다.

    trace 가 없으면 로컬 재현이 유일한 진단 수단이 되고, CI 에서만 나는 실패는 그대로 미궁이다.
    """
    body = WORKFLOW.read_text(encoding="utf-8")
    assert "if: ${{ failure() }}" in body and "playwright-report/**" in body, (
        "실패 시 trace 업로드가 사라졌다 — CI 전용 실패를 진단할 방법이 없어진다"
    )
