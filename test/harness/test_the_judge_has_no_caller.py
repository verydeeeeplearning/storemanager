"""판정 use case 를 부르는 production 코드가 없다 — 공백을 센서로 등재한다 (→ Phase 9).

## 🔴 이 파일은 `test_grounding_plane_has_no_reader.py` 를 대체한다

그 센서는 *"근거 평면을 읽는 어댑터가 0건"* 을 등재했고, Phase 6.11 이
`PostgresGroundingRepository` 를 만들며 **설계대로 빨개졌다.** 그 지시를 이행해 지우고,
**진짜로 남은 공백**만 여기 남긴다:

    읽는 어댑터            ✅ 있다 (6.11)
    판정 use case          ✅ 있다 (5.x)
    그 둘을 이어 부르는 곳  ❌ **0건** — `/tick` 전환은 Phase 9 의 것이다

⇒ 지금 심기는 근거는 아직 **아무도 안 읽는다.** 그것이 결함이 아닌 이유는 실 판정자 없이
전환하면 스텁 판정이 제품 경로에 서기 때문이다.

## 🥇 왜 산문이 아니라 단언인가

계획서에 *"호출은 Phase 9"* 라고만 적으면 Phase 9 가 끝나도 아무도 그 문장을 지우지 않고
다음 사람은 그것을 **현재 상태**로 읽는다. 빨개지면 지우는 것이 진척의 기록이다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
_USE_CASE = "judge_against_standard"


def test_nothing_calls_the_judge_yet() -> None:
    """🔴 빨개지면 좋은 일이다 — Phase 9 가 판정을 `/tick` 에 꽂았다는 뜻이다."""
    callers = sorted(
        path.relative_to(_SRC.parent).as_posix()
        for path in _SRC.rglob("*.py")
        if "__pycache__" not in path.parts
        and _USE_CASE in path.read_text(encoding="utf-8")
        and not path.name.startswith(_USE_CASE)
    )

    assert not callers, (
        f"🎉 판정을 부르는 production 코드가 생겼다: {callers}\n"
        "→ 이 센서를 지우고, 그 경로가 **근거 밖의 판정을 실제로 버리는지** 검증하는\n"
        "   테스트로 대체하라. 그것이 이 평면 전체의 요점이다."
    )


def test_both_halves_it_will_join_are_ready() -> None:
    """🥇 **양성 대조.** 위 0건이 *"판정도 어댑터도 없다"* 로 통과하는 것을 막는다."""
    from src.domain.interfaces.ports import GroundingRepositoryPort
    from src.infrastructure.persistence.grounding_repository import PostgresGroundingRepository

    assert isinstance(PostgresGroundingRepository(lambda: None), GroundingRepositoryPort)  # type: ignore[arg-type]
    assert (_SRC / f"application/use_cases/{_USE_CASE}.py").exists()


def test_the_judge_reads_through_the_port() -> None:
    """🔒 어댑터를 직접 import 하기 시작하면 Phase 9 의 전환이 조립이 아니라 **수술**이 된다."""
    path = _SRC / f"application/use_cases/{_USE_CASE}.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported = {
        node.module or ""
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }

    assert not any(module.startswith("src.infrastructure") for module in imported), (
        f"판정 use case 가 infrastructure 를 직접 import 한다: {sorted(imported)}"
    )
