"""연결 설정(P71-F049 L2)의 어휘가 웹, 도메인, SQL에서 같은지 고정한다.

연결 설정은 같은 어휘를 세 곳이 따로 적는다. 도메인(`provider_connection.py`)이 정본이고,
웹 BFF 검증(`manager-connection-mutations.ts`, `manager-connections.ts`)이 사본이며,
마이그레이션(0257)의 CHECK가 DB 쪽 사본이다. 한 곳만 바뀌면 화면이 '허용'한 값을 서버가 거절하거나,
서버가 보낸 값을 화면이 지어낸 값으로 읽는다. 이 파일은 사본을 정본에서 읽어 대조한다.

🔒 기대 목록을 이 파일에 손으로 적지 않는다. 정본(도메인)과 사본을 각자 소스에서 읽는다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from src.domain.entities import provider_connection as domain

_ROOT = Path(__file__).resolve().parents[2]
_MUTATIONS_TS = _ROOT / "web" / "lib" / "manager-connection-mutations.ts"
_CONNECTIONS_TS = _ROOT / "web" / "lib" / "manager-connections.ts"
_ROUTER_PY = _ROOT / "src" / "infrastructure" / "api" / "connection_settings.py"
_MIGRATION = (
    _ROOT
    / "src"
    / "infrastructure"
    / "persistence"
    / "migrations"
    / "0257_p71_connection_settings.sql"
)
_PHASE2_FOUNDATIONS = _ROOT / "src" / "domain" / "entities" / "phase2_foundations.py"
_PHASE2_GROWTH = _ROOT / "src" / "domain" / "entities" / "phase2_growth.py"


def _literal(path: Path, name: str) -> tuple[str, ...]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            return tuple(
                element.value
                for element in ast.walk(node.value)
                if isinstance(element, ast.Constant) and isinstance(element.value, str)
            )
    raise AssertionError(f"{name} 를 {path.name} 에서 찾지 못했다")


def _strip_ts_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    return re.sub(r"^\s*//.*$", "", source, flags=re.M)


def _ts_string_list(source: str, anchor: str) -> tuple[str, ...]:
    """`anchor` 다음 첫 `[...]` 안의 작은따옴표 문자열을 순서대로 읽는다."""
    start = source.index(anchor)
    # `readonly string[]` 같은 타입 표기의 대괄호가 아니라, 문자열로 시작하는 첫 목록을 읽는다.
    opening = re.search(r"\[\s*'", source[start:])
    assert opening is not None, f"{anchor} 뒤에 문자열 목록이 없다"
    open_at = start + opening.start()
    close_at = source.index("]", open_at)
    values = tuple(re.findall(r"'([^']*)'", source[open_at + 1 : close_at]))
    assert values, f"{anchor} 뒤의 목록이 비어 있다"
    return values


def test_domain_provider_lists_equal_the_existing_vocabularies() -> None:
    """도메인 목록이 기존 어휘의 정본(PosProvider, ReviewPlatform)과 같은 값이다."""
    assert domain.POS_PROVIDERS == _literal(_PHASE2_FOUNDATIONS, "PosProvider")
    assert domain.REVIEW_PLATFORMS == _literal(_PHASE2_GROWTH, "ReviewPlatform")


def test_the_web_validation_lists_equal_the_domain_lists() -> None:
    source = _strip_ts_comments(_MUTATIONS_TS.read_text(encoding="utf-8"))
    assert _ts_string_list(source, "pos:") == domain.POS_PROVIDERS
    assert _ts_string_list(source, "review: [") == domain.REVIEW_PLATFORMS


def test_the_web_manager_roles_equal_the_domain_roles() -> None:
    source = _strip_ts_comments(_CONNECTIONS_TS.read_text(encoding="utf-8"))
    roles = set(_ts_string_list(source, "CONNECTION_MANAGER_ROLES: readonly string[]"))
    assert roles == set(domain.CONNECTION_MANAGER_ROLES)


def test_the_web_next_actions_equal_the_domain_literal() -> None:
    source = _strip_ts_comments(_CONNECTIONS_TS.read_text(encoding="utf-8"))
    web = set(_ts_string_list(source, "const NEXT_ACTIONS: readonly string[]"))
    assert web == set(
        _literal(_ROOT / "src/domain/entities/provider_connection.py", "ConnectionNextAction")
    )


def test_the_bff_detail_allowlist_equals_the_conflict_codes_the_router_returns() -> None:
    """BFF 가 화면에 알리는 거절 이유는 라우터가 409 로 내보내는 코드와 같다."""
    router = ast.parse(_ROUTER_PY.read_text(encoding="utf-8"))
    codes = {
        call.keywords[0].value.value
        for call in ast.walk(router)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "HTTPException"
        and call.args
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value == 409
        and call.keywords
        and isinstance(call.keywords[0].value, ast.Constant)
    }
    assert codes, "라우터에서 409 코드를 하나도 읽지 못했다 - 센서가 공허하다"
    source = _strip_ts_comments(_MUTATIONS_TS.read_text(encoding="utf-8"))
    web = set(_ts_string_list(source, "CONNECTION_UPSTREAM_DETAILS"))
    assert web == codes


def test_the_sql_status_vocabulary_equals_the_domain_status_literal() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    checks = re.findall(r"CHECK \(status IN \(([^)]*)\)\)", sql)
    assert len(checks) == 2, "두 연결 표에 상태 어휘 CHECK가 하나씩 있어야 한다"
    expected = set(
        _literal(_ROOT / "src/domain/entities/provider_connection.py", "ConnectionStatus")
    )
    for body in checks:
        assert set(re.findall(r"'([a-z_]+)'", body)) == expected


def test_only_the_active_status_receives_data_in_both_receivers() -> None:
    """수신 경로 둘이 `active` 만 받는다. 도메인의 `receives_data` 와 같은 값이다."""
    assert [
        s
        for s in _literal(_ROOT / "src/domain/entities/provider_connection.py", "ConnectionStatus")
        if domain.receives_data(s)
    ] == ["active"]  # type: ignore[arg-type]
    pos = (_ROOT / "src/infrastructure/api/pos_webhooks.py").read_text(encoding="utf-8")
    review = (_ROOT / "src/infrastructure/api/review_webhooks.py").read_text(encoding="utf-8")
    assert 'str(row["status"]) != "active"' in pos
    assert 'str(row["status"]) != "active"' in review
