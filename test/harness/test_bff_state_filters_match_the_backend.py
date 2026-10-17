"""BFF 의 상태 필터 집합이 백엔드 enum 과 같은가 (2026-09-05, ARCH-6).

## 🔴 무엇이 어긋나면 조용한가

`web/lib/manager-bff.ts` 는 질의 파라미터를 백엔드로 넘기기 전에 **화이트리스트로 거른다.**
집합에 없는 값이 오면 `null` 을 돌려주고, 호출부는 그 파라미터를 **빼고** 요청한다.

그래서 백엔드가 상태를 하나 더해도 BFF 집합이 따라오지 않으면 이렇게 된다. 사용자가 그
상태로 필터를 걸면 **필터가 조용히 무시되고 전체 목록이 온다.** 오류도 빈 화면도 아니라서
아무도 모른다. 반대로 백엔드가 상태를 지웠는데 BFF 가 들고 있으면, 없는 값이 그대로
백엔드로 흘러간다.

실측 2026-09-05: 이 파일이 네 집합 31개 리터럴을 갖고 있는데 `test/` 어디에서도 그 이름들이
나오지 않았다. 즉 백엔드 enum 이 바뀌어도 발화하는 자리가 없었다.

## 🔒 이 센서가 보는 것

세 쌍을 정확히 대조한다. 백엔드는 AST 로 읽고(값을 손으로 적지 않는다), BFF 는 소스에서
읽는다. 여기에 기대 목록을 손으로 적으면 검사가 아니라 **정의**가 된다.

⚠️ 2026-10-07 (PLAN_70 Phase 2 GS-2): `INCIDENT_STATES` 의 세 번째 사본이던
   `web/lib/incident-types.ts` 는 그것을 쓰는 `IncidentOwnerSurface` 와 함께 삭제됐다. 사본은
   BFF(`manager-bff.ts`) 하나만 남았고, 이 센서는 그것을 백엔드 enum 과 대조한다.

⚠️ 2026-10-11 (p8e2, 사용자 결정): BFF `GET /api/manager/cases`(업무 목록)를 제거하면서 그 route 의
   질의 검사 `managerCaseQuery` 와 `CASE_STATES` 사본도 지웠다. `CaseLifecycle` 대조 쌍은 대상이
   사라져 뺐다(웹 집합이 없으면 '양쪽이 같다' 를 말할 수 없다). 업무 목록의 상태 필터 검증은
   백엔드 route 가 하고, 서버 로더 `loadManagerWork` 는 상태 필터를 보내지 않는다. 네 쌍에서
   세 쌍으로 줄었다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

_MANAGER_VO = _ROOT / "src" / "domain" / "value_objects" / "manager.py"
_CUSTOMER_CASE = _ROOT / "src" / "domain" / "entities" / "customer_case.py"
_INCIDENT = _ROOT / "src" / "domain" / "entities" / "incident.py"
_GRANT_MATCH = _ROOT / "src" / "domain" / "services" / "grant_match.py"

_BFF = _ROOT / "web" / "lib" / "manager-bff.ts"

#: (BFF 상수, 웹 파일, 백엔드 파일, 백엔드 이름). 백엔드 값은 읽어서 얻는다.
_PAIRS = (
    ("CUSTOMER_CASE_STATES", _BFF, _CUSTOMER_CASE, "CustomerCaseState"),
    ("INCIDENT_STATES", _BFF, _INCIDENT, "IncidentState"),
    ("GRANT_MATCH_STATUSES", _BFF, _GRANT_MATCH, "EligibilityRuleStatus"),
)


def _backend_values(path: Path, name: str) -> frozenset[str]:
    """`StrEnum` 의 값 또는 `Literal[...]` 의 인자. 판정을 한 함수에 둔다."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == name:
            return frozenset(
                item.value.value
                for item in node.body
                if isinstance(item, ast.Assign)
                and isinstance(item.value, ast.Constant)
                and isinstance(item.value.value, str)
            )
        # `Name = Literal["a", "b"]`
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
            and isinstance(node.value, ast.Subscript)
        ):
            arguments = node.value.slice
            items = arguments.elts if isinstance(arguments, ast.Tuple) else [arguments]
            return frozenset(
                item.value
                for item in items
                if isinstance(item, ast.Constant) and isinstance(item.value, str)
            )
    return frozenset()


def _web_values(path: Path, name: str) -> frozenset[str]:
    """`const NAME = new Set([...])` 의 문자열들. 판정을 한 함수에 둔다."""
    text = path.read_text(encoding="utf-8")
    match = re.search(
        rf"const\s+{re.escape(name)}\s*(?::[^=]+)?=\s*new Set\(\s*\[(.*?)\]\s*\)", text, re.S
    )
    if match is None:
        return frozenset()
    return frozenset(re.findall(r"['\"]([^'\"]+)['\"]", match.group(1)))


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 공허하게 통과한다.

    🔴 특히 위험하다. 파서가 빈 집합을 주면 *"양쪽이 같다"* 가 참이 되어 초록이 나온다.
    """
    for constant, web_path, backend_path, backend_name in _PAIRS:
        backend = _backend_values(backend_path, backend_name)
        web = _web_values(web_path, constant)
        assert len(backend) >= 3, (
            f"{backend_path.name}::{backend_name} 에서 값을 {len(backend)}개만 읽었다"
        )
        assert len(web) >= 3, f"{web_path.name}::{constant} 에서 값을 {len(web)}개만 읽었다"


def test_the_two_readers_are_not_blind() -> None:
    """🔒 음성·양성 대조. **정본이 부르는 함수를 그대로 부른다.**"""
    assert _backend_values(_MANAGER_VO, "ZzNoSuchEnum") == frozenset(), "없는 이름에 값을 만든다"
    assert _web_values(_BFF, "ZZ_NO_SUCH_SET") == frozenset(), "없는 상수에 값을 만든다"
    assert "assessing" in _backend_values(_MANAGER_VO, "CaseLifecycle"), "StrEnum 을 못 읽는다"
    assert _backend_values(_GRANT_MATCH, "EligibilityRuleStatus") == frozenset(
        {"pass", "fail", "unknown"}
    ), "Literal 형식을 못 읽는다"


def test_every_bff_state_filter_matches_its_backend_enum() -> None:
    """🚨 **정본 RED**: BFF 화이트리스트와 백엔드 enum 이 갈라지면 안 된다.

    🔴 갈라짐의 증상이 오류가 아니다. BFF 가 모르는 상태로 필터를 걸면 그 파라미터가
       **조용히 빠지고 전체 목록이 온다.** 사용자는 필터가 걸린 줄 알고 그 목록을 읽는다.
    """
    divergent: list[str] = []
    for constant, web_path, backend_path, backend_name in _PAIRS:
        backend = _backend_values(backend_path, backend_name)
        web = _web_values(web_path, constant)
        if backend == web:
            continue
        divergent.append(
            f"{web_path.name}::{constant} vs {backend_name}: "
            f"백엔드에만 {sorted(backend - web)} · 웹에만 {sorted(web - backend)}"
        )

    assert not divergent, (
        f"BFF 상태 필터가 백엔드 enum 과 다르다: {divergent}. 정본은 `src/domain` 이다. "
        "웹 집합을 그쪽에 맞춰라."
    )
