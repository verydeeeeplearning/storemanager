"""API 라우트의 역할 집합이 선언된 역할 어휘만 쓰는가 (2026-09-05, ARCH-3).

## 🔴 오타 하나가 조용히 권한을 닫는다

`src/infrastructure/api/*.py` 는 라우트 인가를 `frozenset({"owner", "hq_admin", ...})` 로
한다. 실측 2026-09-05: 그런 집합이 **41개**이고 리터럴이 **127개**다. 정본은
`src/application/use_cases/product_actions.py` 의
`ProductRole = Literal["owner", "hq_admin", "store_manager", "staff", "auditor"]` 다.

집합에 오타가 들어가면(`store_mgr` · `hq-admin` 같은) 그 역할은 **매칭되지 않고 거부된다.**
증상은 `PermissionDenied` 이므로 *"권한이 없다"* 로 보이고, 실제 원인인 *"이름이 틀렸다"* 를
닮지 않는다. 그리고 이 실패는 그 역할을 가진 사람이 그 화면을 열어야만 드러난다.

⚠️ 반대 방향은 잡지 않는다. 어떤 역할이 어떤 라우트를 써야 하는지는 제품 판정이고, 이
   센서가 정할 일이 아니다. 여기서 묻는 것은 **철자**뿐이다.

## 🔴 감사 처방을 정정한다

`ARCH-3` 은 *"`application/rbac.py` 가 제품 API 표면에서 0회 쓰인다"* 고 적었다. 실측하니
그 모듈은 `authorize_tool_for_role(role, category)` 하나만 내놓고 **도구 범주** 인가를 한다.
API 가 하는 것은 **라우트** 인가다. 두 층은 중복이 아니라 다른 질문에 답하므로, 그것을
합치라는 처방은 두 경계를 하나로 접는다. 실제 결함은 라우트 역할 집합이 20여 파일에
리터럴로 흩어져 **단일 출처와 대조되지 않는다**는 것이고, 이 파일이 그 대조를 세운다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_API = _ROOT / "src" / "infrastructure" / "api"
_PRODUCT_ACTIONS = _ROOT / "src" / "application" / "use_cases" / "product_actions.py"

_ROLE_ALIAS = "ProductRole"

# 역할 집합이 아니지만 역할 이름을 담는 자리. 각각 왜 대상이 아닌지 적는다.
_NOT_A_ROLE_SET: dict[str, str] = {}
"""역할 이름을 담지만 인가 집합이 아닌 상수.

🔒 비어 있는 것이 정상이다. 여기 넣으려면 그 집합이 **인가에 쓰이지 않는다**는 것을
   확인하고 이유를 적어야 한다.
"""


def _declared_roles() -> frozenset[str]:
    """`ProductRole` Literal 의 값. 정본을 읽어서 얻고 손으로 적지 않는다."""
    tree = ast.parse(_PRODUCT_ACTIONS.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Subscript):
            continue
        if not any(isinstance(t, ast.Name) and t.id == _ROLE_ALIAS for t in node.targets):
            continue
        arguments = node.value.slice
        items = arguments.elts if isinstance(arguments, ast.Tuple) else [arguments]
        return frozenset(
            item.value
            for item in items
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
        )
    return frozenset()


def _api_role_sets() -> dict[str, list[str]]:
    """`frozenset({...})` 로 만든 **역할 집합** → 값들.

    🔒 판정을 함수로 뽑아 둔다. 아래 규칙과 대조가 **같은 함수**를 부르게 하기 위해서다.

    ⚠️ 역할 이름을 하나라도 담은 집합만 대상으로 삼는다. 이 파일들에는 상태·기능 id 를
       담은 `frozenset` 도 많고, 그것까지 역할로 검사하면 오탐이 규칙을 덮는다.
    """
    declared = _declared_roles()
    found: dict[str, list[str]] = {}
    for path in sorted(_API.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign) or not node.targets:
                continue
            call = node.value
            if not (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "frozenset"
                and call.args
            ):
                continue
            argument = call.args[0]
            if not isinstance(argument, ast.Set | ast.List | ast.Tuple):
                continue
            values = [
                element.value
                for element in argument.elts
                if isinstance(element, ast.Constant) and isinstance(element.value, str)
            ]
            target = node.targets[0]
            if not values or not isinstance(target, ast.Name):
                continue
            if set(values) & declared:
                found[f"{path.name}::{target.id}"] = values
    return found


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 공허하게 통과한다."""
    declared = _declared_roles()
    assert declared >= {"owner", "hq_admin", "store_manager"}, (
        f"`{_ROLE_ALIAS}` 에서 역할을 {sorted(declared)} 만 읽었다. 정본 파서가 깨졌다"
    )

    sets = _api_role_sets()
    assert len(sets) >= 30, f"API 역할 집합을 {len(sets)}개만 찾았다. 실측은 41개다"
    assert "authz.py::TENANT_WIDE_ROLES_DEFAULT" in sets, (
        "가장 널리 쓰이는 역할 집합조차 못 찾는다 - AST 판정이 깨졌다."
    )


def test_the_set_finder_does_not_catch_everything() -> None:
    """🔒 음성 대조. 아무 `frozenset` 이나 역할 집합으로 세면 규칙이 오탐에 묻힌다."""
    sets = _api_role_sets()
    for name, values in sets.items():
        assert set(values) & _declared_roles(), (
            f"{name} 은 역할 이름을 하나도 안 담았는데 역할 집합으로 잡혔다: {values}"
        )


def test_every_api_role_set_uses_only_declared_role_names() -> None:
    """🚨 **정본 RED**: 역할 집합에 선언되지 않은 이름이 들어가면 안 된다.

    🔴 오타는 오류를 내지 않는다. 그 이름은 **아무와도 매칭되지 않고**, 해당 역할은
       조용히 거부된다. 증상은 `PermissionDenied` 라서 *"권한이 없다"* 로 보이고,
       원인인 *"이름이 틀렸다"* 를 닮지 않는다.

    실측 2026-09-05: 집합 41개 · 리터럴 127개 · 위반 0. 이 규칙은 지금 있는 위반을 고치는
    것이 아니라 **다음 오타를 막는다.**
    """
    declared = _declared_roles()
    offenders = sorted(
        f"{name}: {sorted(set(values) - declared)}"
        for name, values in _api_role_sets().items()
        if name not in _NOT_A_ROLE_SET and set(values) - declared
    )
    assert not offenders, (
        f"선언되지 않은 역할 이름을 쓰는 집합: {offenders}. 정본은 "
        f"`src/application/use_cases/product_actions.py` 의 `{_ROLE_ALIAS}` 다. "
        "역할을 새로 만들었다면 그쪽에 먼저 더하고, 인가 집합이 아니라면 "
        "`_NOT_A_ROLE_SET` 에 이유와 함께 등재하라."
    )


def test_the_exemption_register_stays_empty_unless_earned() -> None:
    """🔒 등재가 실재하는 집합만 가리키게 한다. 사라진 이름이 남으면 아무것도 안 막는다."""
    stale = sorted(set(_NOT_A_ROLE_SET) - set(_api_role_sets()))
    assert not stale, f"등재된 집합이 더 이상 없다: {stale}. `_NOT_A_ROLE_SET` 에서 지워라."
