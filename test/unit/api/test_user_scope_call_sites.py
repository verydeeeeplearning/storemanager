"""I-3 — user-scope 인증을 쓰는 곳은 **`workspaces/provisional` 하나뿐이다** (PLAN_49 M1.1).

user-scope 경로는 `app_metadata.tenant_id` 요구를 푼다. 그 완화가 다른 라우트로 번지면
tenant scope 없이 도는 표면이 생긴다 — 이 레포가 가장 강하게 지키는 불변식이 무너진다.

"쓰지 말자"는 규약은 리뷰가 놓치면 끝이다. 그래서 **AST 로 호출처를 전수 열거**해
허용 목록과 정확히 일치하는지 본다. 새 호출처가 생기면 이 테스트가 먼저 깨진다.

🔒 **공허한 통과 방지**: 두 검사 모두 (a) 인벤토리가 비어 있지 않음 (b) 합성 소스에
호출처를 심으면 분석기가 실제로 잡아냄 을 함께 확인한다. 분석기가 아무것도 못 찾는
상태에서도 "허용 목록과 일치"는 참이 되기 때문이다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[3] / "src"

_RESOLVERS = frozenset({"resolve_user_scope_identity", "resolve_http_user_scope_identity"})

_DEFINITION_SITE = "infrastructure/api/auth.py"
"""정의 모듈 자신은 센다고 의미가 없다 — 여기서 서로를 부르는 것이 정상이다."""

_ALLOWED_CALL_SITES = frozenset(
    {
        ("infrastructure/api/onboarding.py", "create_onboarding_router.user_scope"),
        # 🔒 **두 번째이자 같은 이유의 자리** (2026-08-17 · F0 직원 초대).
        #    초대 수락자는 **아직 테넌트가 없다** — 그것이 초대의 정의다. tenant-scope 를
        #    요구하면 "테넌트에 들어가려는 호출에 테넌트 소속을 요구" 하는 셈이라 초대가
        #    원리상 성립하지 않는다.
        #
        #    ⚠️ 완화의 대가는 **토큰이 곧 인가 근거**라는 것이고, 방어는 셋이다:
        #    256비트 난수 · 만료(기본 7일) · 단회성(`FOR UPDATE` + `status='accepted'`).
        #    이 셋 중 하나라도 빠지면 이 예외는 정당화되지 않는다 —
        #    `test/security/test_invitation_token.py` 가 셋을 고정한다.
        ("infrastructure/api/invitations.py", "create_invitation_router.invitee"),
    }
)

_ALLOWED_ROUTES = frozenset({"provisional_workspace_route"})
"""`onboarding.py` 안에서 user-scope 헬퍼를 참조해도 되는 **라우트 함수**.

⚠️ 이 목록은 `onboarding.py` **한 파일**에만 적용된다(아래 검사 2). 다른 모듈의 라우트는
검사 1(호출처 전수)이 담당한다 — `invitations.py` 의 `accept_route` 가 그쪽이다.
"""


def _call_name(node: ast.Call) -> str | None:
    target = node.func
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return None


def _qualified_scopes(tree: ast.AST) -> dict[ast.AST, str]:
    """모든 노드 → 그 노드를 감싸는 함수의 점 표기 이름."""
    scopes: dict[ast.AST, str] = {}

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = f"{prefix}.{child.name}" if prefix else child.name
                scopes[child] = name
                walk(child, name)
            else:
                scopes[child] = prefix
                walk(child, prefix)

    walk(tree, "")
    return scopes


def _call_sites(source: str, *, names: frozenset[str] = _RESOLVERS) -> set[str]:
    """`names` 를 부르는 지점의 **감싸는 함수 이름** 집합."""
    tree = ast.parse(source)
    scopes = _qualified_scopes(tree)
    return {
        scopes.get(node, "")
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _call_name(node) in names
    }


def _python_sources() -> list[Path]:
    return [path for path in _SRC.rglob("*.py") if "__pycache__" not in path.parts]


# -- 검사 1: src/ 전체에서 relaxed verifier 호출처 -------------------------------


def test_user_scope_resolver_is_called_only_from_the_allowed_site():
    found: set[tuple[str, str]] = set()
    for path in _python_sources():
        relative = path.relative_to(_SRC).as_posix()
        if relative == _DEFINITION_SITE:
            continue
        for scope in _call_sites(path.read_text(encoding="utf-8")):
            found.add((relative, scope))

    # 공허한 통과 방지 — 하나도 못 찾았다면 분석기가 고장난 것이지 "안전"한 것이 아니다.
    assert found, "user-scope resolver 호출처를 하나도 찾지 못했다 — 분석기 또는 배선 확인"
    assert found == set(_ALLOWED_CALL_SITES), (
        f"허용되지 않은 user-scope 호출처: {sorted(found - set(_ALLOWED_CALL_SITES))}"
    )


def test_call_site_analyzer_detects_an_injected_site():
    """양성 대조 — 분석기가 실제로 호출을 잡아낸다는 증거."""
    injected = """
def outer():
    def inner(request):
        return resolve_http_user_scope_identity(request, resolver, log, "x")
    def sibling(request):
        return resolve_user_scope_identity(request, resolver)
"""
    assert _call_sites(injected) == {"outer.inner", "outer.sibling"}


def test_call_site_analyzer_returns_empty_for_unrelated_source():
    assert _call_sites("def f():\n    return resolve_product_identity(r, v)\n") == set()


# -- 검사 2: onboarding.py 안에서 헬퍼를 참조하는 라우트 -------------------------


def _onboarding_source() -> str:
    return (_SRC / "infrastructure" / "api" / "onboarding.py").read_text(encoding="utf-8")


def _routes_referencing(source: str, helper: str) -> set[str]:
    """`@router.*` 로 등록된 함수 중 `helper` 를 부르는 것들."""
    tree = ast.parse(source)
    scopes = _qualified_scopes(tree)
    routes: dict[str, ast.AST] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            call = decorator if isinstance(decorator, ast.Call) else None
            target = call.func if call else decorator
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                if target.value.id == "router":
                    routes[node.name] = node
    referencing = set()
    for name, function in routes.items():
        for node in ast.walk(function):
            if isinstance(node, ast.Call) and _call_name(node) == helper:
                referencing.add(name)
                # scopes 는 중첩 라우트가 없다는 전제를 확인하는 용도로만 쓴다.
                assert scopes.get(node, "").endswith(name)
    return referencing


def test_only_the_provisional_route_uses_the_user_scope_helper():
    source = _onboarding_source()

    # 공허한 통과 방지 — 라우트를 하나도 못 찾으면 아래 비교가 무의미하다.
    tenant_scoped = _routes_referencing(source, "identity")
    assert len(tenant_scoped) >= 5, f"tenant-scope 라우트 인벤토리가 비었다: {tenant_scoped}"

    assert _routes_referencing(source, "user_scope") == set(_ALLOWED_ROUTES)


def test_route_analyzer_detects_an_injected_route():
    """양성 대조 — 라우트 스캐너가 실제로 데코레이터+호출을 잡아낸다."""
    injected = """
@router.post("/v1/leak")
def leaking_route(request):
    return service().do(user_scope(request))

@router.get("/v1/fine")
def fine_route(request):
    return service().do(identity(request))
"""
    assert _routes_referencing(injected, "user_scope") == {"leaking_route"}
    assert _routes_referencing(injected, "identity") == {"fine_route"}
