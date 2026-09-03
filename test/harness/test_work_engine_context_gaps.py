"""업무 엔진 컨텍스트에서 **아직 채우지 못한 두 칸**을 등재한다 (PLAN_61 Phase 9.4).

## 🔴 왜 산문이 아니라 단언인가

`build_work_engine_supplier` 는 `WorkEngineContext` 열 칸을 채운다. 그중 둘은 **채울
재료가 production 에 없다.** 주석으로만 적으면 다음 사람은 그 값을 *"그렇게 정한 것"* 으로
읽고, 그러면 공백이 설계가 된다([[register-gaps-as-sensors]]).

    violated       게이트 위반 목록   → 평가기가 **없다**. `Gate.condition` 은 자유 문장이다
    approval_ref   승인 요청 id       → **읽는다.** 만드는 쪽이 없다

## ⚠️ 두 공백의 결이 다르다

`violated=()` 는 *"위반 없음"* 으로 읽혀 **경고조차 안 뜬다** — `expand` 가 `breached` 를
`violated` 에서만 만들기 때문이다. 즉 법정 게이트를 적어 둔 선언이 그것을 한 번도 말하지
않는다([[empty-criteria-reads-as-pass]]).

`approval_ref=None` 은 반대로 **안전한 쪽**이다 — `act` 가 적재를 안 한다. 다만 M2 단정이
`FAIL` 을 내는 날 그 집행은 *"승인 대기"* 가 아니라 **아무 일도 안 일어남**으로 보인다
([[two-guards-cancel-each-other]]).

## ✅ 여기 있던 **세 번째** 공백은 닫혔다

*"결속을 실어 run 을 만드는 production 코드가 없다"* 는 등재가 이 파일에 있었다. 등록부가
선언을 가리키면 자율 run 이 결속을 얼리도록 배선하며(`run_factory._binding_from_cursor`)
지웠다. 그 자리를 대신 지키는 것은 `test/integration/test_automation_creates_a_bound_run_pg.py`
다 — 공백 등재가 아니라 **동작 검증**이므로 여기로 돌아오지 않는다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_SUPPLIER = _SRC / "infrastructure" / "composition.py"


def _supplier_source() -> str:
    """`build_work_engine_supplier` 의 본문만. 🔒 파일 전체를 보면 다른 함수가 걸린다."""
    tree = ast.parse(_SUPPLIER.read_text(encoding="utf-8"), filename=str(_SUPPLIER))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "build_work_engine_supplier":
            return ast.get_source_segment(_SUPPLIER.read_text(encoding="utf-8"), node) or ""
    raise AssertionError(
        "build_work_engine_supplier 가 사라졌다 — 이 센서의 과녁이 없어졌다. "
        "엔진 공급자를 다른 이름/자리로 옮겼다면 이 파일을 함께 옮겨라"
    )


def test_nothing_supplies_a_non_empty_gate_violation_list() -> None:
    """🔴 빨개지면 좋은 일이다 — 게이트 평가기가 생겼다는 뜻이다.

    ## ⚠️ 처음에 파일명으로 물었다가 틀렸다

    *"이름에 `gate` 가 들어가고 본문에 `condition` 이 있는 파일"* 로 찾자
    `payroll_close_gate.py` 와 `aggregate_saga.py` 가 걸렸다 — 둘 다 이 게이트와 무관하다.
    그것은 평가기의 성질이 아니라 **열거 도구의 성질**이다([[grep-shaped-conclusions]]).

    🥇 그래서 정확한 질문으로 바꾼다: production 에서 `violated` 에 **빈 튜플이 아닌 것**을
    넘기는 곳이 있는가. 그것이 곧 *"평가기가 생겼다"* 의 정의다.

    ⚠️ 평가기를 붙이는 순간 경고(`gate_warnings`)와 강등(`demoted_gates`)이 **처음으로**
    사람 화면에 나타난다 — `expand` 가 `breached` 를 `violated` 에서만 만들기 때문이다.
    그 두 값을 그리는 곳이 있는지 먼저 세라.
    """
    suppliers: list[str] = []
    for path in _SRC.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            value = None
            if isinstance(node, ast.keyword) and node.arg == "violated":
                value = node.value
            elif isinstance(node, ast.Dict):
                for key, item in zip(node.keys, node.values, strict=True):
                    if isinstance(key, ast.Constant) and key.value == "violated":
                        value = item
            if value is None or _is_empty_or_passthrough(value):
                continue
            suppliers.append(f"{path.relative_to(_ROOT).as_posix()}:{value.lineno}")

    assert not suppliers, (
        f"🎉 게이트 위반을 실제로 채우는 곳이 생겼다: {suppliers} — "
        "이 센서를 지우고, 그 평가기가 낸 위반이 경고·강등으로 **사람 화면까지** 가는지 "
        "검증하는 테스트로 대체하라."
    )


def test_nothing_writes_a_gate_either_so_the_empty_list_is_still_honest() -> None:
    """🔴 **짝 센서 — 위 등재는 한쪽만 보고 있었다.**

    위 테스트는 *"평가기가 없다"* 만 지킨다. 그런데 실측해 보니 게이트는 **양끝이 다 없다**:

        `WorkGate` 엔티티        실재
        `work_plan_gates` 표     실재 (`0099`)
        쓰는 쪽                  **없다** — `PostgresStandardsWriter.plant` 가 안 건드린다
        평가기                   **없다** — `violated` 는 언제나 `()`
        실제 행                  **0건** (`storeos_dev`·`storeos_live` 실측 2026-09-01)

    즉 지금 `violated=()` 는 **결함이 아니라 참**이다 — 위반할 게이트가 존재할 수 없다.

    🔒 위험한 것은 **한쪽만 생기는 것**이다. Phase 8(저작)이 게이트를 심는 쪽을 먼저
    만들면 그 순간부터 *"법정 게이트를 적어 뒀는데 아무 일도 안 일어난다"* 가 되는데,
    위 센서는 평가기만 보므로 **초록인 채**다([[readers-without-a-writer]] 의
    "소비자를 만들었으면 생산자를 세라 — 그 반대도").

    ⚠️ 값은 **D-2(가맹거래사)** 대기다 — 계획서 §3.2 가 *"구조만 만들고 값은 비운다"*
    라고 정했다. 코딩 에이전트가 숙려기간·통지 횟수·유예기간의 일수를 지어내지 않는다.
    """
    writer = _SRC / "infrastructure" / "persistence" / "standards_writer.py"
    assert "work_plan_gates" not in writer.read_text(encoding="utf-8"), (
        "🎉 게이트를 심는 쪽이 생겼다 — **평가기가 함께 생겼는지 지금 확인하라.** "
        "심는 쪽만 있으면 점주가 적어 둔 법정 게이트가 한 번도 발화하지 않으면서 "
        "화면에는 '설정됨' 으로 보인다. 위 `test_nothing_supplies_a_non_empty_gate_"
        "violation_list` 가 아직 초록이면 그것이 바로 그 상태다"
    )


def _is_empty_or_passthrough(value: ast.expr) -> bool:
    """빈 튜플이거나, 컨텍스트에서 그대로 꺼내 넘기는 것(`ctx["violated"]`)인가."""
    if isinstance(value, ast.Tuple) and not value.elts:
        return True
    if isinstance(value, ast.Subscript):
        return True
    return isinstance(value, ast.Name)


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
    reader = (_SRC / "infrastructure" / "composition.py").read_text(encoding="utf-8")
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
