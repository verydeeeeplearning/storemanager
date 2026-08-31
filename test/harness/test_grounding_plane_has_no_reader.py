"""근거 평면에 **읽는 어댑터**가 없다 — 공백을 센서로 등재한다 (PLAN_61 Phase 6 → 9).

## 🔴 이제 반대쪽이 비었다

5.16 은 *"쓰는 쪽이 0건"* 을 등재했고 Phase 6 이 그것을 닫았다(`PostgresStandardsWriter`).
그래서 이 파일이 필요하다 — **writer 가 생겼다고 평면이 도는 것이 아니다.**

    GroundingRepositoryPort   구현체: **테스트 대역뿐** (production 0건)
    judge_against_standard    production 호출자: **0건**

⇒ `AdmittedGrounds` 를 실제 표에서 만드는 코드가 없으므로, 지금 심기는 근거는 아직
**아무도 안 읽는다.** 그것이 결함이 아닌 이유는 판정을 `/tick` 에 꽂는 일이 **Phase 9**
의 것이기 때문이다 — 실 판정자·실 기준 없이 전환하면 스텁 판정이 제품 경로에 선다.

## 🥇 왜 산문이 아니라 단언인가

계획서에 *"읽는 쪽은 Phase 9"* 라고만 적으면, Phase 9 가 끝나도 아무도 그 문장을 지우지
않고 다음 사람은 그것을 **현재 상태**로 읽는다. 이 센서는 양방향으로 말한다:

  · 0건인 채로 남으면 → *"아직 Phase 9 가 안 왔다"*
  · 어댑터가 생기면  → **빨개진다** → *"이 파일을 지우고, 그 어댑터가 무엇을 인정하는지
    검증하는 테스트로 대체하라"* — 특히 `observed` 는 **가장 새것만** 인정해야 한다
    (표가 append-only 라 옛 범위가 함께 남는다).
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
_USE_CASE = "judge_against_standard"


def _sources() -> dict[str, str]:
    return {
        path.relative_to(_SRC.parent).as_posix(): path.read_text(encoding="utf-8")
        for path in _SRC.rglob("*.py")
        if "__pycache__" not in path.parts
    }


def test_nothing_in_production_reads_the_grounding_plane_yet() -> None:
    """🔴 빨개지면 좋은 일이다 — Phase 9 가 판정을 꽂았다는 뜻이다."""
    sources = _sources()
    implementors = sorted(
        module
        for module, text in sources.items()
        if "def admitted_for" in text and not module.endswith("ports/work_plan.py")
    )
    callers = sorted(
        module
        for module, text in sources.items()
        if _USE_CASE in text and not module.endswith(f"{_USE_CASE}.py")
    )

    assert not implementors and not callers, (
        "🎉 근거 평면을 읽는 production 코드가 생겼다:\n"
        f"  어댑터: {implementors}\n  호출자: {callers}\n"
        "→ 이 센서를 지우고, 그 어댑터가 무엇을 인정하는지 검증하는 테스트로 대체하라.\n"
        "   🔒 특히 `observed` 는 **가장 새것만** 인정해야 한다 — 표가 append-only 라\n"
        "   옛 범위가 함께 남고, 둘 다 인정하면 모델이 유리한 쪽을 고를 수 있다."
    )


def test_the_writing_side_does_exist() -> None:
    """🥇 **양성 대조.** 위 0건이 *"이 평면 자체가 없다"* 로 통과하는 것을 막는다."""
    from src.domain.interfaces.ports import GroundingWriterPort, WorkPlanWriterPort
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    assert isinstance(PostgresStandardsWriter(lambda: None), WorkPlanWriterPort)  # type: ignore[arg-type]
    assert hasattr(GroundingWriterPort, "record_observed")


def test_the_use_case_that_will_read_it_is_ready() -> None:
    """🔒 판정 use case 는 **실재해야 한다** — 없으면 위 *"호출자 0건"* 이 공허하다.

    🥇 그리고 그것이 포트를 통해 읽는지도 본다. 어댑터를 직접 import 하기 시작하면
    Phase 9 의 전환이 조립이 아니라 수술이 된다.
    """
    path = _SRC / "application/use_cases/judge_against_standard.py"
    assert path.exists()

    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported = {
        node.module or ""
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert not any(module.startswith("src.infrastructure") for module in imported), (
        f"판정 use case 가 infrastructure 를 직접 import 한다: {sorted(imported)}"
    )
