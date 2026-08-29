"""sec-okf-cypher 정적 가드 — cypher f-string 보간 allowlist 강제 (PLAN_38 9A lock-in).

age_adapter의 cypher 쿼리는 by-construction 안전(값은 전부 $param agtype, 식별자/그래프명은 고정).
이 always-green AST 센서는 그 불변식을 lock-in한다: cypher 관련 f-string의 보간이 모두
ALLOWED_CYPHER_INTERP 안의 식별자(상수·클램프·고정)인지 검사 — 사용자 데이터(query/cid/body/tenant
등)를 cypher에 직접 보간하는 리팩터를 머지 차단한다.
"""

import ast
from pathlib import Path

import pytest
from src.infrastructure.okf.age_adapter import ALLOWED_CYPHER_INTERP

pytestmark = [pytest.mark.security]

_AGE_ADAPTER = (
    Path(__file__).resolve().parents[2] / "src" / "infrastructure" / "okf" / "age_adapter.py"
)
# cypher/cypher-fragment f-string 식별 마커(propose_patch의 ID f-string·DDL은 제외).
_CYPHER_MARKERS = ("cypher(", "agtype", "n.", "m.")


def _literal(js: ast.JoinedStr) -> str:
    return "".join(
        v.value for v in js.values if isinstance(v, ast.Constant) and isinstance(v.value, str)
    )


def _interp_names(js: ast.JoinedStr) -> set[str]:
    names: set[str] = set()
    for value in js.values:
        if isinstance(value, ast.FormattedValue):
            names |= {n.id for n in ast.walk(value.value) if isinstance(n, ast.Name)}
    return names


def test_cypher_fstring_interpolation_is_allowlisted():
    tree = ast.parse(_AGE_ADAPTER.read_text(encoding="utf-8"))
    offending: dict[int, set[str]] = {}
    checked = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        if not any(m in _literal(node) for m in _CYPHER_MARKERS):
            continue
        checked += 1
        bad = _interp_names(node) - ALLOWED_CYPHER_INTERP
        if bad:
            offending[node.lineno] = bad
    assert checked >= 4, f"cypher f-string을 못 찾음(센서 무효화 의심): {checked}"
    assert not offending, (
        f"cypher f-string에 비허용 보간(사용자 데이터 주입 위험): {offending} "
        f"— 값은 $param(agtype)로만 전달하라"
    )
