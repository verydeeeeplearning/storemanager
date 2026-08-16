"""`AuthDirectoryPort` Supabase 어댑터 (PLAN_49 M1.1 · `23` [L3]).

여기서 지키는 것:

- **`app_metadata` 에만 쓴다.** `user_metadata` 는 사용자가 스스로 바꿀 수 있어서, 거기
  적으면 사용자가 자기 tenant 를 남의 것으로 고쳐 쓸 수 있다.
- **service role 키로 부른다.** publishable 키로는 Admin API 가 열리지 않는다.
- **실패를 삼키지 않는다.** 삼키면 테넌트는 있는데 토큰이 모르는 계정이 남는다.
- **오류 본문을 예외 메시지에 싣지 않는다.** Admin API 오류 본문에는 사용자 레코드가
  통째로 들어 있다 — 그대로 로그에 남으면 PII 유출이다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.interfaces.ports import AuthDirectoryPort
from src.infrastructure.auth.supabase_directory import (
    AuthDirectoryUnavailable,
    SupabaseAuthDirectory,
)

_URL = "https://project.supabase.co"
_KEY = "service-role-key"
_ACTOR = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
_TENANT = "11111111-1111-1111-1111-111111111111"


class _Response:
    def __init__(self, status_code: int, text: str = "") -> None:
        self.status_code = status_code
        self.text = text


class _Transport:
    def __init__(self, response: _Response) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> _Response:
        self.calls.append(kwargs)
        return self.response


def _directory(response: _Response) -> tuple[SupabaseAuthDirectory, _Transport]:
    transport = _Transport(response)
    return SupabaseAuthDirectory(_URL, _KEY, transport=transport), transport


def test_it_satisfies_the_port():
    directory, _ = _directory(_Response(200))
    assert isinstance(directory, AuthDirectoryPort)


def test_it_writes_the_tenant_into_app_metadata():
    directory, transport = _directory(_Response(200))
    directory.assign_tenant(actor_id=_ACTOR, tenant_id=_TENANT, role="owner")

    call = transport.calls[0]
    assert call["url"] == f"{_URL}/auth/v1/admin/users/{_ACTOR}"
    assert call["json"] == {"app_metadata": {"tenant_id": _TENANT, "role": "owner"}}
    # 🔒 사용자가 고칠 수 있는 곳에 권한을 적지 않는다.
    assert "user_metadata" not in call["json"]


def test_it_authenticates_with_the_service_role_key():
    directory, transport = _directory(_Response(200))
    directory.assign_tenant(actor_id=_ACTOR, tenant_id=_TENANT, role="owner")

    headers = transport.calls[0]["headers"]
    assert headers["apikey"] == _KEY
    assert headers["Authorization"] == f"Bearer {_KEY}"


@pytest.mark.parametrize("status_code", [400, 401, 403, 404, 429, 500, 503])
def test_a_non_200_raises(status_code: int):
    """🔒 삼키면 테넌트는 있는데 토큰이 모르는 계정이 남는다."""
    directory, _ = _directory(_Response(status_code, text="boom"))
    with pytest.raises(AuthDirectoryUnavailable):
        directory.assign_tenant(actor_id=_ACTOR, tenant_id=_TENANT, role="owner")


def test_the_error_does_not_leak_the_response_body():
    """Admin API 오류 본문에는 사용자 레코드가 통째로 들어 있다."""
    body = '{"email":"someone@example.com","phone":"01000000000"}'
    directory, _ = _directory(_Response(422, text=body))
    with pytest.raises(AuthDirectoryUnavailable) as caught:
        directory.assign_tenant(actor_id=_ACTOR, tenant_id=_TENANT, role="owner")
    assert "someone@example.com" not in str(caught.value)
    assert "422" in str(caught.value)


@pytest.mark.parametrize(
    ("url", "key"),
    [("http://project.supabase.co", _KEY), (_URL, ""), ("", _KEY)],
)
def test_it_refuses_to_assemble_without_https_and_a_key(url: str, key: str):
    with pytest.raises(ValueError):
        SupabaseAuthDirectory(url, key)


def test_it_normalizes_a_trailing_slash():
    directory, transport = _directory(_Response(200))
    directory.project_url = _URL  # 재확인용 기준
    trailing = SupabaseAuthDirectory(f"{_URL}/", _KEY, transport=transport)
    trailing.assign_tenant(actor_id=_ACTOR, tenant_id=_TENANT, role="owner")
    assert transport.calls[0]["url"] == f"{_URL}/auth/v1/admin/users/{_ACTOR}"
