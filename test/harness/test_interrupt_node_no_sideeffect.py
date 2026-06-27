"""INV-5 정적 guard — gate(interrupt) 노드는 부작용 0 (PLAN_38 F-D-3). 상시 실행 센서.

gate 노드가 모델/executor/outbox/nonce에 의존하면 승인 전 부작용이 샐 수 있다. AST로
`_capability_gate` 본문을 검사해 interrupt + state 읽기 외 의존이 없음을 코드로 강제한다.
"""

import ast
import pathlib

_GRAPH_DRIVER = (
    pathlib.Path(__file__).resolve().parents[2]
    / "src"
    / "infrastructure"
    / "runtime"
    / "graph_driver.py"
)
_FORBIDDEN = {
    "service",
    "executor",
    "executor_factory",
    "nonce_consumer",
    "ctx_resolver",
    "model_gateway",
    "outbox",
    "complete",
    "enqueue",
    "authorize",
}


def _gate_func() -> ast.FunctionDef:
    tree = ast.parse(_GRAPH_DRIVER.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "_capability_gate":
            return node
    raise AssertionError("_capability_gate 함수를 찾지 못함")


def test_gate_node_has_no_side_effect_dependencies():
    gate = _gate_func()
    referenced = {n.id for n in ast.walk(gate) if isinstance(n, ast.Name)}
    referenced |= {n.attr for n in ast.walk(gate) if isinstance(n, ast.Attribute)}
    leak = referenced & _FORBIDDEN
    assert not leak, f"gate 노드 부작용 의존 누출(INV-5): {leak}"


def test_gate_node_calls_only_interrupt_and_state_read():
    gate = _gate_func()
    called: set[str] = set()
    for n in ast.walk(gate):
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Name):
                called.add(n.func.id)
            elif isinstance(n.func, ast.Attribute):
                called.add(n.func.attr)
    assert "interrupt" in called  # HITL 정지 — 유일한 외부 호출
    assert called <= {"interrupt", "get"}, f"gate가 interrupt/state.get 외 호출(INV-5): {called}"
