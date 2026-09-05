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

🔒 어느 쪽을 고를지는 이 센서가 정하지 않는다. 외부 서비스가 필요한 묶음을 verify 에
   넣으면 개발 기계에서 verify 자체가 못 돌게 된다. 여기서 묻는 것은 **선언 여부**다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE_JSON = _ROOT / "package.json"
_TEST = _ROOT / "test"

_SCRIPT = "verify:sensors"

#: 🔒 verify 가 돌 수 **없는** 묶음과 실측 사유. 등재는 면제가 아니라 기록이다.
_NEEDS_MORE_THAN_A_CHECKOUT: dict[str, str] = {
    "integration": (
        "실 Postgres 두 벌(storeos-db:5433 · kp-db:5432)을 요구한다. 컨테이너가 없는 기계에서 "
        "verify 자체가 못 돌게 되므로 넣지 않는다. CI 의 backend-tests 워크플로가 소유한다."
    ),
    "readiness": (
        "prod 조립을 실제로 세워 본다. DSN·시크릿·마이그레이션이 다 있어야 하고, "
        "`awaiting_impl` RED 를 하나 들고 있다(2026-08-30 기준 1건). 게이트 소유는 릴리스 절차다."
    ),
    "e2e": (
        "Playwright 브라우저와 dev 서버가 필요하다. `e2e.yml` 워크플로와 `pnpm run e2e` 가 "
        "소유하며, 운영 규칙 정본은 `e2e/SSOT.md` 다."
    ),
    "evals": (
        "골든 데이터셋 평가라 실 모델 호출 또는 녹화본을 요구한다. 승격 판정은 PLAN_11 이 "
        "소유하고 verify 의 질문(*'지금 코드가 계약을 지키는가'*)과 다른 질문에 답한다."
    ),
}


def _verify_scope() -> tuple[str, ...]:
    """`verify:sensors` 가 pytest 에 넘기는 경로들.

    🔒 판정을 함수로 뽑아 둔다. 아래 규칙과 대조가 **같은 파싱**을 보게 하기 위해서다.
    """
    scripts = json.loads(_PACKAGE_JSON.read_text(encoding="utf-8"))["scripts"]
    return tuple(re.findall(r"(test/[\w/\-]+)", scripts.get(_SCRIPT, "")))


def _test_groups() -> tuple[str, ...]:
    """`test/` 바로 아래에서 테스트를 담고 있는 묶음 이름."""
    found = []
    for child in sorted(_TEST.iterdir()):
        if not child.is_dir() or child.name.startswith(("__", ".")):
            continue
        if any(child.rglob("test_*.py")):
            found.append(child.name)
    return tuple(found)


def _covered(group: str) -> bool:
    """이 묶음이 verify 범위 안에 있는가. `test/unit` 은 `test/unit/deploy` 를 덮지 않는다."""
    return any(path == f"test/{group}" for path in _verify_scope())


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 공허하게 통과한다."""
    scope = _verify_scope()
    assert scope, f"`{_SCRIPT}` 에서 pytest 경로를 하나도 못 읽었다. 스크립트 이름이 바뀌었다"
    assert "test/harness" in scope, (
        f"`{_SCRIPT}` 가 `test/harness` 를 돌지 않는다고 읽었다 - 파싱이 깨졌다."
    )
    groups = _test_groups()
    assert len(groups) >= 5, f"테스트 묶음을 {len(groups)}개만 찾았다(실측 2026-09-05: 7)"
    assert "security" in groups, "보안 묶음을 못 찾는다 - 탐색이 깨졌다."


def test_the_scope_reader_is_not_indiscriminate() -> None:
    """🔒 음성 대조. 아무 낱말이나 경로로 세면 규칙이 공허해진다."""
    assert re.findall(r"(test/[\w/\-]+)", "uv run pytest --no-cov") == [], (
        "경로가 없는 명령에서 경로를 만들어 낸다"
    )
    assert re.findall(r"(test/[\w/\-]+)", "uv run pytest test/harness test/security") == [
        "test/harness",
        "test/security",
    ]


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
