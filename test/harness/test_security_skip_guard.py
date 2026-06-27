"""보안 테스트 silent-skip 가드 — false-GREEN 방지 (PLAN_38 9C sec-reaudit).

always-green 센서. test/security/*.py가 직접 `pytest.skip(`을 호출하면 PG/KP 미가용 시 보안
불변식 검증이 조용히 0건이 되어 거짓 GREEN으로 머지될 수 있다. 보안 테스트의 인프라 게이팅은
conftest 픽스처(pg_migrated·kp_app_conn_factory 등 — STOREOS_REQUIRE_PG=1에서 skip→fail 승격)로
**중앙화**한다. 따라서 보안 테스트 본문에는 직접 skip이 없어야 한다(있으면 게이트 우회 의심).
"""

import ast
from pathlib import Path

_SEC_DIR = Path(__file__).resolve().parents[1] / "security"


def _has_pytest_skip(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            # pytest.skip(...) 또는 pytest.xfail가 아닌 skip 직접 호출
            if node.func.attr == "skip" and isinstance(node.func.value, ast.Name):
                if node.func.value.id == "pytest":
                    return True
    return False


def test_no_security_test_silently_skips():
    offenders = []
    for py in sorted(_SEC_DIR.glob("test_*.py")):
        if _has_pytest_skip(ast.parse(py.read_text(encoding="utf-8"))):
            offenders.append(py.name)
    assert not offenders, (
        f"보안 테스트가 직접 pytest.skip 호출(거짓 GREEN 위험): {offenders} — 인프라 게이팅은 "
        "conftest 픽스처(STOREOS_REQUIRE_PG fail-loud)로 중앙화하라"
    )
