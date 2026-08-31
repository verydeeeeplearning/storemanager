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


def test_nothing_in_production_creates_a_bound_run_yet() -> None:
    """🔴 **세 번째 공백** — 결속을 실어 run 을 만드는 production 호출자가 없다 (9.4).

    Phase 9 가 배선한 것은 *"결속이 있는 run 이 어디로 가는가"* 다. *"그 run 을 누가
    만드는가"* 는 계획서 9.x 어디에도 없다 — `PostgresAgentRunFactory.create(workflow=…)`
    는 이제 **받을 줄 알지만** 넘기는 곳이 테스트뿐이다([[readers-without-a-writer]]).

    ⚠️ 그래서 지금 제품에서 이 엔진은 **한 번도 돌지 않는다.** 그 상태는 *"에이전트가 볼
    것이 없었다"* 와 화면상 같다([[zero-firings-looks-like-idle]]).

    🥇 빨개지면 좋은 일이다 — 주기 생산자가 생겼다는 뜻이다. 그때 함께 정하라: 어느
    권한으로 만드는가(`authority_kind`), 그리고 큐의 claim 술어가 그것을 통과시키는가.
    """
    # ⚠️ **`workflow=` 키워드를 세면 안 된다** (실측 2026-09-01, 이 파일에서 두 번째로 같은
    #    실수). 그것은 배관까지 센다 — `run_context.py` 는 `state.workflow` 를 넘기고
    #    `run_state_store`·`run_factory` 는 받은 인자를 전달할 뿐이다. 셋 다 **결속을
    #    정하지 않는다.** 정하는 것은 `WorkflowBinding(...)` 을 **짓는** 코드다
    #    ([[grep-shaped-conclusions]]).
    callers: list[str] = []
    for path in _SRC.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = (
                func.id
                if isinstance(func, ast.Name)
                else func.attr
                if isinstance(func, ast.Attribute)
                else ""
            )
            if name == "WorkflowBinding":
                callers.append(f"{path.relative_to(_ROOT).as_posix()}:{node.lineno}")
    callers = [entry for entry in callers if entry not in _DECODERS]

    assert not callers, (
        f"🎉 결속을 실어 run 을 만드는 production 코드가 생겼다: {callers} — "
        "이 센서를 지우고, 그 run 이 `/tick` 에서 실제로 업무 엔진을 타는지 검증하는 "
        "라이브 테스트로 대체하라(`test/e2e/test_work_engine_tick_live.py` 가 그 틀이다)."
    )


#: 🔒 **읽는 쪽은 producer 가 아니다.** `_decode_workflow` 는 저장된 행을 값으로 되짓는다 —
#: 그 자리에서 결속을 *정하는* 코드가 아니다. 손으로 적은 목록이므로 아래 양성 대조가
#: 그 자리에 실제로 그 함수가 있는지 확인한다([[list-agreement-is-not-correctness]]).
_DECODERS = {"src/infrastructure/kernel/run_state_store.py:255"}


def test_the_named_decoder_is_still_a_decoder() -> None:
    """⚠️ 위 면제는 **줄 번호**로 적혀 있다 — 파일이 움직이면 조용히 엉뚱한 줄을 면제한다."""
    for entry in _DECODERS:
        rel, _, lineno = entry.rpartition(":")
        source = (_ROOT / rel).read_text(encoding="utf-8").splitlines()
        window = " ".join(source[max(0, int(lineno) - 20) : int(lineno) + 2])
        assert "_decode_workflow" in window, (
            f"{entry} 가 더 이상 디코더가 아니다 — 면제 목록을 갱신하라. "
            "그대로 두면 결속을 **짓는** 코드가 이 자리에 생겨도 센서가 조용하다"
        )


def test_the_factory_can_already_carry_one() -> None:
    """🥇 **양성 대조.** 받을 줄도 모르면 위 0건은 *"공백"* 이 아니라 *"기능 없음"* 이다."""
    import inspect

    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    assert "workflow" in inspect.signature(PostgresAgentRunFactory.create).parameters, (
        "run factory 가 결속을 못 받는다 — 그렇다면 위 센서가 등재한 공백은 그 공백이 아니다"
    )
