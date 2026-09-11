"""Record the missing gate evaluator without treating missing evaluation as compliance.

The standards writer now persists gates. D-2 values/legal review remain external;
condition text is not interpreted here. Current production supplies unknown and
the runtime must fail closed before observation, judgment or action. An explicit
evaluation digest is a necessary binding, not proof of facts freshness or law.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from src.domain.entities.work_plan import WorkGate
from src.domain.errors import InvalidValue
from src.domain.services.work_plan_expansion import blocking_gates, expand
from test.e2e.test_work_engine_three_patterns import _NOW, _plan
from test.support.composition_source import composition_definition, composition_source

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"


def _supplier_source() -> str:
    body = composition_definition("build_work_engine_supplier")
    assert body, "production work-engine supplier disappeared; retarget this sensor"
    return body


def test_current_production_explicitly_supplies_unknown_without_evaluation_evidence() -> None:
    # Change this contract only with an actual evaluator → runtime → user result test.
    tree = ast.parse(_supplier_source())
    values = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value in {
                    "violated",
                    "gate_evaluation_sha256",
                }:
                    values[key.value] = value
    assert set(values) == {"violated", "gate_evaluation_sha256"}
    assert all(isinstance(value, ast.Constant) and value.value is None for value in values.values())


def test_written_gates_without_evaluation_cannot_expand_as_compliant() -> None:
    # This replaces the false historical premise that no writer can create gates.
    # Actual writer roundtrip + production supplier + durable FAILED are exercised
    # in test_work_engine_gate_outcome_pg.py, not inferred from source presence.
    writer = _SRC / "infrastructure" / "persistence" / "standards_writer.py"
    assert "work_plan_gates" in writer.read_text(encoding="utf-8")
    plan = _plan(gates=(WorkGate("unreviewed", "condition requiring evaluation", "warn"),))
    with pytest.raises(InvalidValue, match="gate evaluation unavailable"):
        expand(plan, at=_NOW)
    with pytest.raises(InvalidValue, match="gate evaluation unavailable"):
        blocking_gates(plan)
    assert expand(_plan(), at=_NOW), "absence of gates is still a valid normal plan"


def test_nothing_creates_the_approval_row_the_engine_would_need() -> None:
    """🔴 엔진의 `act` 는 승인 행을 **요구만** 한다 — 만드는 쪽이 아직 없다.

    🔒 그래서 공급자는 **읽기 전용**이다(`PostgresRunApprovalRef`). 여기서 행을 지어내면
    사람의 승인 없이 외부 효과가 나간다 — 이 레포가 지키는 가장 굵은 경계다.
    """
    source = _supplier_source()

    assert "approvals.approved_ref_for" in source, (
        "공급자가 승인 참조를 다른 방식으로 채운다 — 그것이 **행을 만드는** 경로라면 "
        "승인 경계가 코드로 옮겨간 것이다. 그 경로를 먼저 확인하라"
    )
    reader = composition_source()
    start = reader.index("class PostgresRunApprovalRef")
    body = reader[start : start + 1_600]
    assert "INSERT" not in body.upper(), (
        "🎉 승인 참조 어댑터가 쓰기를 시작했다 — 이 센서를 지우고, 그 쓰기가 "
        "**사람의 결정 뒤**에만 일어나는지 검증하는 테스트로 대체하라"
    )


def test_the_engine_still_reads_both_fields() -> None:
    """🥇 **양성 대조.** 엔진이 그 칸들을 안 읽으면 위 등재는 빈 방을 지킨다."""
    engine = (_SRC / "infrastructure" / "agents" / "work_engine.py").read_text(encoding="utf-8")

    assert 'ctx["violated"]' in engine, "엔진이 `violated` 를 더는 안 읽는다 — 공백의 뜻이 바뀌었다"
    assert 'ctx["approval_ref"]' in engine, "엔진이 `approval_ref` 를 더는 안 읽는다"
