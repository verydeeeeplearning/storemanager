"""PLAN_61 Phase 1.7 — `Manual` 과 `WorkPlan` 이 공존하는 구간을 **센서로 등재**한다.

`WorkPlan`(Phase 1)이 `Manual`(PLAN_03)의 층위와 `OperationTemplate`(PLAN_40 F02)의 두께를
합쳐 승격했다. 그런데 `Manual` 을 **지금** 지울 수는 없다 — 남은 소비자가 둘 다 아직 오지
않은 Phase 의 것이다:

  · 판정 경로 → **Phase 5** 가 `JudgeResult`·`Grounding` 으로 다시 만든다
  · 배포 경로 → **Phase 7 완료(2026-08-31)** — `distribute_declaration` 이 승격판이다.
    ⚠️ 그런데 `distribute_manual.py` 는 **남겼다**: 그것을 부르는 테스트가 있어서,
    지우면 그 테스트가 함께 사라져 **삭제가 초록으로 보인다**

🔒 **문서에 적는 대신 단언으로 적는다.** 산문으로 두면 다음 사람이 `Manual` 을 새로 쓰거나,
반대로 Phase 5·7 이 끝난 뒤에도 죽은 개념이 남는다. 이 센서는 **양쪽 방향으로** 말한다:
목록이 늘면 *"`WorkPlan` 을 써라"*, 0이 되면 *"이제 지울 수 있다"*.
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"

#: `Manual`(엔티티)을 import 하는 production 모듈 — 2026-08-31 실측.
#: 각 항목 옆의 Phase 가 그것을 걷어낼 주인이다.
_KNOWN_MANUAL_CONSUMERS = {
    # 🔒 **Phase 7 이 끝났지만 이 줄은 남는다.** `distribute_declaration` 이 승격판이고
    #    이것은 그대로 둔다 — 계획서가 *"지우지 말고 남긴다"* 로 못박았다. 이유는
    #    이것을 부르는 테스트가 있고, 지우면 **그 테스트가 함께 사라져 삭제가
    #    초록으로 보이기** 때문이다. 걷어낼 주인은 `Manual` 엔티티를 은퇴시키는 쪽이다.
    "src/application/use_cases/distribute_manual.py": "존치 — Phase 7 이 승격판을 따로 뒀다",
    "src/application/use_cases/evaluate_manual_check.py": "Phase 5 (판정 승격)",
    "src/domain/value_objects/manual_eval.py": "Phase 5 (판정 승격)",
}


def _imports_manual(path: Path) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "src.domain.entities.manual":
            return any(alias.name in {"Manual", "CheckStatus"} for alias in node.names)
    return False


def _current_consumers() -> set[str]:
    return {p.relative_to(_SRC.parent).as_posix() for p in _SRC.rglob("*.py") if _imports_manual(p)}


def test_manual_consumers_are_exactly_the_registered_ones() -> None:
    """`Manual` 을 새로 쓰지 않는다 — 신규 선언은 `WorkPlan` 이다."""
    current = _current_consumers()
    known = set(_KNOWN_MANUAL_CONSUMERS)

    added = current - known
    assert not added, (
        "`Manual` 을 새로 import 하는 모듈이 생겼다. 신규 선언은 `WorkPlan`"
        "(`src/domain/entities/work_plan.py`)을 쓴다:\n  " + "\n  ".join(sorted(added))
    )

    removed = known - current
    if removed:
        remaining = current
        assert remaining, (
            "🎉 `Manual` 소비자가 0이 됐다 — `src/domain/entities/manual.py` 를 지우고 "
            "이 센서 파일도 함께 지워라. (`CheckStatus` 는 `ManualCheckEvalResult` 계약이 "
            "쓰므로 옮길 자리를 먼저 정한다.)"
        )
        raise AssertionError(
            "등재된 소비자가 줄었다 — 이 목록을 갱신하라(줄어든 것은 좋은 일이다):\n  "
            + "\n  ".join(f"{p} ← {_KNOWN_MANUAL_CONSUMERS[p]}" for p in sorted(removed))
        )


def test_work_plan_carries_the_layer_manual_had() -> None:
    """🔒 승격이 **층위를 잃지 않았다** — `Manual` 이 옳게 잡았던 그 성질이다.

    `Manual` 은 `tenant_id` 만 들고 `store_id` 가 없었다(= 본사 층위). `WorkPlan` 은
    `store_id: str | None` 으로 그 층위를 **표현할 수 있는 채로** 매장 층위까지 담는다.
    """
    import dataclasses

    from src.domain.entities.work_plan import WorkPlan

    fields = {f.name: f.type for f in dataclasses.fields(WorkPlan)}
    assert "tenant_id" in fields
    assert "store_id" in fields
    assert "None" in str(fields["store_id"]), (
        "`store_id` 가 선택이 아니게 됐다 — 브랜드 층위가 사라졌고 40개 매장이면 40벌로 돌아간다"
    )
