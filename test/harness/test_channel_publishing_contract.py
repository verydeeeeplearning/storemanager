"""외부 게시 계약 센서 (P71-F037 Google 리뷰 답글, F039 Meta 게시).

## 무엇을 지키는가

공급자 승인 전에는 계약과 대역만 있어야 하고, 그 계약을 우회해 외부로 나가는 길이 생기면 안 된다.
이 파일은 네 가지를 소스에서 직접 센다. 어느 것도 이름 한 줄 검색이 아니라 AST로 센다.

1. 삭제된 게시 함수(`publish_instagram`, `publish_google_reply`, `run_kakao_campaign`)가 다시
   정의되지 않는다. PLAN_70 Phase 2에서 지웠다.
2. 게시 포트(`GoogleReviewReplyPort`, `MetaPublishingPort`)는 정해진 파일만 참조한다. 포트를 직접
   부르면 승인 확인과 멱등 기록을 지나지 않는 길이 된다. 허용 파일은 use case 한 곳이다.
3. 대역 모듈은 `src` 안의 어느 조립 코드도 가져오지 않는다. 대역이 조립되면 올라가지 않은 글이
   '게시됨'으로 기록된다.
4. 포트와 도메인 값 객체에는 토큰 값을 담는 필드가 없다. 참조(`credential_ref`)만 있다.

## 공급자 어댑터가 생길 때

실제 공급자 어댑터는 승인 뒤에 새 모듈로 만든다. 그때 이 센서의 허용 파일 목록에 그 모듈을
한 줄 추가하고 이유를 적는다. 목록이 말없이 넓어지지 않게 파일 단위로 둔다.
"""

from __future__ import annotations

import ast
from functools import cache
from pathlib import Path
from typing import Final

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"

_DELETED_FUNCTIONS: Final = frozenset(
    {"publish_instagram", "publish_google_reply", "run_kakao_campaign"}
)
_PROVIDER_PORTS: Final = frozenset({"GoogleReviewReplyPort", "MetaPublishingPort"})
_PORT_REFERENCE_ALLOWED: Final = frozenset(
    {
        "src/domain/interfaces/ports/channel_publishing.py",  # 정의
        "src/application/use_cases/channel_publishing.py",  # 유일한 호출자
    }
)
_STUB_MODULE: Final = "src.infrastructure.drivers.channel_publishing_stub"
_STUB_FILE: Final = "src/infrastructure/drivers/channel_publishing_stub.py"
_TOKEN_FIELD_WORDS: Final = ("token", "secret", "password")
#: 이름에 `token` 이 들어 있지만 토큰 값이 아닌 필드. 공급자 쪽 중복 방지 키다.
_TOKEN_FIELD_EXEMPT: Final = frozenset({"client_token"})
_VALUE_OBJECT_FILES: Final = (
    "src/domain/interfaces/ports/channel_publishing.py",
    "src/domain/entities/channel_publication.py",
)


@cache
def _src_files() -> tuple[Path, ...]:
    return tuple(p for p in sorted(_SRC.rglob("*.py")) if "__pycache__" not in p.parts)


def _rel(path: Path) -> str:
    return path.relative_to(_REPO_ROOT).as_posix()


def deleted_function_definitions(source: str) -> list[str]:
    return [
        node.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name in _DELETED_FUNCTIONS
    ]


def provider_port_references(source: str) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name) and node.id in _PROVIDER_PORTS:
            found.append(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in _PROVIDER_PORTS:
            found.append(node.attr)
        elif isinstance(node, ast.ImportFrom):
            found.extend(alias.name for alias in node.names if alias.name in _PROVIDER_PORTS)
    return found


def imports_module(source: str, module: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and any(a.name == module for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom):
            if node.module == module:
                return True
            parent, _, leaf = module.rpartition(".")
            if node.module == parent and any(a.name == leaf for a in node.names):
                return True
    return False


def token_like_fields(source: str) -> list[str]:
    fields: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
            lowered = name.lower()
            if name not in _TOKEN_FIELD_EXEMPT and any(w in lowered for w in _TOKEN_FIELD_WORDS):
                fields.append(name)
    return fields


# ── 소스를 센다 ──────────────────────────────────────────────────────────────


def test_the_scan_sees_the_files_it_is_meant_to_guard() -> None:
    names = {_rel(path) for path in _src_files()}
    assert len(names) > 300  # 빈 트리를 세면 모든 규칙이 영원히 초록이다
    for expected in (*_PORT_REFERENCE_ALLOWED, _STUB_FILE, *_VALUE_OBJECT_FILES):
        assert expected in names, expected


def test_the_deleted_publish_functions_are_not_defined_again() -> None:
    offenders = {
        _rel(path): found
        for path in _src_files()
        if (found := deleted_function_definitions(path.read_text(encoding="utf-8")))
    }
    assert offenders == {}


def test_only_the_use_case_touches_the_provider_ports() -> None:
    offenders = {
        _rel(path): found
        for path in _src_files()
        if _rel(path) not in _PORT_REFERENCE_ALLOWED
        and (found := provider_port_references(path.read_text(encoding="utf-8")))
    }
    assert offenders == {}


def test_the_stub_module_is_not_imported_by_any_source_file() -> None:
    offenders = [
        _rel(path)
        for path in _src_files()
        if _rel(path) != _STUB_FILE
        and imports_module(path.read_text(encoding="utf-8"), _STUB_MODULE)
    ]
    assert offenders == []


def test_value_objects_carry_a_credential_reference_never_a_token_value() -> None:
    offenders = {
        name: found
        for name in _VALUE_OBJECT_FILES
        if (found := token_like_fields((_REPO_ROOT / name).read_text(encoding="utf-8")))
    }
    assert offenders == {}


# ── 양성 대조: 같은 검사가 심어 둔 위반을 실제로 잡는다 ──────────────────────


def test_control_a_redefined_publish_function_is_caught() -> None:
    assert deleted_function_definitions("def publish_instagram(x):\n    return x\n") == [
        "publish_instagram"
    ]
    assert deleted_function_definitions(
        "class A:\n    async def run_kakao_campaign(self): ...\n"
    ) == ["run_kakao_campaign"]
    assert deleted_function_definitions('"""publish_instagram 은 지웠다."""\nx = 1\n') == []


def test_control_a_provider_port_reference_is_caught_in_every_spelling() -> None:
    assert provider_port_references("from a.b import MetaPublishingPort\n") == [
        "MetaPublishingPort"
    ]
    assert provider_port_references("def f(p: GoogleReviewReplyPort): ...\n") == [
        "GoogleReviewReplyPort"
    ]
    assert provider_port_references("import m\nx = m.MetaPublishingPort\n") == [
        "MetaPublishingPort"
    ]
    assert provider_port_references("x = 1\n") == []


def test_control_a_stub_import_is_caught_in_both_import_forms() -> None:
    assert imports_module(f"import {_STUB_MODULE}\n", _STUB_MODULE)
    assert imports_module(f"from {_STUB_MODULE} import StubMetaPublishingAdapter\n", _STUB_MODULE)
    assert imports_module(
        "from src.infrastructure.drivers import channel_publishing_stub\n", _STUB_MODULE
    )
    assert not imports_module("from src.infrastructure.drivers import base\n", _STUB_MODULE)


def test_control_a_token_field_is_caught_but_the_provider_dedup_key_is_not() -> None:
    source = (
        "class R:\n"
        "    access_token: str\n"
        "    refresh_token: str | None\n"
        "    client_secret: str\n"
        "    client_token: str\n"
        "    credential_ref: str\n"
    )
    assert token_like_fields(source) == ["access_token", "refresh_token", "client_secret"]
