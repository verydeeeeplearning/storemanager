"""원장 저장과 따로 확정되는 매니저 Case 반영 호출을 센다 (RM-06).

`PostgresFeatureCaseProjector.project`와 `transition`은 자기 연결에서 따로 확정한다.
원장 행을 확정한 뒤 이 둘을 부르면, 그 사이에 작업자가 죽거나 연결이 끊길 때 원장만 앞서가고
같은 키로 다시 보내도 '이미 저장됨'으로 끝나서 Case가 영구히 어긋난다. 원장을 쓰는 같은
트랜잭션 안에서는 `project_in_transaction`과 `transition_in_transaction`을 써야 한다.

아직 바꾸지 못한 호출처는 파일별 개수로 이 목록에 남긴다. 새 호출을 추가하면 개수가 늘어
시험이 실패하고, 호출처를 바꾸면 개수가 줄어 목록을 낮추도록 시험이 실패한다. 즉 목록은
줄어들기만 해야 한다. `internal_operations.py`(주문·입고)와 `customer_cases.py`의 종결·재개·
사실 응답은 바꿨으므로 목록에 없거나 개수가 줄었다.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
SEPARATE_COMMIT_METHODS = {"project", "transition"}

#: 원장과 따로 확정하는 호출이 남은 파일과 개수다. 각 호출이 원장 저장 뒤에 오는지는
#: 호출처마다 확인해야 하며, 바꾸는 묶음이 이 숫자를 낮춘다.
KNOWN_SEPARATE_COMMITS = {
    "infrastructure/api/customer_cases.py": 1,  # 수동 접수(intake)
    "infrastructure/api/finance.py": 1,
    "infrastructure/api/grants.py": 7,
    "infrastructure/api/growth.py": 1,
    "infrastructure/api/incidents.py": 7,
    "infrastructure/api/operation_sessions.py": 1,
    "infrastructure/api/operations.py": 4,
    "infrastructure/api/schedules.py": 1,
}


def is_separate_commit_call(node):
    """`self._case_projector.project(...)`, `self._case_projector.transition(...)`만 센다."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in SEPARATE_COMMIT_METHODS
        and isinstance(node.func.value, ast.Attribute)
        and node.func.value.attr == "_case_projector"
    )


def separate_commit_counts():
    found = {}
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        count = sum(1 for node in ast.walk(tree) if is_separate_commit_call(node))
        if count:
            found[path.relative_to(SRC).as_posix()] = count
    return found


def test_no_new_case_projection_commits_apart_from_its_source():
    actual = separate_commit_counts()
    grown = {
        name: (KNOWN_SEPARATE_COMMITS.get(name, 0), count)
        for name, count in actual.items()
        if count > KNOWN_SEPARATE_COMMITS.get(name, 0)
    }
    assert not grown, (
        "원장과 따로 확정하는 Case 반영 호출이 늘었습니다(허용, 실제). 원장을 쓰는 트랜잭션 안에서 "
        f"project_in_transaction 또는 transition_in_transaction을 쓰십시오: {grown}"
    )


def test_the_known_list_shrinks_when_a_call_site_is_converted():
    actual = separate_commit_counts()
    stale = {
        name: (allowed, actual.get(name, 0))
        for name, allowed in KNOWN_SEPARATE_COMMITS.items()
        if actual.get(name, 0) < allowed
    }
    assert not stale, (
        "호출처를 바꿨다면 KNOWN_SEPARATE_COMMITS의 개수를 낮추거나 항목을 지우십시오"
        f"(허용, 실제): {stale}"
    )


def test_the_converted_order_and_arrival_paths_have_no_separate_commit():
    assert "infrastructure/api/internal_operations.py" not in separate_commit_counts()
