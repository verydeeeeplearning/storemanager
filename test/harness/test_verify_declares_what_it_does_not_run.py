"""`pnpm run verify` 가 무엇을 돌리지 **않는지** 선언돼 있는가 (2026-09-05).

## 🔴 초록의 범위를 모르면 초록은 증거가 아니다

`pnpm run verify` 는 이 레포의 단일 자가검증 진입점이다(감사 STEP 3). 그런데 그 안의
`verify:sensors` 가 실제로 도는 것은 `test/harness` 와 `test/unit/deploy` 뿐이었다.

그래서 이런 일이 있었다. `e2e/.env.example` 을 더한 커밋이
`test/security/test_no_secret_files_tracked.py` 를 빨갛게 만들었는데, 그 뒤 **두 번의
`pnpm run verify` 가 모두 exit 0** 이었다. 빨강이 범위 밖에 있었기 때문이다.

⚠️ 증상이 없다. 실패가 *"통과했다"* 로 보이는 것이 아니라 **아예 보이지 않는다.** 그리고
   보이지 않는 것과 위반이 없는 것은 같은 초록이다.

## 🔒 이 센서가 보는 것

`test/` 아래의 각 묶음이 둘 중 하나여야 한다. **verify 가 도는 범위 안에 있거나**, 왜
돌 수 없는지 실측 사유와 함께 **등재돼 있거나.** 셋째 상태(조용히 빠져 있음)를 막는다.

## 🔴 2026-09-05 정정 - 이 센서의 첫 판이 스스로 같은 구멍을 냈다

첫 판은 `integration`·`readiness`·`e2e`·`evals` 넷을 *"바깥 서비스가 필요하다"* 는 사유와
함께 등재해 두었다. **넷 다 틀렸다.** 뒤늦게 실제로 돌려 보니 DB 도 브라우저도 없는 맨
체크아웃에서 전부 초록이었다.

| 묶음 | 등재했던 사유 | 실제로 돌린 결과 |
|---|---|---|
| `integration` | 실 Postgres 두 벌을 요구한다 | 392 passed · 1,011 skipped (86초) |
| `readiness` | prod 조립을 세워 본다, RED 하나를 들고 있다 | 36 passed (53초) · RED 없음 |
| `e2e` | Playwright 와 dev 서버가 필요하다 | 40 passed · 39 skipped (9초) · Playwright 0건 |
| `evals` | 실 모델 호출 또는 녹화본을 요구한다 | 20 passed (0.5초) |

바깥 자원이 필요한 테스트는 이 레포에서 **스스로 skip 한다.** 즉 자원이 없다는 것은 묶음이
못 돈다는 뜻이 아니라 그 안의 일부가 건너뛴다는 뜻이었다. `e2e` 항목은 사실 관계도 틀렸다 -
Playwright 스펙은 레포 루트의 `e2e/` 이고 `test/e2e/` 는 pytest 다.

🔴 **그래서 첫 판의 규칙은 공허했다.** 사유가 *존재하는지*만 보고 그 사유가 *참인지*는
   보지 않았으므로, 등재는 측정이 아니라 작문으로도 통과했다. 아래
   `test_a_registered_group_really_cannot_run_here` 가 그 구멍을 막는다 - 등재된 묶음을
   실제로 돌려서 **초록이면 빨개진다.** 비용은 기본값이 아니라 면제에 물린다.

## ⚠️ 묶음별로 나눠 부르면 빨라진다는 생각을 재 봤다 - 차이가 없었다 (2026-09-05)

`verify:sensors` 를 `pytest A && pytest B` 로 쪼개면 픽스처 지역성 덕에 빨라질 것 같지만,
**측정으로는 뒷받침되지 않았다.** 쪼개지 말고 `uv run pytest test` 한 줄로 둔다.

| 부르는 방식 | pytest 자체 | 결과 |
|---|---|---|
| 한 번 (`pytest test`) — 1회차 | 583.78초 | 5,648 passed · 1,149 skipped |
| 한 번 (`pytest test`) — 2회차 | **346.26초** | 같은 5,648 passed |
| 두 번으로 쪼갬 — A/B 측정 | 241.69 + 143.18 = 385초 | 같은 5,648 passed |
| 두 번으로 쪼갬 — 실제 `verify` 안에서 | 431.94 + 156.32 = 588초 | 같은 5,648 passed |

🔴 **같은 명령이 346초와 584초 사이에서 흔들렸다**(1.7배). 쪼개서 얻은 것처럼 보였던
   1.5배 차이보다 **실행 간 편차가 더 크다.** 그리고 실제 `verify` 안에서 쪼갠 형태는
   588초로 한 번 부르기의 느린 쪽과 같았다. 즉 이득이 없다.

🔒 여기 남기는 것은 결론이 아니라 **다시 재라는 표시**다. 이 자리에서 두 번 틀렸다.
   한 번은 죽은 줄 알았던 이전 실행이 살아남아 경합한 값을 보고 *"한 번에 돌리면 병적으로
   느리다"* 고 적었고, 다음에는 편차를 신호로 읽고 1.5배 이득이 있다고 적었다.

⚠️ **`TaskStop` 은 셸만 죽이고 pytest 자식 프로세스를 남긴다.** 그 고아가 CPU 를 먹는
   동안 잰 값은 몇 배까지 부푼다. 시간을 재기 전에 `Get-Process python` 으로 조용한
   기계인지 확인하고, 한 번 잰 값으로 형태를 바꾸지 않는다.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE_JSON = _ROOT / "package.json"
_TEST = _ROOT / "test"

_SCRIPT = "verify:sensors"

#: pytest 에 넘어가는 경로 토큰. `test` 단독도 경로다(그때 범위는 `test/` 전부다).
#: ⚠️ 뒤돌아보기 단언이 없으면 `pytest` 안의 `test` 를 경로로 읽는다.
_PATH = re.compile(r"(?<![\w/\-])(test(?:/[\w/\-]+)?)")

#: 🔒 verify 가 돌 수 **없는** 묶음과 실측 사유. 비어 있는 것이 정상이다.
#:
#: ⚠️ 여기에 이름을 올리기 전에 그 묶음을 **실제로 돌려 본다.** 맨 체크아웃에서 초록이면
#:    `test_a_registered_group_really_cannot_run_here` 가 빨개진다. 바깥 자원이 없다는
#:    사실만으로는 사유가 되지 못한다 - 이 레포의 테스트는 자원이 없으면 스스로 skip 한다.
_NEEDS_MORE_THAN_A_CHECKOUT: dict[str, str] = {}


def _verify_scope() -> tuple[str, ...]:
    """`verify:sensors` 가 pytest 에 넘기는 경로들.

    🔒 판정을 함수로 뽑아 둔다. 아래 규칙과 대조가 **같은 파싱**을 보게 하기 위해서다.
    """
    scripts = json.loads(_PACKAGE_JSON.read_text(encoding="utf-8"))["scripts"]
    return tuple(_PATH.findall(scripts.get(_SCRIPT, "")))


def _test_groups() -> tuple[str, ...]:
    """`test/` 바로 아래에서 테스트를 담고 있는 묶음 이름."""
    found = []
    for child in sorted(_TEST.iterdir()):
        if not child.is_dir() or child.name.startswith(("__", ".")):
            continue
        if any(child.rglob("test_*.py")):
            found.append(child.name)
    return tuple(found)


def _covers(scope: tuple[str, ...], group: str) -> bool:
    """주어진 범위가 이 묶음을 덮는가.

    🔒 판정을 인자 받는 함수로 뽑아 둔다. 아래 정본 규칙은 실제 범위를 넣어 부르고,
       대조는 합성 범위를 넣어 부른다. 둘이 **같은 함수**를 봐야 대조가 의미를 갖는다.

    `test` 는 모든 묶음을 덮는다. `test/harness` 는 `harness` 만 덮는다. 반대로
    `test/unit/deploy` 는 `unit` 을 덮지 **않는다** - 하위 경로를 지정하면 그 형제들이
    범위 밖으로 빠지고, 그 빠짐이 이 센서가 막으려는 상태이기 때문이다.
    """
    return any(path in ("test", f"test/{group}") for path in scope)


def _covered(group: str) -> bool:
    """이 묶음이 실제 `verify:sensors` 범위 안에 있는가."""
    return _covers(_verify_scope(), group)


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 공허하게 통과한다."""
    scope = _verify_scope()
    assert scope, f"`{_SCRIPT}` 에서 pytest 경로를 하나도 못 읽었다. 스크립트 이름이 바뀌었다"
    assert _covered("harness"), f"`{_SCRIPT}` 가 `harness` 를 돌지 않는다고 읽었다 - 파싱이 깨졌다."
    groups = _test_groups()
    assert len(groups) >= 5, f"테스트 묶음을 {len(groups)}개만 찾았다(실측 2026-09-05: 7)"
    assert "security" in groups, "보안 묶음을 못 찾는다 - 탐색이 깨졌다."


def test_the_scope_reader_is_not_indiscriminate() -> None:
    """🔒 음성 대조. 아무 낱말이나 경로로 세면 규칙이 공허해진다."""
    assert _PATH.findall("uv run pytest --no-cov") == [], (
        "경로가 없는 명령에서 경로를 만들어 낸다 - `pytest` 안의 `test` 를 읽고 있다"
    )
    assert _PATH.findall("uv run pytest test/harness test/security") == [
        "test/harness",
        "test/security",
    ]
    assert _PATH.findall("uv run pytest test") == ["test"], "`test` 단독을 경로로 못 읽는다"


def test_the_coverage_rule_reads_the_path_hierarchy() -> None:
    """🔒 `_covered` 가 경로 위계를 가르는가. 여기가 틀리면 정본 규칙이 조용히 뒤집힌다.

    세 방향을 다 본다. `test` 는 위에서 전부 덮고, 형제 경로는 서로를 덮지 못하며,
    하위 경로(`test/unit/deploy`)는 부모 묶음(`unit`)을 덮지 못한다. 마지막 항목이
    중요하다 - 그 자리가 바로 `test/security` 를 두 번 놓쳤던 모양이다.
    """
    covers = {
        ("test",): {"unit": True, "integration": True, "harness": True},
        ("test/harness",): {"harness": True, "unit": False, "security": False},
        ("test/unit/deploy",): {"unit": False, "deploy": False},
        ("test/harness", "test/security"): {"harness": True, "security": True, "unit": False},
    }
    for scope, expectations in covers.items():
        for group, expected in expectations.items():
            actual = _covers(scope, group)
            assert actual is expected, (
                f"범위 {scope} 가 `{group}` 을 덮는지 판정이 틀렸다: {actual} (기대 {expected})"
            )


def test_every_test_group_is_either_run_or_registered() -> None:
    """🚨 **정본 RED**: verify 가 돌지 않는 묶음은 왜 못 도는지 적혀 있어야 한다.

    🔴 실측 2026-09-05. `test/security` 가 범위 밖이라, 그 안의 빨강 하나를 verify 가
       **두 번 지나쳤다.** 실패가 통과로 보인 것이 아니라 아예 보이지 않았고, 보이지 않는
       것은 위반이 없는 것과 같은 초록이다.

    묶음을 새로 만들었다면 할 일은 둘 중 하나다. `verify:sensors` 에 더하거나, 왜 못
    도는지(외부 서비스·브라우저·실 모델 호출) 실측 사유와 함께 아래 대장에 등재한다.
    """
    undeclared = sorted(
        group
        for group in _test_groups()
        if not _covered(group) and group not in _NEEDS_MORE_THAN_A_CHECKOUT
    )
    assert not undeclared, (
        f"verify 가 돌지도 않고 사유도 없는 테스트 묶음: {undeclared}. "
        f"`{_SCRIPT}` 에 더하거나 `_NEEDS_MORE_THAN_A_CHECKOUT` 에 실측 사유와 함께 "
        "등재하라 - 조용히 빠져 있는 상태가 가장 나쁘다."
    )


def test_the_register_does_not_outlive_the_problem() -> None:
    """🔒 등재가 실재하는 묶음만 가리키게 한다. 사라진 이름이 남으면 아무것도 안 막는다."""
    groups = set(_test_groups())
    stale = sorted(name for name in _NEEDS_MORE_THAN_A_CHECKOUT if name not in groups)
    assert not stale, f"등재된 묶음이 더 이상 없다: {stale}. 대장에서 지워라."

    now_running = sorted(name for name in _NEEDS_MORE_THAN_A_CHECKOUT if _covered(name))
    assert not now_running, (
        f"등재해 둔 묶음을 verify 가 이미 돌고 있다: {now_running}. "
        "대장에서 내려라 - 그것이 진척의 기록이다."
    )


def test_every_registered_reason_says_what_it_needs() -> None:
    """🔒 사유가 비면 등재가 아니라 은폐다."""
    thin = sorted(
        name for name, why in _NEEDS_MORE_THAN_A_CHECKOUT.items() if len(why.strip()) < 30
    )
    assert not thin, f"사유가 너무 짧은 등재: {thin}. 무엇이 있어야 도는지 적어라."


def test_a_registered_group_really_cannot_run_here() -> None:
    """🚨 **등재를 반증 가능하게 만든다.** 등재된 묶음을 실제로 돌려서 초록이면 빨개진다.

    🔴 실측 2026-09-05. 이 센서의 첫 판은 넷을 등재해 두었고 **넷 다 맨 체크아웃에서
       초록이었다.** 길이만 재는 위 규칙은 그 넷을 전부 통과시켰다. 사유가 길고 구체적이고
       그럴듯해도, 아무도 그것을 돌려 보지 않으면 등재는 측정이 아니라 작문이다.

    🔒 비용은 기본값이 아니라 **면제에 물린다.** 대장이 비어 있으면 이 대조는 아무것도
       돌리지 않는다(실측 0.00초). 이름을 올리는 사람이 그 묶음의 실행 시간을 지불한다.

    ⚠️ 자원이 없다는 사실만으로는 사유가 되지 못한다. 이 레포의 바깥 자원 의존 테스트는
       자원이 없으면 스스로 skip 하므로, DB 가 없어도 묶음은 초록으로 끝난다. 등재가
       성립하려면 **묶음 자체가 실패하거나 수집조차 되지 않아야** 한다.
    """
    still_green: list[str] = []
    for group in sorted(_NEEDS_MORE_THAN_A_CHECKOUT):
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", f"test/{group}", "--no-cov", "-p", "no:randomly"],
            cwd=_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if completed.returncode == 0:
            still_green.append(f"{group}({completed.stdout.strip().splitlines()[-1][:80]})")

    assert not still_green, (
        f"등재해 둔 묶음이 맨 체크아웃에서 초록이다: {still_green}. "
        "돌 수 없다는 사유가 사실이 아니므로 `_NEEDS_MORE_THAN_A_CHECKOUT` 에서 내리고 "
        f"`{_SCRIPT}` 범위에 넣어라."
    )
