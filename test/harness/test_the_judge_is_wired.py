"""판정이 `/tick` 에 꽂혔다 — 그리고 **근거 밖의 판정을 실제로 버린다** (PLAN_61 Phase 9.4).

## 🔴 이 파일은 `test_the_judge_has_no_caller.py` 를 대체한다

그 센서는 *"판정 use case 를 부르는 production 코드가 0건"* 을 등재했고, Phase 9 가
`standard_check_judge` 를 엔진에 꽂으며 **설계대로 빨개졌다.** 그 지시가 시킨 대로
지우고, 그 자리에 *"그 경로가 실제로 무엇을 지키는가"* 를 놓는다.

    읽는 어댑터            ✅ `PostgresGroundingRepository`      (6.11)
    판정 use case          ✅ `judge_against_standard`           (5.x)
    실 판정자(모델)        ✅ `build_standard_judge_model`       (9.4) ← 새로 생겼다
    엔진 결속              ✅ `standard_check_judge`             (9.4)
    `/tick` 전환           ✅ `build_work_engine_supplier`       (9.5)

## 🥇 사슬이 이어졌다는 것만으로는 부족하다

이 평면 전체의 요점은 *"근거 밖의 것은 판정이 되지 않는다"* 이므로, 사슬의 **양 끝**을
함께 고정한다: 인용은 서버가 매긴 번호로만 되고(구조), 범위 검증기는 여전히 그 뒤에 있다
([[sensor-fires-boundary-may-be-wrong]]).
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_USE_CASE = "judge_against_standard"


def test_the_chain_is_joined_end_to_end() -> None:
    """🔒 다섯 조각이 **모두** 실재한다. 하나라도 빠지면 나머지는 아무도 안 부르는 코드다."""
    from src.domain.interfaces.ports import GroundingRepositoryPort
    from src.infrastructure.agents.standard_judge import build_standard_judge_model
    from src.infrastructure.agents.work_engine_judges import standard_check_judge
    from src.infrastructure.composition import build_work_engine_supplier
    from src.infrastructure.persistence.grounding_repository import PostgresGroundingRepository

    assert isinstance(PostgresGroundingRepository(lambda: None), GroundingRepositoryPort)  # type: ignore[arg-type]
    assert callable(build_standard_judge_model)
    assert callable(standard_check_judge)
    assert callable(build_work_engine_supplier)


def test_the_judge_still_reads_through_the_port() -> None:
    """🔒 어댑터를 직접 import 하기 시작하면 판정이 조립이 아니라 **수술**이 된다."""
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


def test_the_range_verifier_is_still_in_the_path() -> None:
    """🔴 실 판정자가 번호로만 인용하게 됐다고 **검증기를 지우지 않는다.**

    구조적으로 막히는 것은 그 어댑터 하나뿐이고 판정자는 앞으로 늘어난다. 검증기가
    사라지면 다음 판정자는 아무 벽 없이 근거를 지어낼 수 있다.
    """
    source = (_SRC / f"application/use_cases/{_USE_CASE}.py").read_text(encoding="utf-8")

    assert "verify_groundings" in source, (
        "범위 검증기가 판정 경로에서 사라졌다 — 번호 인용은 어댑터 하나의 성질이지 "
        "이 use case 의 보장이 아니다"
    )


def test_the_model_backed_judge_cannot_fabricate_a_citation() -> None:
    """🥇 사슬의 **입구**를 고정한다 — 모델이 가리킬 수 있는 것은 서버가 준 번호뿐이다.

    ⚠️ 행동 단언은 `test/unit/agents/test_standard_judge_model.py` 가 지고, 여기서는
    *"그 성질이 아직 이 파일의 것인가"* 만 묻는다 — 인용 해석이 다른 모듈로 옮겨 가면
    그 단언들이 조용히 빈 방을 지키게 된다([[refactor-blinds-the-sensor]]).
    """
    path = _SRC / "infrastructure" / "agents" / "standard_judge.py"
    source = path.read_text(encoding="utf-8")

    assert "_resolve_citations" in source, "번호 해석이 이 모듈을 떠났다 — 단언들을 함께 옮겨라"
    assert "citable[entry - 1]" in source, (
        "인용이 더는 **서버가 준 목록의 색인**이 아니다 — 모델이 근거를 지어낼 자리가 생겼다"
    )
