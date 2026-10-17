"""P71 loop: 실행 상한의 값은 `loop_limits.RUN_LIMITS` 한 곳에서 온다 (사용자 결정 D2-4).

상한 상수가 모듈마다 흩어져 있으면 작업 종류별로 다르게 두려 할 때 어디를 고쳐야 하는지 알 수 없고,
한쪽만 고치면 조립 경로에 따라 상한이 갈린다. 이 시험은 두 가지를 지킨다.

- 기존 이름(`DEFAULT_MAX_MODEL_CALLS` 등)이 그대로 있고, 값이 표와 같다.
- 모델 호출 상한 미들웨어를 만드는 코드에 숫자 리터럴 상한이 없다. 새 상한은 표의 행으로 추가한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

from src.domain.services.loop_limits import RUN_LIMITS, WorkKind, run_limits

SRC = Path(__file__).resolve().parents[3] / "src"


def test_the_existing_constants_are_the_registry_values() -> None:
    from src.infrastructure.agents.apps import DEFAULT_MAX_MODEL_CALLS, SUBAGENT_MAX_MODEL_CALLS
    from src.infrastructure.agents.dossier_graph_seam import DOSSIER_MAX_MODEL_CALLS

    assert DEFAULT_MAX_MODEL_CALLS == run_limits(WorkKind.ONLINE_AGENT).model_calls
    assert SUBAGENT_MAX_MODEL_CALLS == run_limits(WorkKind.ONLINE_AGENT).subagent_model_calls
    assert DOSSIER_MAX_MODEL_CALLS == run_limits(WorkKind.DOSSIER).model_calls


def _model_call_budget_calls(tree: ast.AST) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", getattr(node.func, "attr", None)) == "ModelCallBudget"
    ]


def test_no_model_call_budget_is_built_from_a_number_literal() -> None:
    offenders: list[str] = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for call in _model_call_budget_calls(tree):
            for keyword in call.keywords:
                if keyword.arg == "max_model_calls" and any(
                    isinstance(part, ast.Constant) and isinstance(part.value, int)
                    for part in ast.walk(keyword.value)
                ):
                    offenders.append(f"{path.relative_to(SRC)}:{call.lineno}")

    assert not offenders, (
        "ModelCallBudget 상한에 숫자 리터럴을 쓰지 않는다. `loop_limits.RUN_LIMITS` 의 "
        f"작업 종류 행을 쓴다: {offenders}"
    )


def test_every_work_kind_is_used_by_some_assembly() -> None:
    """표에 행이 있는데 쓰는 곳이 없으면 그 행을 고쳐도 아무것도 바뀌지 않는다."""
    unused = []
    for kind in WorkKind:
        needle = f"WorkKind.{kind.name}"
        users = [
            path
            for path in SRC.rglob("*.py")
            if path.name != "loop_limits.py" and needle in path.read_text(encoding="utf-8")
        ]
        if not users:
            unused.append(kind.name)

    assert not unused, f"RUN_LIMITS 행을 읽는 조립이 없다: {unused}"
    assert set(RUN_LIMITS) == set(WorkKind)
