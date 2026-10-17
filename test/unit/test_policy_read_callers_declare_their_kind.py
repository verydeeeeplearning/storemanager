"""위임 정책을 읽는 호출처는 '화면용 읽기'인지 '효과를 만드는 읽기'인지 밝혀야 한다 (SEC-01).

효과를 만드는 경로가 잠금 없는 `compile`로 정책을 읽으면, 읽은 뒤 쓰기 전에 확정된 철회를
모르고 효과를 만든다. 새 호출처가 생기면 이 목록에 종류와 근거를 적어야 하고, 효과를
만드는 곳은 `compile_for_effect_from_cursor`를 써야 한다. 목록을 늘리는 일이 곧 그 질문에
답하는 일이다.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
PLAIN_READS = {"compile", "compile_from_cursor"}
EFFECT_READ = "compile_for_effect_from_cursor"

#: 잠금 없는 읽기를 써도 되는 곳과 이유다. 효과를 쓰는 곳은 여기에 올리지 않는다.
READ_ONLY_CALLERS = {
    "infrastructure/persistence/delegation_policy_repository.py": "저장소 자신(공용 읽기 구현)",
    "infrastructure/api/manager.py": "정책 화면 조회와 새 판을 쓴 뒤의 합성 결과 표시",
    "infrastructure/persistence/operating_instructions.py": "모델에 보여 줄 현재 위임 상태 읽기",
    "infrastructure/policy/postgres_policy_provider.py": (
        "run 시작 때 정책을 고정하는 스냅숏(효과는 그 스냅숏으로 인가)"
    ),
}


def is_policy_call(node, names):
    """`graph.compile` 같은 다른 compile은 받는 객체 이름에 policy가 없어 제외된다."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in names
        and "polic" in ast.unparse(node.func.value).lower()
    )


def callers(names):
    found = {}
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if is_policy_call(node, names):
                found.setdefault(path.relative_to(SRC).as_posix(), []).append(node.lineno)
    return found


def test_every_plain_policy_read_is_declared_read_only():
    undeclared = set(callers(PLAIN_READS)) - set(READ_ONLY_CALLERS)
    assert not undeclared, (
        "잠금 없는 정책 읽기 호출처가 종류를 밝히지 않았습니다. 효과를 만드는 경로면 "
        f"{EFFECT_READ}를 쓰고, 화면용 읽기면 READ_ONLY_CALLERS에 이유와 함께 올립니다: "
        f"{sorted(undeclared)}"
    )


def test_the_auto_assign_effect_reads_policy_with_the_serialized_variant():
    effect_callers = callers({EFFECT_READ})
    assert "infrastructure/api/operations.py" in effect_callers
    assert "infrastructure/api/operations.py" not in callers(PLAIN_READS)


def test_the_standing_acceptance_reader_takes_the_serialized_effect_read():
    """제안과 같은 트랜잭션에서 접수하는 위임 읽기는 효과용 읽기로 철회를 접수 뒤로 민다."""
    reader = "infrastructure/persistence/standing_delegation.py"
    assert reader in callers({EFFECT_READ})
    assert reader not in callers(PLAIN_READS)


def test_the_sensor_fires_on_a_plain_read_in_an_effect_module():
    """통제: 효과 경로가 잠금 없는 읽기로 되돌아가면 목록 검사가 발화한다."""
    source = (SRC / "infrastructure/api/operations.py").read_text(encoding="utf-8")
    regressed = source.replace(EFFECT_READ, "compile_from_cursor")
    tree = ast.parse(regressed)
    plain = [node for node in ast.walk(tree) if is_policy_call(node, PLAIN_READS)]
    assert plain, "되돌린 소스에서도 호출처를 찾지 못하면 이 센서는 아무것도 지키지 않는다"
